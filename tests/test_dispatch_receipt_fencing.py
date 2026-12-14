"""A receiver's first acceptance survives loss of the local delivery lease."""

from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_company.adapters import deliver as real_deliver
from agent_company.config import load_config
from agent_company.model_policy import profile_for
from agent_company.store import SQLiteStore, StoreError
from agent_company.worker import work_once


ROOT = Path(__file__).resolve().parents[1]
REPO = "azl0724/agent-company"


def message():
    return {"schema_version": 1, "message_id": "lease:acceptance", "repository": REPO,
            "correlation_id": "lease:incident", "kind": "task.request",
            "source_role": "dots", "target_role": "codex",
            "payload": {"objective": "synthetic lease incident", **profile_for("codex")}}


def receipt(external_id="external:first"):
    return {"message_id": message()["message_id"], "status": "accepted",
            "external_id": external_id, **profile_for("codex")}


class Clock:
    value = 1000.0

    def __call__(self):
        return self.value


class DispatchReceiptFencingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.clock = Clock()

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, counter, mode="accepted"):
        config = load_config(ROOT / "company.json")
        code = """import json, os, sys
m = json.load(sys.stdin)
with open(sys.argv[1], 'a') as f:
    f.write('accepted\\n')
    f.flush()
    os.fsync(f.fileno())
receipt = {'message_id': m['message_id'], 'status': 'accepted',
           'external_id': 'external:first', **m['payload']}
if sys.argv[2] == 'wrong-profile':
    receipt['model'] = 'wrong-model'
print(json.dumps(receipt), flush=True)
if sys.argv[2] == 'nonzero':
    sys.exit(7)
"""
        config["adapters"]["codex"] = {
            "kind": "command", "argv": [sys.executable, "-c", code, str(counter), mode],
            "timeout_seconds": 2,
        }
        return config

    def begin(self, store):
        store.put(message())
        claim = store.claim("original-worker", 1)
        dispatch = store.begin_dispatch(message()["message_id"], "original-worker",
                                        lease_token=claim["lease_token"])
        return claim, dispatch

    def test_three_receipt_paths_at_live_expired_and_reclaimed_boundaries(self):
        for mode in ("accepted", "nonzero", "wrong-profile"):
            for boundary, delay, reclaim in (("live", 329.9, False),
                                             ("expired", 330, False),
                                             ("reclaimed", 330, True)):
                with self.subTest(mode=mode, boundary=boundary):
                    self.clock.value = 1000.0
                    database = self.directory / f"{mode}-{boundary}.sqlite3"
                    counter = self.directory / f"{mode}-{boundary}.txt"
                    config = self.config(counter, mode)
                    with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
                        store.put(message())

                        def finish_delivery(*args, **kwargs):
                            try:
                                return real_deliver(*args, **kwargs)
                            finally:
                                self.clock.value += delay
                                if reclaim:
                                    with SQLiteStore(database, repository=REPO, clock=self.clock) as other:
                                        self.assertIsNone(other.claim("recovery-worker"))
                                        self.assertEqual(other.list_messages()[0]["state"], "blocked")

                        with patch("agent_company.worker.deliver", side_effect=finish_delivery):
                            result = work_once(store, config, execute=True, worker_id="original-worker")
                        expected = "delivered" if mode == "accepted" and boundary == "live" else "blocked"
                        self.assertEqual(result["state"], expected)
                        self.assertFalse(result["task_completed"])
                        saved = store.list_messages()[0]
                        self.assertEqual(saved["state"], expected)
                        self.assertEqual(saved["receipt"]["external_id"], "external:first")
                        self.assertEqual(saved["receipt"]["model"],
                                         "wrong-model" if mode == "wrong-profile" else profile_for("codex")["model"])
                        original_dispatch = saved["dispatch_id"]
                        self.assertTrue(original_dispatch)
                    with SQLiteStore(database, repository=REPO, clock=self.clock) as restarted:
                        self.assertEqual(restarted.list_messages()[0]["receipt"], saved["receipt"])
                        self.assertEqual(restarted.list_messages()[0]["dispatch_id"], original_dispatch)
                        self.assertEqual(work_once(restarted, config, execute=True)["state"], "idle")
                        with self.assertRaises(StoreError):
                            restarted.requeue(message()["message_id"])
                    self.assertEqual(counter.read_text().splitlines(), ["accepted"])

    def test_first_retained_receipt_cannot_be_replaced(self):
        database = self.directory / "first.sqlite3"
        with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
            _, dispatch = self.begin(store)
            self.clock.value += 1
            self.assertIsNone(store.claim("recovery-worker"))
            first = store.retain_dispatch_receipt(message()["message_id"], dispatch, receipt(), "first evidence")
            second = store.retain_dispatch_receipt(message()["message_id"], dispatch,
                                                   receipt("external:later"), "later evidence")
            self.assertEqual(second["receipt"], first["receipt"])
            self.assertEqual(second["reason"], "first evidence")
            self.assertEqual(store.list_messages()[0]["receipt"], receipt())
            self.assertEqual(store.list_messages()[0]["state"], "blocked")

    def test_old_dispatch_receipt_cannot_attach_to_new_attempt(self):
        database = self.directory / "new-attempt.sqlite3"
        with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
            _, old_dispatch = self.begin(store)
            self.clock.value += 1
            self.assertIsNone(store.claim("recovery-worker"))
            store.reconcile(message()["message_id"], old_dispatch,
                            evidence="test://operator/confirmed-ended-without-send",
                            not_sent=True, prior_call_ended=True)
            store.requeue(message()["message_id"])
            new_claim = store.claim("new-worker", 10)
            new_dispatch = store.begin_dispatch(message()["message_id"], "new-worker",
                                                lease_token=new_claim["lease_token"])
            with self.assertRaises(StoreError):
                store.retain_dispatch_receipt(message()["message_id"], old_dispatch, receipt(), "late old response")
            saved = store.list_messages()[0]
            self.assertEqual(saved["dispatch_id"], new_dispatch)
            self.assertEqual(saved["state"], "leased")
            self.assertIsNone(saved["receipt"])
            store.ack(message()["message_id"], "new-worker",
                      {**receipt("external:new"), "lease_token": new_claim["lease_token"]})
            with self.assertRaises(StoreError):
                store.retain_dispatch_receipt(message()["message_id"], old_dispatch, receipt(), "late old response")
            self.assertEqual(store.list_messages()[0]["receipt"]["external_id"], "external:new")

    def test_wrong_message_receipt_is_not_retained(self):
        database = self.directory / "wrong-message.sqlite3"
        with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
            _, dispatch = self.begin(store)
            with self.assertRaises(StoreError):
                store.retain_dispatch_receipt(message()["message_id"], dispatch,
                                              {**receipt(), "message_id": "another:message"}, "mismatched response")
            self.assertIsNone(store.list_messages()[0]["receipt"])

    def test_normal_ack_still_rejects_expired_lease(self):
        database = self.directory / "normal-fence.sqlite3"
        with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
            claim, dispatch = self.begin(store)
            self.clock.value += 1
            with self.assertRaises(StoreError):
                store.ack(message()["message_id"], "original-worker",
                          {**receipt(), "lease_token": claim["lease_token"]})
            saved = store.list_messages()[0]
            self.assertEqual(saved["state"], "leased")
            self.assertEqual(saved["dispatch_id"], dispatch)
            self.assertIsNone(saved["receipt"])

    def test_actual_sqlite_receipt_write_error_does_not_report_success(self):
        database = self.directory / "write-error.sqlite3"
        counter = self.directory / "write-error.txt"
        config = self.config(counter)
        with SQLiteStore(database, repository=REPO, clock=self.clock) as store:
            store.put(message())
            store.conn.execute("""CREATE TRIGGER fail_receipt_write
                BEFORE UPDATE OF receipt ON messages WHEN NEW.receipt IS NOT NULL
                BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END""")

            def finish_delivery(*args, **kwargs):
                result = real_deliver(*args, **kwargs)
                self.clock.value += 330
                return result

            with patch("agent_company.worker.deliver", side_effect=finish_delivery):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "synthetic write failure"):
                    work_once(store, config, execute=True)
            self.assertIsNone(store.list_messages()[0]["receipt"])
            self.assertTrue(store.list_messages()[0]["dispatch_id"])
            self.assertEqual(work_once(store, config, execute=True)["state"], "idle")
            self.assertEqual(store.list_messages()[0]["state"], "blocked")
        self.assertEqual(counter.read_text().splitlines(), ["accepted"])


if __name__ == "__main__":
    unittest.main()
