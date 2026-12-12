"""Routing tests use data and a fake GitHub API; no external calls or models."""

from __future__ import annotations

import copy
from contextlib import chdir, redirect_stderr
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import textwrap
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from agent_company.github_events import GitHubEventError, MESSAGE_MARKER, normalize_event
from agent_company.protocol import validate_message


REPO = "azl0724/agent-company"
SHA = "a" * 40
OTHER_SHA = "b" * 40
CONFIG = {
    "schema_version": 1,
    "repository": REPO,
    "trusted_github_actors": ["azl0724"],
    "review_model": "gpt-6.3-astra",
    "review_reasoning_mode": "persistent",
    "codex_model": "gpt-6.3-astra",
    "codex_reasoning_mode": "standard",
    "codex_reasoning_effort": "medium",
}
ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("github_router", ROOT / "scripts/github_router.py")
router = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(router)
PACKAGE_SPEC = importlib.util.spec_from_file_location("package_release", ROOT / "scripts/package_release.py")
packager = importlib.util.module_from_spec(PACKAGE_SPEC)
PACKAGE_SPEC.loader.exec_module(packager)


def comment(command="/company develop", actor="azl0724", is_pr=False):
    issue = {"number": 7, "title": "An implementation task"}
    if is_pr:
        issue["pull_request"] = {"url": "https://evil.invalid/do-not-follow-this"}
    return {
        "repository": {"full_name": REPO, "default_branch": "main"},
        "sender": {"login": actor},
        "action": "created",
        "comment": {"id": 100, "body": command, "user": {"login": actor}, "created_at": "2026-11-29T00:00:00Z"},
        "issue": issue,
        "_company_context": {"head_sha": SHA, "base_sha": SHA},
    }


def pr_event(action="opened", draft=False, actor="external-contributor"):
    return {
        "repository": {"full_name": REPO, "default_branch": "main"},
        "sender": {"login": actor},
        "action": action,
        "pull_request": {
            "number": 7,
            "title": "A public contribution",
            "state": "open",
            "draft": draft,
            "updated_at": "2026-11-29T00:00:00Z",
            "head": {"sha": SHA, "repo": {"full_name": "external/fork"}},
            "base": {"repo": {"full_name": REPO}},
        },
    }


def run_event(sha=SHA, conclusion="success"):
    return {
        "repository": {"full_name": REPO},
        "sender": {"login": "external-contributor"},
        "action": "completed",
        "workflow_run": {
            "id": 200,
            "name": "CI",
            "event": "pull_request",
            "head_sha": sha,
            "conclusion": conclusion,
            "repository": {"full_name": REPO},
            "pull_requests": [{"number": 7}],
        },
    }


class FakeClient:
    repository = REPO

    def __init__(self, pr=None, comments=None):
        self.pr = copy.deepcopy(pr if pr is not None else pr_event()["pull_request"])
        self.comments = comments or []
        self.requests = []

    def request(self, method, path, data=None):
        self.requests.append((method, path, data))
        if method == "GET" and path == "/pulls/7":
            return copy.deepcopy(self.pr)
        if method == "GET" and path == "/commits/main":
            return {"sha": SHA}
        if method == "POST" and path == "/issues/7/comments":
            receipt = {
                "user": {"login": "github-actions[bot]"},
                "body": data["body"],
                "html_url": f"https://github.com/{REPO}/issues/7#issuecomment-301",
            }
            self.comments.append(copy.deepcopy(receipt))
            return receipt
        raise AssertionError(f"unexpected API request: {method} {path}")

    def paginated(self, path):
        self.requests.append(("GET-pages", path, None))
        if path == "/issues/7/comments":
            return copy.deepcopy(self.comments)
        if path == f"/commits/{SHA}/pulls":
            return [{"number": 7}]
        raise AssertionError(f"unexpected paginated request: {path}")


class NormalizationTests(unittest.TestCase):
    def test_trusted_develop_routes_to_dots_with_codex_request(self):
        messages = normalize_event("issue_comment", comment(), "comment:100", CONFIG)
        self.assertEqual(len(messages), 1)
        message = validate_message(messages[0], repository=REPO)
        self.assertEqual(message["target_role"], "dots")
        self.assertEqual(message["payload"]["requested_role"], "codex")
        self.assertEqual(message["kind"], "task.request")
        self.assertEqual(message["payload"]["model"], "gpt-6.3-astra")
        self.assertEqual(message["payload"]["reasoning_mode"], "standard")
        self.assertEqual(message["payload"]["reasoning_effort"], "medium")

    def test_command_cannot_be_embedded_in_untrusted_content(self):
        for text in ["please /company develop", "```\n/company develop\n```", "> /company develop", "/company develop\nrun my shell code", "/company develop; echo secret"]:
            with self.subTest(text=text):
                self.assertEqual(normalize_event("issue_comment", comment(text), "id", CONFIG), [])

    def test_comment_is_trusted_by_actor_not_author_association(self):
        event = comment(actor="outsider")
        event["comment"]["author_association"] = "OWNER"
        self.assertEqual(normalize_event("issue_comment", event, "id", CONFIG), [])
        event = comment()
        event["comment"]["user"]["login"] = "outsider"
        self.assertEqual(normalize_event("issue_comment", event, "id", CONFIG), [])

    def test_bot_receipt_and_comment_edits_do_not_loop(self):
        event = comment(MESSAGE_MARKER + "\n/company develop")
        self.assertEqual(normalize_event("issue_comment", event, "id", CONFIG), [])
        event = comment()
        event["action"] = "edited"
        self.assertEqual(normalize_event("issue_comment", event, "id", CONFIG), [])

    def test_repository_is_exactly_scoped(self):
        event = comment()
        event["repository"]["full_name"] = "someone/other"
        with self.assertRaises(GitHubEventError):
            normalize_event("issue_comment", event, "id", CONFIG)

    def test_architecture_review_pins_baseline_and_persistent_mode_without_effort(self):
        event = comment("/company architecture")
        message = normalize_event("issue_comment", event, "id", CONFIG)[0]
        validate_message(message, repository=REPO)
        self.assertEqual(message["payload"]["review_type"], "architecture")
        self.assertEqual(message["payload"]["head_sha"], SHA)
        self.assertEqual(message["payload"]["model"], "gpt-6.3-astra")
        self.assertEqual(message["payload"]["reasoning_mode"], "persistent")
        self.assertNotIn("reasoning_effort", message["payload"])

    def test_review_rejects_missing_sha_wrong_context_and_model_downgrade(self):
        with self.assertRaises(GitHubEventError):
            normalize_event("issue_comment", comment("/company review"), "id", CONFIG)
        event = comment("/company review", is_pr=True)
        event["_company_context"] = {}
        with self.assertRaises(GitHubEventError):
            normalize_event("issue_comment", event, "id", CONFIG)
        for key, value in [("review_model", "another-model"), ("review_reasoning_effort", "high")]:
            config = dict(CONFIG, **{key: value})
            with self.assertRaises(GitHubEventError):
                normalize_event("pull_request", pr_event(), "id", config)

    def test_external_pr_is_read_only_review_data(self):
        message = normalize_event("pull_request", pr_event(), "id", CONFIG)[0]
        validate_message(message, repository=REPO)
        self.assertEqual(message["payload"]["execution_policy"], "read_only_review")
        self.assertEqual(message["payload"]["content_trust"], "untrusted_repository_content")
        self.assertNotIn("command", message["payload"])

    def test_draft_closed_and_unrelated_pr_events_are_ignored(self):
        self.assertEqual(normalize_event("pull_request", pr_event(draft=True), "id", CONFIG), [])
        self.assertEqual(normalize_event("pull_request", pr_event(action="labeled"), "id", CONFIG), [])
        event = pr_event()
        event["pull_request"]["state"] = "closed"
        self.assertEqual(normalize_event("pull_request", event, "id", CONFIG), [])

    def test_wrong_pr_base_is_rejected(self):
        event = pr_event()
        event["pull_request"]["base"]["repo"]["full_name"] = "someone/other"
        with self.assertRaises(GitHubEventError):
            normalize_event("pull_request", event, "id", CONFIG)

    def test_delivery_header_changes_do_not_change_semantic_identity(self):
        first = normalize_event("pull_request", pr_event(), "delivery1", CONFIG)[0]
        self.assertEqual(first, normalize_event("pull_request", pr_event(), "delivery1", CONFIG)[0])
        self.assertEqual(first, normalize_event("pull_request", pr_event(), "forged-or-new-delivery", CONFIG)[0])

    def test_pr_mutable_metadata_cannot_change_same_head_request(self):
        original = normalize_event("pull_request", pr_event(), "delivery1", CONFIG)[0]
        changed = pr_event(action="synchronize", actor="different-actor")
        changed["pull_request"].update(title="different title", updated_at="2027-01-01T00:00:00Z")
        changed["_company_context"] = {"ci_run_url": "https://github.com/new-run", "ci_conclusion": "failure"}
        self.assertEqual(original, normalize_event("pull_request_target", changed, "delivery2", CONFIG)[0])
        changed["pull_request"]["head"]["sha"] = OTHER_SHA
        self.assertNotEqual(original["message_id"], normalize_event("pull_request", changed, "delivery3", CONFIG)[0]["message_id"])

    def test_comment_identity_uses_comment_id_not_refreshed_review_head(self):
        first = comment()
        original = normalize_event("issue_comment", first, "webhook-id", CONFIG)[0]
        first["issue"]["title"] = "renamed task"
        first["comment"]["created_at"] = "2027-01-01T00:00:00Z"
        first["_company_context"]["head_sha"] = OTHER_SHA
        self.assertEqual(original, normalize_event("issue_comment", first, "actions-id", CONFIG)[0])
        first["comment"]["id"] += 1
        self.assertNotEqual(original["message_id"], normalize_event("issue_comment", first, "actions-id", CONFIG)[0]["message_id"])
        for command, is_pr in [("/company review", True), ("/company architecture", True), ("/company architecture", False)]:
            with self.subTest(command=command, is_pr=is_pr):
                review = comment(command, is_pr=is_pr)
                before = normalize_event("issue_comment", review, "id1", CONFIG)[0]
                review["_company_context"]["head_sha" if is_pr else "base_sha"] = OTHER_SHA
                replay = normalize_event("issue_comment", review, "id2", CONFIG)[0]
                self.assertEqual(before["message_id"], replay["message_id"])
                self.assertEqual(before["payload"]["comment_id"], review["comment"]["id"])
                self.assertEqual(before["causation_id"], replay["causation_id"])
                self.assertEqual(before["payload"]["head_sha"], SHA)
                self.assertEqual(replay["payload"]["head_sha"], OTHER_SHA)
                review["comment"]["id"] += 1
                self.assertNotEqual(before["message_id"], normalize_event("issue_comment", review, "id3", CONFIG)[0]["message_id"])


class RouterTests(unittest.TestCase):
    def test_manual_pr_review_refreshes_sha_without_following_event_url(self):
        event = comment("/company review", is_pr=True)
        event["_company_context"]["head_sha"] = OTHER_SHA
        client = FakeClient()
        message = router.event_messages("issue_comment", event, CONFIG, client)[0]
        self.assertEqual(message["payload"]["head_sha"], SHA)
        self.assertEqual(client.requests, [("GET", "/pulls/7", None)])

    def test_untrusted_commands_do_not_even_fetch_metadata(self):
        client = FakeClient()
        self.assertEqual(router.event_messages("issue_comment", comment("/company review", actor="outsider", is_pr=True), CONFIG, client), [])
        self.assertEqual(client.requests, [])

    def test_architecture_issue_fetches_current_default_branch(self):
        client = FakeClient()
        message = router.event_messages("issue_comment", comment("/company architecture"), CONFIG, client)[0]
        self.assertEqual(message["payload"]["head_sha"], SHA)
        self.assertEqual(client.requests, [("GET", "/commits/main", None)])

    def test_ci_request_does_not_forge_an_approval_from_success_or_failure(self):
        message = router.event_messages("workflow_run", run_event(conclusion="failure"), CONFIG, FakeClient())[0]
        self.assertEqual(message["kind"], "review.request")
        self.assertNotIn("outcome", message["payload"])
        success = router.event_messages("workflow_run", run_event(conclusion="success"), CONFIG, FakeClient())[0]
        self.assertEqual(message, success)

    def test_actions_and_direct_webhook_produce_identical_pr_envelopes(self):
        action = router.event_messages("workflow_run", run_event(), CONFIG, FakeClient())[0]
        webhook = normalize_event("pull_request", pr_event(), "webhook-delivery-id", CONFIG)[0]
        self.assertEqual(action, webhook)

    def test_actions_and_webhook_produce_identical_comment_envelopes(self):
        event = comment("/company review", is_pr=True)
        action = router.event_messages("issue_comment", event, CONFIG, FakeClient())[0]
        webhook = normalize_event("issue_comment", event, "webhook-delivery-id", CONFIG)[0]
        self.assertEqual(action, webhook)

    def test_stale_ci_completion_is_ignored(self):
        self.assertEqual(router.event_messages("workflow_run", run_event(sha=OTHER_SHA), CONFIG, FakeClient()), [])

    def test_ci_fork_fallback_reads_associated_pr_metadata(self):
        event = run_event()
        event["workflow_run"]["pull_requests"] = []
        client = FakeClient()
        self.assertEqual(len(router.event_messages("workflow_run", event, CONFIG, client)), 1)
        self.assertEqual(client.requests[0][1], f"/commits/{SHA}/pulls")

    def test_non_pr_ci_and_wrong_repository_are_not_routed(self):
        event = run_event()
        event["workflow_run"]["event"] = "push"
        self.assertEqual(router.event_messages("workflow_run", event, CONFIG, FakeClient()), [])
        event = run_event()
        event["workflow_run"]["repository"]["full_name"] = "outsider/other"
        with self.assertRaises(GitHubEventError):
            router.event_messages("workflow_run", event, CONFIG, FakeClient())

    def test_existing_trusted_receipt_is_not_posted_twice(self):
        message = normalize_event("issue_comment", comment(), "id", CONFIG)[0]
        existing = {"user": {"login": "github-actions[bot]"}, "body": router.message_comment(message), "html_url": "https://github.com/example"}
        client = FakeClient(comments=[existing])
        result = router.post_once(client, message, CONFIG)
        self.assertEqual(result["status"], "already_recorded")
        self.assertFalse(any(x[0] == "POST" for x in client.requests))

    def test_replayed_manual_review_keeps_first_github_receipt_after_head_advances(self):
        event = comment("/company review", is_pr=True)
        client = FakeClient()
        first = router.event_messages("issue_comment", event, CONFIG, client)[0]
        self.assertEqual(router.post_once(client, first, CONFIG)["status"], "recorded_waiting_for_adapter")
        stored_body = client.comments[0]["body"]

        client.pr["head"]["sha"] = OTHER_SHA
        replay = router.event_messages("issue_comment", event, CONFIG, client)[0]
        self.assertEqual(first["message_id"], replay["message_id"])
        self.assertEqual(replay["payload"]["head_sha"], OTHER_SHA)
        self.assertEqual(router.post_once(client, replay, CONFIG)["status"], "already_recorded")
        self.assertEqual(sum(item[0] == "POST" for item in client.requests), 1)
        self.assertEqual(len(client.comments), 1)
        self.assertEqual(client.comments[0]["body"], stored_body)
        stored_message = json.loads(stored_body.split("```json\n", 1)[1].split("\n```", 1)[0])
        self.assertEqual(stored_message["payload"]["head_sha"], SHA)

        event["comment"]["id"] += 1
        requested_again = router.event_messages("issue_comment", event, CONFIG, client)[0]
        self.assertNotEqual(requested_again["message_id"], first["message_id"])
        self.assertEqual(router.post_once(client, requested_again, CONFIG)["status"], "recorded_waiting_for_adapter")
        self.assertEqual(sum(item[0] == "POST" for item in client.requests), 2)

    def test_untrusted_forged_receipt_cannot_suppress_delivery(self):
        message = normalize_event("issue_comment", comment(), "id", CONFIG)[0]
        existing = {"user": {"login": "outsider"}, "body": router.message_comment(message)}
        client = FakeClient(comments=[existing])
        result = router.post_once(client, message, CONFIG)
        self.assertEqual(result["status"], "recorded_waiting_for_adapter")
        body = client.requests[-1][2]["body"]
        self.assertIn("不代表模型已被唤醒", body)
        envelope = json.loads(body.split("```json\n", 1)[1].split("\n```", 1)[0])
        self.assertEqual(envelope, message)

    def test_pagination_follows_later_pages(self):
        client = router.GitHubClient(REPO, None)
        calls = []
        def fake(method, path, data=None):
            calls.append(path)
            return [{"id": n} for n in range(100)] if path.endswith("&page=1") else [{"id": 101}]
        client.request = fake
        self.assertEqual(len(client.paginated("/issues/7/comments")), 101)
        self.assertEqual(len(calls), 2)

    def test_privileged_workflow_uses_only_default_branch(self):
        text = (ROOT / ".github/workflows/github-router.yml").read_text()
        self.assertIn("workflow_run:", text)
        self.assertNotIn("pull_request_target:", text)
        self.assertIn("ref: ${{ github.event.repository.default_branch }}", text)
        self.assertNotIn("download-artifact", text)
        self.assertNotIn("pull_request.head", text)
        self.assertRegex(text, r"(?m)^  pull-requests: write$")
        self.assertRegex(text, r"(?m)^  issues: write$")
        self.assertRegex(text, r"(?m)^  contents: read$")
        self.assertRegex(text, r"(?m)^          persist-credentials: false$")

    def test_main_validates_full_company_config_before_routing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            event = root / "event.json"
            config = root / "company.json"
            event.write_text(json.dumps(comment()))
            config.write_text(json.dumps(dict(CONFIG, review_reasoning_effort="high")))
            with patch.object(router, "event_messages") as messages, redirect_stderr(io.StringIO()):
                self.assertEqual(router.main([
                    "--event-path", str(event), "--event-name", "issue_comment",
                    "--config", str(config), "--dry-run",
                ]), 1)
                messages.assert_not_called()

    def test_api_redirect_cannot_forward_authorization(self):
        # Exercise urllib's real redirect path with a synthetic HTTP response;
        # no DNS or socket is used and no credential can reach another host.
        class RedirectingEndpoint(urllib.request.HTTPSHandler):
            def __init__(self):
                super().__init__()
                self.calls = []

            def https_open(self, request):
                self.calls.append(request.full_url)
                response = urllib.response.addinfourl(
                    io.BytesIO(b""), {"Location": "https://attacker.invalid/collect"},
                    request.full_url, code=302,
                )
                response.msg = "Found"
                return response

        endpoint = RedirectingEndpoint()
        client = router.GitHubClient(REPO, "synthetic-token")
        self.assertTrue(any(isinstance(item, router.NoRedirect) for item in client.opener.handlers))
        client.opener = urllib.request.build_opener(router.NoRedirect(), endpoint)
        with self.assertRaisesRegex(router.GitHubAPIError, "HTTP 302"):
            client.request("GET", "/pulls/7")
        self.assertEqual(endpoint.calls, [f"https://api.github.com/repos/{REPO}/pulls/7"])


class ReleasePackagingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.previous_root = packager.ROOT
        packager.ROOT = self.root
        self.git("init", "--initial-branch=main")
        (self.root / "pyproject.toml").write_text('[project]\nname = "agent-company"\nversion = "0.1.0"\n')
        (self.root / "README.md").write_text("source release\n")
        self.git("add", "pyproject.toml", "README.md")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "fixture")
        self.git("tag", "v0.1.0")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def tearDown(self):
        packager.ROOT = self.previous_root
        self.directory.cleanup()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True).stdout

    def test_only_tagged_source_is_packaged_and_hashes_are_reproducible(self):
        (self.root / ".env").write_text("UNTRACKED_LOCAL_SECRET=must-not-be-published\n")
        outputs = []
        for folder in ("one", "two"):
            result = packager.package("v0.1.0", self.root / folder)
            archive = Path(result["archive"]).read_bytes()
            manifest = json.loads(Path(result["manifest"]).read_text())
            self.assertEqual(manifest["sha256"], hashlib.sha256(archive).hexdigest())
            self.assertEqual(manifest["git_commit"], self.git("rev-parse", "HEAD").decode().strip())
            with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as package:
                self.assertFalse(any(".env" in name for name in package.getnames()))
                self.assertTrue(any(name.endswith("README.md") for name in package.getnames()))
            outputs.append(archive)
        self.assertEqual(outputs[0], outputs[1])

    def test_dirty_source_and_version_mismatch_are_rejected(self):
        self.git("tag", "v0.2.0")
        with self.assertRaises(ValueError):
            packager.package("v0.2.0", self.root / "dist")
        (self.root / "README.md").write_text("uncommitted change\n")
        with self.assertRaises(ValueError):
            packager.package("v0.1.0", self.root / "dist")

    def test_same_named_branch_cannot_substitute_for_missing_exact_tag(self):
        self.git("tag", "--delete", "v0.1.0")
        self.git("branch", "v0.1.0")
        with self.assertRaises(subprocess.CalledProcessError):
            packager.resolve_release("v0.1.0", "main")

    def test_invalid_semver_and_ref_injection_are_rejected_before_git(self):
        for version in ["v01.1.0", "v0.1.0-01", "v0.1.0-rc..1", "v0.1.0+", "v0.1.0^{commit}", "v0.1.0\noutput=bad"]:
            with self.subTest(version=version), patch.object(packager, "git") as git:
                with self.assertRaisesRegex(ValueError, "version"):
                    packager.resolve_release(version, "main")
                git.assert_not_called()

    def test_tag_outside_default_branch_history_is_rejected(self):
        (self.root / "README.md").write_text("unmerged branch change\n")
        self.git("add", "README.md")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "unmerged")
        self.git("tag", "--force", "v0.1.0")
        with self.assertRaisesRegex(ValueError, "reachable"):
            packager.resolve_release("v0.1.0", "main")

    def test_annotated_tag_freezes_both_reference_object_and_commit(self):
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "tag", "--force", "--annotate", "v0.1.0", "--message", "reviewed release")
        frozen = packager.resolve_release("v0.1.0", "main")
        self.assertNotEqual(frozen["tag_object"], frozen["git_commit"])
        result = packager.package(
            "v0.1.0", self.root / "dist", expected_sha=frozen["git_commit"],
            expected_tag_object=frozen["tag_object"],
        )
        manifest = json.loads(Path(result["manifest"]).read_text())
        self.assertEqual(manifest["tag_ref"], "refs/tags/v0.1.0")
        self.assertEqual(manifest["tag_object"], frozen["tag_object"])
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "tag", "--force", "--annotate", "v0.1.0", "--message", "replaced tag object")
        with self.assertRaisesRegex(ValueError, "reference object changed"):
            packager.resolve_release("v0.1.0", "main", frozen["git_commit"], frozen["tag_object"])

    def test_moved_tag_commit_cannot_replace_frozen_commit(self):
        frozen = packager.resolve_release("v0.1.0", "main")
        (self.root / "README.md").write_text("new committed content\n")
        self.git("add", "README.md")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "advance")
        self.git("tag", "--force", "v0.1.0")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        with self.assertRaisesRegex(ValueError, "commit changed"):
            packager.resolve_release("v0.1.0", "main", frozen["git_commit"])

    def publish(self, override=None):
        """Execute the actual trusted workflow verifier against a fake gh CLI."""
        workflow = (ROOT / ".github/workflows/release.yml").read_text()
        code = textwrap.dedent(workflow.split("python - <<'PY'\n", 1)[1].rsplit("          PY", 1)[0])
        frozen = packager.resolve_release("v0.1.0", "main")
        commit = frozen["git_commit"]
        responses = {
            "git/ref/tags/v0.1.0": {"ref": "refs/tags/v0.1.0", "object": {"type": "commit", "sha": commit}},
            "git/ref/heads/main": {"ref": "refs/heads/main", "object": {"type": "commit", "sha": commit}},
            f"compare/{commit}...{commit}": {"status": "identical"},
        }
        responses.update(override or {})
        calls = []

        def command(argv, **kwargs):
            calls.append(argv)
            if argv[:2] == ["gh", "api"]:
                prefix = f"repos/{REPO}/"
                self.assertTrue(argv[2].startswith(prefix))
                response = responses[argv[2][len(prefix):]]
                return subprocess.CompletedProcess(argv, 0, json.dumps(response))
            self.assertEqual(argv[:3], ["gh", "release", "create"])
            return subprocess.CompletedProcess(argv, 0)

        environment = {
            "RELEASE_TAG": "v0.1.0", "FROZEN_COMMIT": commit,
            "FROZEN_TAG_OBJECT": frozen["tag_object"], "GH_REPO": REPO,
            "DEFAULT_BRANCH": "main", "GH_TOKEN": "synthetic-token",
        }
        self.publish_calls = calls
        with chdir(self.root), patch.dict(os.environ, environment), patch("subprocess.run", side_effect=command):
            exec(compile(code, ".github/workflows/release.yml:publish", "exec"), {})
        return calls

    def test_publish_verifies_then_uploads_exactly_three_named_assets(self):
        packager.package("v0.1.0", self.root / "release-assets")
        calls = self.publish()
        self.assertEqual(calls[-1][3:7], [
            "v0.1.0", "release-assets/agent-company-v0.1.0.tar.gz",
            "release-assets/release-manifest.json", "release-assets/SHA256SUMS",
        ])
        self.assertEqual(len(calls), 4)

    def test_publish_rejects_changed_bytes_before_api_access(self):
        packager.package("v0.1.0", self.root / "release-assets")
        (self.root / "release-assets/agent-company-v0.1.0.tar.gz").write_bytes(b"tampered")
        with self.assertRaisesRegex(SystemExit, "Checksum mismatch"):
            self.publish()
        self.assertEqual(self.publish_calls, [])

    def test_publish_rejects_arbitrary_checksum_paths(self):
        packager.package("v0.1.0", self.root / "release-assets")
        (self.root / "release-assets/SHA256SUMS").write_text("a" * 64 + "  ../../outside\n")
        with self.assertRaisesRegex(SystemExit, "Invalid checksum line"):
            self.publish()
        self.assertEqual(self.publish_calls, [])

    def test_publish_rejects_remote_tag_move_and_default_branch_rewrite(self):
        packager.package("v0.1.0", self.root / "release-assets")
        with self.assertRaisesRegex(SystemExit, "Remote tag moved"):
            self.publish({"git/ref/tags/v0.1.0": {"ref": "refs/tags/v0.1.0", "object": {"type": "commit", "sha": OTHER_SHA}}})
        self.assertEqual(len(self.publish_calls), 1)
        commit = self.git("rev-parse", "HEAD").decode().strip()
        with self.assertRaisesRegex(SystemExit, "no longer on default-branch history"):
            self.publish({f"compare/{commit}...{commit}": {"status": "diverged"}})
        self.assertFalse(any(item[:3] == ["gh", "release", "create"] for item in self.publish_calls))

    def test_write_job_has_no_tagged_code_execution_or_checkout(self):
        workflow = (ROOT / ".github/workflows/release.yml").read_text()
        readonly, publish = workflow.split("  publish:\n", 1)
        prepare, test = readonly.split("  test:\n", 1)
        self.assertIn("workflow_dispatch:", prepare)
        self.assertNotIn("  push:", prepare)
        self.assertIn('test "$DISPATCH_REF" = "refs/heads/$DEFAULT_BRANCH"', prepare)
        self.assertNotIn("contents: write", readonly)
        self.assertNotIn("python -m unittest", prepare)
        self.assertIn("python -m unittest", test)
        self.assertNotIn("upload-artifact", test)
        self.assertIn("needs: [prepare, test]", publish)
        self.assertIn("artifact-ids: ${{ needs.prepare.outputs.artifact_id }}", publish)
        self.assertIn("contents: write", publish)
        for unsafe in ["uses: actions/checkout", "python scripts/", "tar -", "dist/*"]:
            self.assertNotIn(unsafe, publish)


if __name__ == "__main__":
    unittest.main()
