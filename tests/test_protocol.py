import copy
import unittest

from agent_company.protocol import ProtocolError, canonical_json, validate_message, validate_review
from agent_company.model_policy import profile_for


REPO = "azl0724/agent-company"
SHA = "a" * 40


def task(**updates):
    value = {
        "schema_version": 1, "message_id": "github:issue:12:opened", "repository": REPO,
        "correlation_id": "issue:12", "kind": "task.request", "source_role": "muse",
        "target_role": "dots", "payload": {"issue_number": 12, "requested_role": "codex", "title": "实现目标", **profile_for("codex")},
    }
    value.update(updates)
    return value


def review_request():
    return task(kind="review.request", source_role="dots", target_role="astra_review", payload={
        **profile_for("astra_review"), "head_sha": SHA,
        "review_type": "code", "pr_number": 1, "requested_role": "astra_review",
    })


def review_result():
    return task(kind="review.result", source_role="astra_review", target_role="dots", payload={
        **profile_for("astra_review"), "reviewed_sha": SHA,
        "outcome": "approve", "blocking_findings": 0,
        "evidence_url": f"https://github.com/{REPO}/pull/1#issuecomment-123",
    })


class ProtocolTests(unittest.TestCase):
    def test_roundtrip_detaches_mutable_payload(self):
        original = task()
        result = validate_message(original, REPO.upper())
        original["payload"]["title"] = "changed"
        self.assertEqual(result["payload"]["title"], "实现目标")

    def test_schema_version_is_not_boolean(self):
        for version in (True, "1", 2):
            with self.subTest(version=version), self.assertRaises(ProtocolError):
                validate_message(task(schema_version=version))

    def test_missing_and_unknown_fields_are_rejected(self):
        for field in task():
            value = task()
            del value[field]
            with self.subTest(field=field), self.assertRaises(ProtocolError):
                validate_message(value)
        with self.assertRaises(ProtocolError):
            validate_message(task(shell="do-not-execute"))

    def test_known_roles_and_allowed_delegation(self):
        validate_message(task(source_role="codex", target_role="deepseek", payload={"goal": "implementation"}))
        validate_message(task(source_role="deepseek", target_role="codex", kind="task.result", payload={"status": "completed"}))
        for changes in (
            {"source_role": "unknown"}, {"target_role": "unknown"},
            {"source_role": "dots", "target_role": "deepseek"},
            {"source_role": "codex", "target_role": "codex"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ProtocolError):
                validate_message(task(**changes))

    def test_implementation_goes_through_muse_and_dots_before_codex_delegates(self):
        payload = {"issue_number": 12, "requested_role": "codex", "goal": "a bounded implementation", **profile_for("codex")}
        for source, target in (("cto", "muse"), ("muse", "dots"), ("dots", "codex")):
            with self.subTest(source=source, target=target):
                envelope = validate_message(task(source_role=source, target_role=target, payload=payload))
                self.assertEqual(envelope["payload"], payload)
        validate_message(task(source_role="codex", target_role="deepseek",
                              payload={"requested_role": "deepseek", "goal": "bounded subtask"}))

    def test_requested_executor_cannot_turn_a_relay_into_another_dispatcher(self):
        for source, target in (("cto", "muse"), ("muse", "dots"), ("dots", "codex")):
            for requested in ("cto", "muse", "dots", "deepseek"):
                with self.subTest(source=source, target=target, requested=requested), self.assertRaises(ProtocolError):
                    validate_message(task(source_role=source, target_role=target,
                                          payload={"requested_role": requested}))
        with self.assertRaises(ProtocolError):
            validate_message(task(source_role="codex", target_role="deepseek", payload={"requested_role": "codex"}))

    def test_responsibility_does_not_grant_direct_transport_routes(self):
        bypasses = (
            (task(), "ceo", "cto"),
            (task(), "cto", "dots"),
            (task(), "muse", "codex"),
            (task(kind="task.result"), "codex", "cto"),
            (task(kind="task.result"), "dots", "cto"),
            (review_request(), "muse", "astra_review"),
            (review_request(), "codex", "dots"),
            (review_request(), "dots", "muse"),
            (review_result(), "astra_review", "cto"),
            (review_result(), "astra_review", "codex"),
            (review_result(), "dots", "cto"),
        )
        for message, source, target in bypasses:
            message.update(source_role=source, target_role=target)
            with self.subTest(kind=message["kind"], source=source, target=target), self.assertRaises(ProtocolError):
                validate_message(message)

    def test_results_and_blockers_return_to_muse_before_cto(self):
        hops = (("deepseek", "codex"), ("codex", "dots"), ("dots", "muse"), ("muse", "cto"))
        for kind in ("task.result", "task.blocked"):
            for source, target in hops:
                with self.subTest(kind=kind, source=source, target=target):
                    validate_message(task(kind=kind, source_role=source, target_role=target,
                                          payload={"reason": "External task needs operator input"}))

    def test_relayed_review_keeps_its_profile_and_current_commit_requirement(self):
        original = review_result()
        for source, target in (("astra_review", "dots"), ("dots", "muse"), ("muse", "cto"),
                               ("muse", "dots"), ("dots", "codex")):
            message = copy.deepcopy(original)
            message.update(source_role=source, target_role=target)
            with self.subTest(source=source, target=target):
                result = validate_review(message, SHA)
                self.assertEqual(result["payload"], original["payload"])
                with self.assertRaisesRegex(ProtocolError, "stale"):
                    validate_review(message, "b" * 40)
                message["payload"]["reasoning_effort"] = "high"
                with self.assertRaises(ProtocolError):
                    validate_message(message)

    def test_repository_boundary_and_invalid_repository_names(self):
        with self.assertRaises(ProtocolError):
            validate_message(task(), "someone/else")
        for name in ("https://github.com/a/b", "../repo", "owner/..", "owner/name/extra", "owner/"):
            with self.subTest(name=name), self.assertRaises(ProtocolError):
                validate_message(task(repository=name))

    def test_required_review_profile_cannot_be_downgraded(self):
        for factory in (review_request, review_result):
            for key, value in (("model", "gpt-6.2-astra"), ("model", "gpt-6.2-sol"),
                               ("reasoning_mode", "standard"), ("reasoning_mode", None),
                               ("reasoning_effort", "persistent"), ("reasoning_effort", "max"),
                               ("reasoning_effort", "high"), ("reasoning_effort", None)):
                message = factory()
                message["payload"][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ProtocolError):
                    validate_message(message)

    def test_review_cannot_hide_in_an_ordinary_task(self):
        with self.assertRaises(ProtocolError):
            validate_message(task(payload={"requested_role": "astra_review"}))
        with self.assertRaises(ProtocolError):
            validate_message(task(payload={"requested_role": "deepseek"}))

    def test_review_request_requires_full_commit_and_type(self):
        for key, value in (("head_sha", "abc123"), ("head_sha", "g" * 40), ("review_type", "anything"), ("review_type", [])):
            message = review_request()
            message["payload"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ProtocolError):
                validate_message(message)
        request = review_request()
        request["payload"]["review_type"] = "architecture"
        validate_message(request)

    def test_review_result_must_match_current_head(self):
        self.assertEqual(validate_review(review_result(), SHA)["payload"]["outcome"], "approve")
        with self.assertRaisesRegex(ProtocolError, "stale"):
            validate_review(review_result(), "b" * 40)
        with self.assertRaisesRegex(ProtocolError, "not a review result"):
            validate_review(review_request(), SHA)

    def test_blocking_findings_prevent_approval(self):
        for count in (1, -1, True, "0"):
            result = review_result()
            result["payload"]["blocking_findings"] = count
            with self.subTest(count=count), self.assertRaises(ProtocolError):
                validate_message(result)
        result = review_result()
        result["payload"].update(outcome="changes_requested", blocking_findings=2)
        validate_message(result)

    def test_unknown_outcome_is_not_a_pass(self):
        for outcome in ("completed", "unknown", "accepted", [], None):
            result = review_result()
            result["payload"]["outcome"] = outcome
            with self.subTest(outcome=outcome), self.assertRaises(ProtocolError):
                validate_message(result)

    def test_review_evidence_is_in_the_same_github_repository(self):
        bad = (
            "http://github.com/azl0724/agent-company/pull/1",
            "https://github.com.example/azl0724/agent-company/pull/1",
            "https://github.com/other/repo/pull/1",
            "https://user@github.com/azl0724/agent-company/pull/1",
            "https://github.com:443/azl0724/agent-company/pull/1",
            "https://github.com/azl0724/agent-company/../other/pull/1",
            "https://github.com/azl0724/agent-company/%2e%2e/other/pull/1",
        )
        for url in bad:
            result = review_result()
            result["payload"]["evidence_url"] = url
            with self.subTest(url=url), self.assertRaises(ProtocolError):
                validate_message(result)

    def test_issue_numbers_are_positive_integers(self):
        for value in (-1, 0, True, "12"):
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                validate_message(task(payload={"issue_number": value}))

    def test_blocked_requires_reason(self):
        valid = task(kind="task.blocked", source_role="dots", target_role="muse", payload={"reason": "adapter unconfigured"})
        validate_message(valid)
        for reason in ("", "  ", None):
            invalid = copy.deepcopy(valid)
            invalid["payload"]["reason"] = reason
            with self.subTest(reason=reason), self.assertRaises(ProtocolError):
                validate_message(invalid)

    def test_timestamp_is_aware_and_identifiers_are_bounded(self):
        validate_message(task(created_at="2026-11-29T08:00:00+08:00"))
        for stamp in ("2026-11-29T08:00:00", "yesterday", None):
            with self.subTest(stamp=stamp), self.assertRaises(ProtocolError):
                validate_message(task(created_at=stamp))
        with self.assertRaises(ProtocolError):
            validate_message(task(message_id="x" * 193))

    def test_bounded_json_rejects_non_json_and_oversize_content(self):
        for value in (float("nan"), float("inf"), b"binary", {1: "nonstring key"}, "a" * 65_537):
            with self.subTest(value_type=type(value)), self.assertRaises(ProtocolError):
                validate_message(task(payload={"content": value}))
        nested = []
        for _ in range(15):
            nested = [nested]
        with self.assertRaises(ProtocolError):
            validate_message(task(payload={"nested": nested}))
        with self.assertRaises(ProtocolError):
            validate_message(task(payload={"content": ["a" * 60_000] * 5}))

    def test_serialization_is_deterministic(self):
        self.assertEqual(canonical_json({"z": 1, "a": 2}), canonical_json({"a": 2, "z": 1}))


if __name__ == "__main__":
    unittest.main()
