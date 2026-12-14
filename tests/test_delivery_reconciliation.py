"""Accident regressions: an ambiguous transport must not repeat a side effect."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from agent_company.config import load_config
from agent_company.model_policy import profile_for
from agent_company.protocol import canonical_json
from agent_company.store import SQLiteStore, StoreError
from agent_company.worker import work_once


ROOT = Path(__file__).resolve().parents[1]
REPO = "azl0724/agent-company"


def message(number=1):
    return {"schema_version": 1, "message_id": f"accident:{number}", "repository": REPO,
            "correlation_id": "accident:recovery", "kind": "task.request",
            "source_role": "dots", "target_role": "codex",
            "payload": {"objective": "synthetic side effect", **profile_for("codex")}}


def acceptance(number=1):
    return {"message_id": message(number)["message_id"], "status": "accepted",
            "external_id": f"synthetic-task:{number}", **profile_for("codex")}


class Clock:
    value = 1000.0

    def __call__(self):
        return self.value


class DeliveryReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.path = self.directory / "queue.sqlite3"
        self.counter = self.directory / "effects.txt"
        self.clock = Clock()
        self.config = load_config(ROOT / "company.json")
        self.store = SQLiteStore(self.path, repository=REPO, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def command(self, mode="accepted"):
        # fsync makes the independent side effect survive loss of the bridge.
        code = """import json, os, sys, time
m = json.load(sys.stdin)
with open(sys.argv[1], 'a') as effects:
    effects.write(m['message_id'] + '\\n')
    effects.flush()
    os.fsync(effects.fileno())
mode = sys.argv[2]
if mode == 'timeout':
    time.sleep(5)
elif mode == 'bad-json':
    print('{')
elif mode == 'nonzero':
    sys.exit(7)
else:
    print(json.dumps({'message_id': m['message_id'], 'status': 'accepted',
                      'external_id': 'synthetic-task:1', **m['payload']}), flush=True)
    if mode == 'accepted-nonzero':
        sys.exit(7)
    if mode == 'accepted-stderr-limit':
        sys.stderr.buffer.write(b'x' * (1_048_576 + 8192))
        sys.stderr.buffer.flush()
"""
        return {"kind": "command", "argv": [sys.executable, "-c", code, str(self.counter), mode],
                "timeout_seconds": 0.4 if mode == "timeout" else 2}

    def effects(self):
        return self.counter.read_text().splitlines() if self.counter.exists() else []

    def restart(self, advance=400):
        self.store.close()
        self.clock.value += advance
        self.store = SQLiteStore(self.path, repository=REPO, clock=self.clock)

    def row(self, number=1):
        return next(row for row in self.store.list_messages()
                    if row["message_id"] == message(number)["message_id"])

    def unknown(self):
        value = message()
        self.store.put(value)
        claimed = self.store.claim("interrupted-worker", 1)
        dispatch = self.store.begin_dispatch(value["message_id"], "interrupted-worker",
                                             lease_token=claimed["lease_token"])
        self.store.block(value["message_id"], "interrupted-worker", "synthetic unknown outcome",
                         lease_token=claimed["lease_token"])
        return dispatch

    def assert_unknown_survives_restart(self, mode):
        self.config["adapters"]["codex"] = self.command(mode)
        self.store.put(message())
        result = work_once(self.store, self.config, execute=True)
        self.assertEqual(result["state"], "blocked")
        self.assertTrue(result["delivery_unknown"])
        self.assertFalse(result["task_completed"])
        dispatch = self.row()["dispatch_id"]
        self.assertTrue(dispatch)
        self.assertIsNone(self.row()["receipt"])
        self.assertEqual(self.effects(), [message()["message_id"]])
        self.restart()
        self.assertEqual(self.row()["dispatch_id"], dispatch)
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_side_effect_then_timeout_is_not_dispatched_again(self):
        self.assert_unknown_survives_restart("timeout")

    def test_side_effect_then_broken_json_is_not_dispatched_again(self):
        self.assert_unknown_survives_restart("bad-json")

    def test_side_effect_then_nonzero_exit_is_not_dispatched_again(self):
        self.assert_unknown_survives_restart("nonzero")

    def assert_acceptance_survives_transport_failure(self, mode):
        self.config["adapters"]["codex"] = self.command(mode)
        self.store.put(message())
        result = work_once(self.store, self.config, execute=True)
        self.assertEqual(result["state"], "blocked")
        self.assertFalse(result["task_completed"])
        original = self.row()["receipt"]
        self.assertEqual(original, acceptance())
        self.assertTrue(self.row()["dispatch_id"])
        self.restart()
        self.assertEqual(self.row()["receipt"], original)
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_valid_receipt_then_nonzero_exit_preserves_acceptance(self):
        self.assert_acceptance_survives_transport_failure("accepted-nonzero")

    def test_valid_receipt_then_stderr_limit_preserves_acceptance(self):
        self.assert_acceptance_survives_transport_failure("accepted-stderr-limit")

    def test_http_post_then_connection_loss_is_not_dispatched_again(self):
        received = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append((body["message_id"], self.headers["Idempotency-Key"]))
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.config["adapters"]["codex"] = {
                "kind": "http", "url": f"http://127.0.0.1:{server.server_port}/accept",
                "timeout_seconds": 2,
            }
            self.store.put(message())
            result = work_once(self.store, self.config, execute=True)
            self.assertEqual(result["state"], "blocked")
            self.assertTrue(result["delivery_unknown"])
            self.restart()
            self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
            with self.assertRaises(StoreError):
                self.store.requeue(message()["message_id"])
            self.assertEqual(received, [(message()["message_id"], message()["message_id"])])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_valid_receipt_then_ack_interruption_requires_reconciliation(self):
        self.config["adapters"]["codex"] = self.command()
        self.store.put(message())
        with patch.object(self.store, "ack", side_effect=RuntimeError("interrupted before SQLite ack")) as ack:
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                work_once(self.store, self.config, execute=True)
        recovered = dict(ack.call_args.args[2])
        recovered.pop("lease_token")
        dispatch = self.row()["dispatch_id"]
        self.restart()
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
        self.assertEqual(self.row()["state"], "blocked")
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        result = self.store.reconcile(message()["message_id"], dispatch,
                                      evidence="test://receiver/original-receipt", receipt=recovered)
        self.assertEqual(result["state"], "delivered")
        self.assertFalse(result["task_completed"])
        self.assertEqual(self.row()["receipt"]["external_id"], "synthetic-task:1")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_crash_before_dispatch_marker_can_recover(self):
        self.config["adapters"]["codex"] = self.command()
        self.store.put(message())
        self.store.claim("crashed-before-dispatch", 1)
        self.restart(advance=2)
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "delivered")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_crash_after_dispatch_marker_expires_to_blocked(self):
        self.config["adapters"]["codex"] = self.command()
        self.store.put(message())
        claimed = self.store.claim("crashed-after-marker", 1)
        dispatch = self.store.begin_dispatch(message()["message_id"], "crashed-after-marker",
                                             lease_token=claimed["lease_token"])
        self.restart(advance=2)
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
        self.assertEqual(self.row()["state"], "blocked")
        self.assertEqual(self.row()["dispatch_id"], dispatch)
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        self.assertEqual(self.effects(), [])

    def test_failed_begin_dispatch_never_calls_bridge(self):
        self.config["adapters"]["codex"] = self.command()
        self.store.put(message())
        with patch.object(self.store, "begin_dispatch", side_effect=sqlite3.OperationalError("disk full")):
            with patch("agent_company.worker.deliver") as deliver:
                with self.assertRaises(sqlite3.OperationalError):
                    work_once(self.store, self.config, execute=True)
                deliver.assert_not_called()
        self.assertEqual(self.effects(), [])

    def test_missing_executable_can_be_fixed_and_explicitly_retried(self):
        self.config["adapters"]["codex"] = {"kind": "command", "argv": [str(self.directory / "missing")]}
        self.store.put(message())
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "blocked")
        self.assertIsNone(self.row()["dispatch_id"])
        self.assertEqual(self.effects(), [])
        self.restart()
        self.config["adapters"]["codex"] = self.command()
        self.store.requeue(message()["message_id"])
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "delivered")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_proven_preflight_failure_can_retry_automatically(self):
        self.config["adapters"]["codex"] = {
            **self.command(), "env_allowlist": ["AGENT_COMPANY_INGEST_TOKEN_ASTRA_REVIEW"],
        }
        self.store.put(message())
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "delivery_failed")
        self.assertEqual(self.row()["state"], "queued")
        self.assertIsNone(self.row()["dispatch_id"])
        self.assertEqual(self.effects(), [])
        self.config["adapters"]["codex"] = self.command()
        self.restart(advance=31)
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "delivered")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_reconciliation_checks_identity_evidence_and_ended_call(self):
        dispatch = self.unknown()
        invalid = [
            ("other-message", dispatch, {"evidence": "test://receiver/absent", "not_sent": True, "prior_call_ended": True}),
            (message()["message_id"], "stale-dispatch", {"evidence": "test://receiver/absent", "not_sent": True, "prior_call_ended": True}),
            (message()["message_id"], dispatch, {"evidence": "", "not_sent": True, "prior_call_ended": True}),
            (message()["message_id"], dispatch, {"evidence": "test://receiver/absent", "not_sent": True}),
            (message()["message_id"], dispatch, {"evidence": "test://receiver/absent", "receipt": acceptance(), "not_sent": True}),
        ]
        for mid, did, options in invalid:
            with self.subTest(mid=mid, dispatch=did, options=options), self.assertRaises(StoreError):
                self.store.reconcile(mid, did, **options)
            self.assertEqual(self.row()["dispatch_id"], dispatch)
        self.store.reconcile(message()["message_id"], dispatch, evidence="test://receiver/confirmed-absent",
                             not_sent=True, prior_call_ended=True)
        self.assertIsNone(self.row()["dispatch_id"])
        self.assertEqual(self.row()["state"], "blocked")
        self.assertEqual(self.row()["reconciliation"]["dispatch_id"], dispatch)
        self.restart()
        self.config["adapters"]["codex"] = self.command()
        self.store.requeue(message()["message_id"])
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "delivered")
        self.assertEqual(self.row()["reconciliation"]["outcome"], "not_sent")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_recovered_wrong_profile_preserves_first_acceptance(self):
        dispatch = self.unknown()
        receipt = {**acceptance(), "model": "wrong-model"}
        result = self.store.reconcile(message()["message_id"], dispatch,
                                      evidence="test://receiver/accepted-with-wrong-profile", receipt=receipt)
        self.assertEqual(result["state"], "blocked")
        self.restart()
        original = self.row()["receipt"]
        self.assertEqual(original["external_id"], receipt["external_id"])
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        with self.assertRaises(StoreError):
            self.store.reconcile(message()["message_id"], dispatch,
                                 evidence="test://receiver/changed-claim", not_sent=True, prior_call_ended=True)
        self.assertEqual(self.row()["receipt"], original)

    def test_old_reconciliation_cannot_unlock_a_new_unknown_attempt(self):
        previous = self.unknown()
        self.store.reconcile(message()["message_id"], previous,
                             evidence="test://receiver/previous-attempt-never-sent",
                             not_sent=True, prior_call_ended=True)
        self.store.requeue(message()["message_id"])
        self.config["adapters"]["codex"] = self.command("bad-json")
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "blocked")
        current = self.row()["dispatch_id"]
        self.assertNotEqual(previous, current)
        self.assertEqual(self.row()["reconciliation"]["dispatch_id"], previous)
        self.assertFalse(self.row()["reconciliation_current"])
        with self.assertRaises(StoreError):
            self.store.reconcile(message()["message_id"], previous,
                                 evidence="test://receiver/previous-attempt-never-sent",
                                 not_sent=True, prior_call_ended=True)
        self.restart()
        with self.assertRaises(StoreError):
            self.store.requeue(message()["message_id"])
        self.assertEqual(self.row()["dispatch_id"], current)
        self.assertFalse(self.row()["reconciliation_current"])
        self.assertEqual(work_once(self.store, self.config, execute=True)["state"], "idle")
        self.assertEqual(self.effects(), [message()["message_id"]])

    def test_cli_retry_unknown_and_incomplete_reconciliation_fail(self):
        dispatch = self.unknown()

        def cli(*args):
            return subprocess.run([sys.executable, "-m", "agent_company", *args,
                                   "--config", str(ROOT / "company.json"), "--db", str(self.path)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=5)

        denied = cli("retry", "--message-id", message()["message_id"])
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("unknown", denied.stdout)
        flags = ["reconcile", "--message-id", message()["message_id"], "--dispatch-id", dispatch,
                 "--not-sent", "--evidence", "test://receiver/confirmed-absent"]
        self.assertNotEqual(cli(*flags).returncode, 0)
        self.assertEqual(self.row()["dispatch_id"], dispatch)
        recovered = cli(*flags, "--prior-call-ended")
        self.assertEqual(recovered.returncode, 0, recovered.stdout + recovered.stderr)
        self.assertEqual(cli("retry", "--message-id", message()["message_id"]).returncode, 0)
        self.assertEqual(self.effects(), [])

    def test_schema2_attempts_are_quarantined_without_rewriting_evidence(self):
        legacy = self.directory / "legacy.sqlite3"
        connection = sqlite3.connect(legacy)
        connection.execute("""CREATE TABLE messages (
            message_id TEXT PRIMARY KEY, body TEXT NOT NULL, digest TEXT NOT NULL,
            state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            total_attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 3,
            available_at REAL NOT NULL, worker_id TEXT, lease_token TEXT, lease_until REAL,
            last_error TEXT, receipt TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
        old = {}
        for number, state, attempts, accepted in [
            (1, "queued", 1, False), (2, "leased", 1, False), (3, "dead", 3, False),
            (4, "blocked", 1, True), (5, "delivered", 1, True), (6, "queued", 0, False),
        ]:
            body = canonical_json(message(number))
            digest = hashlib.sha256(body.encode()).hexdigest()
            receipt = canonical_json(acceptance(number)) if accepted else None
            old[message(number)["message_id"]] = (body, digest, receipt)
            connection.execute("""INSERT INTO messages
                (message_id,body,digest,state,attempts,total_attempts,available_at,receipt,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                               (message(number)["message_id"], body, digest, state, attempts, attempts,
                                self.clock.value, receipt, self.clock.value, self.clock.value))
        connection.execute("PRAGMA user_version = 2")
        connection.commit()
        connection.close()
        with SQLiteStore(legacy, repository=REPO, clock=self.clock) as upgraded:
            self.assertEqual(upgraded.conn.execute("PRAGMA user_version").fetchone()[0], 3)
            for row in upgraded.conn.execute("SELECT * FROM messages"):
                self.assertEqual((row["body"], row["digest"], row["receipt"]), old[row["message_id"]])
                if row["message_id"] in {"accident:1", "accident:2", "accident:3"}:
                    self.assertEqual(row["state"], "blocked")
                    self.assertTrue(row["dispatch_id"])
                    with self.assertRaises(StoreError):
                        upgraded.requeue(row["message_id"])
            self.config["adapters"]["codex"] = self.command()
            result = work_once(upgraded, self.config, execute=True)
            self.assertEqual(result["message_id"], "accident:6")
            self.assertEqual(result["state"], "delivered")
            self.assertEqual(self.effects(), ["accident:6"])


if __name__ == "__main__":
    unittest.main()
