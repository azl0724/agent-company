"""Offline contract and migration checks; no provider or model is contacted."""

import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_company.adapters import AdapterError, deliver, validate_receipt
from agent_company.config import ConfigError, load_config, validate_config
from agent_company.github_events import GitHubEventError, normalize_event
from agent_company.protocol import ProtocolError, validate_message, validate_review
from agent_company.store import DuplicateMessageConflict, SQLiteStore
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
