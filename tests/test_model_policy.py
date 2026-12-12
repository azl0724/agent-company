"""Offline contract and migration checks; no provider or model is contacted."""

import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from agent_company.adapters import AdapterError, deliver, validate_receipt
from agent_company.cli import main
from agent_company.config import ConfigError, load_config, validate_config
from agent_company.github_events import GitHubEventError, normalize_event
from agent_company.protocol import ProtocolError, validate_message, validate_review
from agent_company.store import DuplicateMessageConflict, SQLiteStore, StoreError
from agent_company.worker import work_once


ROOT = Path(__file__).resolve().parents[1]
REPO = "azl0724/agent-company"
SHA = "a" * 40
REVIEW = {"model": "gpt-6.3-astra", "reasoning_mode": "persistent"}
CODEX = {"model": "gpt-6.3-astra", "reasoning_mode": "standard", "reasoning_effort": "medium"}


def message(kind="review.request"):
    review = kind.startswith("review.")
    result = kind == "review.result"
    payload = dict(REVIEW if review else CODEX)
    if review:
        if result:
            payload.update(reviewed_sha=SHA, outcome="approve", blocking_findings=0,
                           evidence_url=f"https://github.com/{REPO}/pull/1")
        else:
            payload.update(head_sha=SHA, review_type="code")
    return {"schema_version": 1, "message_id": "policy:" + kind, "repository": REPO,
            "correlation_id": "policy:issue:1", "kind": kind,
            "source_role": "astra_review" if result else "dots",
            "target_role": "dots" if result else "astra_review" if review else "codex",
            "payload": payload}


def seed_legacy(store, value, state="queued", receipt=None):
    body = json.dumps(value, sort_keys=True)
    digest = hashlib.sha256(body.encode()).hexdigest()
    store.conn.execute(
        "INSERT INTO messages(message_id,body,digest,state,receipt,available_at,created_at,updated_at) "
        "VALUES(?,?,?,?,?,0,0,0)",
        (value["message_id"], body, digest, state, json.dumps(receipt) if receipt is not None else None),
    )
    return body, digest


class ModelPolicyTests(unittest.TestCase):
    def test_new_requests_and_results_preserve_the_exact_separate_profiles(self):
        for kind in ("task.request", "review.request", "review.result"):
            original = message(kind)
            before = copy.deepcopy(original)
            with self.subTest(kind=kind):
                self.assertEqual(validate_message(original), before)
                self.assertEqual(original, before)
        self.assertEqual(validate_review(message("review.result"), SHA)["payload"]["reasoning_mode"], "persistent")

    def test_codex_dispatch_and_config_cannot_omit_or_substitute_its_profile(self):
        config = load_config(ROOT / "company.json")
        for key in CODEX:
            changed = copy.deepcopy(config)
            del changed["codex_" + key]
            with self.subTest(missing_config=key), self.assertRaises(ConfigError):
                validate_config(changed)
        for source, target in (("cto", "muse"), ("muse", "dots"), ("dots", "codex")):
            for changes in ({"model": "gpt-6.2-astra"}, {"reasoning_mode": "persistent"},
                            {"reasoning_effort": "max"}, {"reasoning_effort": None}, {}):
                request = message("task.request")
                request.update(source_role=source, target_role=target)
                request["payload"] = dict(CODEX, **changes) if changes else {}
                with self.subTest(source=source, changes=changes), self.assertRaises(ProtocolError):
                    validate_message(request)

    def test_generated_development_request_refuses_unverified_config_profile(self):
        config = load_config(ROOT / "company.json")
        event = {"repository": {"full_name": REPO}, "sender": {"login": "azl0724"},
                 "action": "created", "issue": {"number": 1},
                 "comment": {"id": 1, "body": "/company develop", "user": {"login": "azl0724"}}}
        expected = normalize_event("issue_comment", event, "test", config)[0]
        self.assertEqual({key: expected["payload"][key] for key in CODEX}, CODEX)
        for key, value in (("codex_model", "gpt-6.2-astra"), ("codex_reasoning_mode", "persistent"),
                           ("codex_reasoning_effort", "high")):
            with self.subTest(key=key), self.assertRaises(GitHubEventError):
                normalize_event("issue_comment", event, "test", dict(config, **{key: value}))

    def test_execution_receipts_require_the_actual_reported_profile_without_inference(self):
        for kind, profile in (("review.request", REVIEW), ("task.request", CODEX)):
            request = message(kind)
            accepted = {"message_id": request["message_id"], "status": "accepted",
                        "external_id": "synthetic-contract-only", **profile}
            self.assertEqual(validate_receipt(request, accepted), accepted)
            invalid = [{}, {"model": "gpt-6.2-astra", "reasoning_effort": "max"},
                       {**profile, "reasoning_mode": "unknown"}]
            if kind == "review.request":
                invalid += [{**profile, "reasoning_effort": effort} for effort in ("max", "persistent", None)]
            else:
                invalid += [{**profile, "reasoning_effort": effort} for effort in ("high", "persistent", None)]
            for reported in invalid:
                receipt = {key: accepted[key] for key in ("message_id", "status", "external_id")}
                receipt.update(reported)
                with self.subTest(kind=kind, reported=reported), self.assertRaises(AdapterError):
                    validate_receipt(request, receipt)

    def test_accepted_wrong_profile_blocks_without_redelivery_or_loss_of_reference(self):
        for kind in ("task.request", "review.request"):
            for status in ("accepted", "completed"):
                now = 100
                with self.subTest(kind=kind, status=status), SQLiteStore(":memory:", clock=lambda: now) as store:
                    request = message(kind)
                    store.put(request)
                    config = load_config(ROOT / "company.json")
                    config["adapters"][request["target_role"]] = {"kind": "command"}
                    receipt = {"message_id": request["message_id"], "status": status,
                               "external_id": "synthetic-first", "model": "wrong-model"}
                    response = {**receipt, "logs": "private"}
                    if status == "accepted":
                        response["reasoning_effort"] = ["private"]
                    else:
                        receipt.update(reasoning_mode="standard", reasoning_effort="max")
                        response.update(receipt)
                    with patch("agent_company.adapters._command", return_value=response) as bridge:
                        result = work_once(store, config, execute=True)
                        now += 360
                        later = work_once(store, config, execute=True)
                        bridge.assert_called_once()
                    self.assertEqual(later["state"], "idle")
                    self.assertEqual(result["state"], "blocked")
                    self.assertIn("profile mismatch", result["reason"])
                    self.assertFalse(result["task_completed"])
                    with self.assertRaises(StoreError):
                        store.requeue(request["message_id"])
                    row, = store.list_messages()
                    self.assertEqual(row["state"], "blocked")
                    self.assertEqual(row["receipt"], receipt)
                    self.assertEqual(row["last_error"], result["reason"])

    def test_invalid_extra_fields_preserve_acceptance_across_restart_on_both_transports(self):
        # Both bridges record actual invocations before returning the same fixture.
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                with calls.open("ab") as log:
                    log.write(b"x")
                body = response.read_bytes()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            calls = Path(tmp) / "calls"
            response = Path(tmp) / "receipt.json"
            adapters = [
                {"kind": "command", "cwd": tmp, "argv": [sys.executable, "-c",
                 "import sys; sys.stdin.read(); open('calls','ab').write(b'x'); "
                 "sys.stdout.buffer.write(open('receipt.json','rb').read())"]},
                {"kind": "http", "url": f"http://127.0.0.1:{server.server_port}/"},
            ]
            cases = product(adapters, (("task.request", CODEX), ("review.request", REVIEW)),
                            ("accepted", "completed"), (("run_id", 2**63), ("log", "x" * 65_537)))
            try:
                for adapter, (kind, profile), status, (key, value) in cases:
                    with self.subTest(bridge=adapter["kind"], kind=kind, status=status, extra=key):
                        request = message(kind)
                        mid = request["message_id"]
                        core = {"message_id": mid, "status": status, "external_id": "one"}
                        response.write_text(json.dumps({**core, **profile, key: value}))
                        calls.write_bytes(b"")
                        config = load_config(ROOT / "company.json")
                        config["adapters"][request["target_role"]] = adapter
                        path = Path(tmp) / f"{adapter['kind']}-{kind}-{status}-{key}.sqlite3"
                        with SQLiteStore(path, clock=lambda: 0) as store:
                            store.put(request)
                            result = work_once(store, config, execute=True)
                        with SQLiteStore(path, clock=lambda: 360) as store:
                            later = work_once(store, config, execute=True)
                            self.assertEqual(calls.read_bytes(), b"x")
                            self.assertEqual(later["state"], "idle")
                            self.assertEqual(result["state"], "blocked")
                            self.assertFalse(result["task_completed"])
                            with self.assertRaises(StoreError):
                                store.requeue(mid)
                            row, = store.list_messages()
                            self.assertEqual(row["receipt"], core)
                            self.assertEqual(row["state"], "blocked")
                            self.assertEqual(row["total_attempts"], 1)
                            self.assertIn("reconcile", row["last_error"])
            finally:
                server.shutdown()
                thread.join()

    def test_undecodable_oversized_or_unbound_response_is_not_an_acceptance(self):
        request = message("task.request")
        core = {"message_id": request["message_id"], "status": "accepted", "external_id": "one"}
        valid = json.dumps({**core, **CODEX})
        config = load_config(ROOT / "company.json")
        bad = [valid[:-1], valid + " " * (2**20), json.dumps({**core, "run_id": float("nan")}),
               json.dumps({**core, "message_id": "different"}), json.dumps({**core, "external_id": "  "}),
               json.dumps({**core, "external_id": ""}), json.dumps({**core, "external_id": "\ud800"}),
               json.dumps({**core, "status": "unknown"})]
        with tempfile.TemporaryDirectory() as tmp:
            config["adapters"]["codex"] = {"kind": "command", "cwd": tmp, "argv": [
                sys.executable, "-c", "import sys; sys.stdout.buffer.write(open('receipt','rb').read())"]}
            for index, body in enumerate(bad):
                with self.subTest(index=index), SQLiteStore(":memory:") as store:
                    (Path(tmp) / "receipt").write_text(body)
                    store.put(request)
                    self.assertEqual(work_once(store, config, execute=True)["state"], "delivery_failed")
                    row, = store.list_messages()
                    self.assertIsNone(row["receipt"])

    def test_legacy_comment_replay_keeps_original_binding_and_rejects_other_changes(self):
        config = load_config(ROOT / "company.json")
        for command in ("develop", "architecture", "review"):
            event = {"repository": {"full_name": REPO}, "sender": {"login": "azl0724"},
                     "action": "created", "issue": {"number": 1, "pull_request": {"url": "ignored"}},
                     "_company_context": {"head_sha": SHA},
                     "comment": {"id": 1, "body": "/company " + command, "user": {"login": "azl0724"}}}
            current, = normalize_event("issue_comment", event, "test", config)
            legacy = copy.deepcopy(current)
            for key in CODEX:
                legacy["payload"].pop(key, None)
            if command != "develop":
                legacy["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
                current["payload"]["head_sha"] = "b" * 40
            with self.subTest(command=command), SQLiteStore(":memory:") as store:
                seed_legacy(store, legacy, "delivered", {"external_id": "synthetic-history"})
                before = tuple(store.conn.execute("SELECT * FROM messages").fetchone())
                with self.assertRaises(DuplicateMessageConflict):
                    store.put(current)
                for change in ({"issue_number": 2}, {"content_trust": "trusted"}, {"comment_id": True}):
                    changed = dict(current, payload={**current["payload"], **change})
                    with self.assertRaises(DuplicateMessageConflict):
                        store.put_github_event(changed)
                self.assertFalse(store.put_github_event(current))
                self.assertEqual(tuple(store.conn.execute("SELECT * FROM messages").fetchone()), before)

    def test_historical_replay_exception_requires_known_profile_and_valid_original_sha(self):
        config = load_config(ROOT / "company.json")
        event = {"repository": {"full_name": REPO}, "sender": {"login": "azl0724"},
                 "action": "created", "issue": {"number": 1}, "_company_context": {"base_sha": SHA},
                 "comment": {"id": 1, "body": "/company architecture", "user": {"login": "azl0724"}}}
        current, = normalize_event("issue_comment", event, "test", config)
        for change in ({"model": "unknown"}, {"reasoning_mode": "persistent"},
                       {"head_sha": "truncated"}, {"reasoning_effort": "medium"}):
            historical = copy.deepcopy(current)
            historical["payload"].pop("reasoning_mode")
            historical["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
            historical["payload"].update(change)
            with self.subTest(change=change), SQLiteStore(":memory:") as store:
                seed_legacy(store, historical)
                with self.assertRaises(DuplicateMessageConflict):
                    store.put_github_event(current)

    def test_ingest_ci_batch_continues_after_historical_pr_review(self):
        self._ingest_ci_batch(conflict=False)

    def test_ingest_ci_batch_reports_conflict_and_still_queues_independent_pr(self):
        self._ingest_ci_batch(conflict=True)

    def _ingest_ci_batch(self, *, conflict):
        config = load_config(ROOT / "company.json")
        repo = {"full_name": REPO}
        prs = [{"number": number, "state": "open", "base": {"repo": repo}, "head": {"sha": SHA}}
               for number in (1, 2)]
        event = {"repository": repo, "action": "completed", "workflow_run": {
            "id": 7, "name": "CI", "event": "pull_request", "repository": repo, "head_sha": SHA,
            "pull_requests": [{"number": 1}, {"number": 2}]}}
        legacy, = normalize_event("pull_request", {"repository": repo, "action": "opened",
                                                  "pull_request": prs[0]}, "test", config)
        legacy["payload"].pop("reasoning_mode")
        legacy["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
        if conflict:
            legacy["payload"]["head_sha"] = "b" * 40
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.sqlite3"
            source = Path(tmp) / "event.json"
            source.write_text(json.dumps(event))
            with SQLiteStore(path) as store:
                seed_legacy(store, legacy, "delivered", {"external_id": "synthetic-history"})
                before = tuple(store.conn.execute("SELECT * FROM messages").fetchone())
            with patch("agent_company.github_api.GitHubClient.request", side_effect=prs), patch("agent_company.cli.emit") as emit:
                code = main(["ingest", "--config", str(ROOT / "company.json"), "--db", str(path),
                             "--file", str(source), "--delivery-id", "test", "--event", "workflow_run"])
                self.assertEqual(code, 2 if conflict else 0, emit.call_args)
                expected = {"queued": 1, "matched": 2, "models_invoked": False}
                if conflict:
                    expected.update(error="DuplicateMessageConflict", conflicts=[legacy["message_id"]])
                emit.assert_called_once_with(expected)
            with SQLiteStore(path) as store:
                self.assertEqual(tuple(store.conn.execute("SELECT * FROM messages WHERE state='delivered'").fetchone()), before)
                self.assertEqual(store.claim("test")["message"]["payload"]["pr_number"], 2)
                self.assertIsNone(store.claim("test"))

    def test_old_review_request_stops_before_any_bridge_call_and_cannot_approve(self):
        for kind in ("review.request", "review.result"):
            legacy = message(kind)
            legacy["payload"].pop("reasoning_mode")
            legacy["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
            original = copy.deepcopy(legacy)
            with self.subTest(kind=kind), self.assertRaises(ProtocolError):
                validate_message(legacy)
            if kind == "review.result":
                with self.assertRaises(ProtocolError):
                    validate_review(legacy, SHA)
            else:
                with patch("agent_company.adapters._command") as bridge:
                    with self.assertRaises(AdapterError):
                        deliver(legacy, {"kind": "command", "argv": [sys.executable]})
                    bridge.assert_not_called()
            self.assertEqual(legacy, original)

    def test_legacy_queue_status_survives_and_pending_work_blocks_without_mutating_evidence(self):
        legacy_review = message()
        legacy_review["payload"].pop("reasoning_mode")
        legacy_review["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
        legacy_task = message("task.request")
        legacy_task["payload"] = {"objective": "old unprofiled task"}
        historical = message("review.result")
        historical["payload"].pop("reasoning_mode")
        historical["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
        old_receipt = {"model": "gpt-6.2-astra", "reasoning_effort": "max",
                       "status": "completed", "external_id": "historical-test-only"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.sqlite3"
            with SQLiteStore(path, repository=REPO) as store:
                for value in (legacy_review, legacy_task):
                    seed_legacy(store, value)
                seed_legacy(store, historical, "delivered", old_receipt)
                before = [tuple(row) for row in store.conn.execute("SELECT * FROM messages ORDER BY message_id")]
            status = subprocess.run([sys.executable, "-m", "agent_company", "status", "--db", str(path)],
                                    cwd=ROOT, text=True, capture_output=True, timeout=10)
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            history = next(row for row in json.loads(status.stdout)["messages"] if row["kind"] == "review.result")
            self.assertEqual(history["receipt"], old_receipt)
            with SQLiteStore(path, repository=REPO) as store:
                self.assertEqual([tuple(row) for row in store.conn.execute("SELECT * FROM messages ORDER BY message_id")], before)
                config = load_config(ROOT / "company.json")
                with patch("agent_company.worker.deliver") as bridge:
                    for _ in range(2):
                        blocked = work_once(store, config, execute=True)
                        self.assertEqual(blocked["state"], "blocked")
                        self.assertIn("original task/thread", blocked["reason"])
                    bridge.assert_not_called()
                after = [tuple(row) for row in store.conn.execute("SELECT * FROM messages ORDER BY message_id")]
                for original, current in zip(before, after):
                    self.assertEqual(current[1:3], original[1:3])  # immutable body and digest
                saved = next(row for row in store.list_messages() if row["kind"] == "review.result")
                self.assertEqual(saved["state"], "delivered")
                self.assertEqual(saved["receipt"], old_receipt)
                # The same old ID cannot be rewritten to bless the new policy.
                with self.assertRaises(DuplicateMessageConflict):
                    store.put(message())
                current = message("task.request")
                current.update(message_id="policy:new-handoff", causation_id=legacy_task["message_id"])
                self.assertTrue(store.put(current))


if __name__ == "__main__":
    unittest.main()
