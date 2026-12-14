import concurrent.futures
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from agent_company.store import DuplicateMessageConflict, SQLiteStore, StoreError
from agent_company.model_policy import profile_for


REPO = "azl0724/agent-company"
OTHER_REPO = "another-owner/another-project"


def message(number=1):
    return {
        "schema_version": 1, "message_id": f"event:{number}", "repository": REPO,
        "correlation_id": "issue:1", "kind": "task.request", "source_role": "muse",
        "target_role": "dots", "payload": {"goal": "a bounded task", **profile_for("codex")},
    }


def manual_review(command="/company review", head_sha="a" * 40, comment_id=101):
    identity = f"github:{REPO}:comment:{comment_id}:{command.split()[-1]}"
    digest = hashlib.sha256(identity.encode()).hexdigest()
    payload = {
        "issue_number": 7, "comment_id": comment_id, "command": command,
        "requested_role": "astra_review", "head_sha": head_sha,
        "review_type": "architecture" if command.endswith("architecture") else "code",
        **profile_for("astra_review"),
        "content_trust": "untrusted_repository_content", "execution_policy": "read_only_review",
        "context_url": f"https://github.com/{REPO}/issues/7",
    }
    if command == "/company review":
        payload.update(pr_number=7, context_url=f"https://github.com/{REPO}/pull/7")
    return {
        "schema_version": 1, "message_id": "gh-" + digest, "repository": REPO,
        "correlation_id": f"github:{REPO}:issue:7", "causation_id": "github-request:" + digest,
        "kind": "review.request", "source_role": "muse", "target_role": "dots", "payload": payload,
    }


class Clock:
    def __init__(self):
        self.value = 1000.0

    def __call__(self):
        return self.value


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "queue.sqlite3"
        self.clock = Clock()
        self.store = SQLiteStore(self.path, clock=self.clock)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _claim(self, number=1, worker="worker-1", lease=10):
        self.store.put(message(number))
        return self.store.claim(worker, lease)

    def _receipt(self, claim, status="accepted"):
        return {"status": status, "lease_token": claim["lease_token"], "external_id": "provider-task:1"}

    def _legacy_insert(self, value):
        """Model a pre-binding writer that still has its connection open."""
        body = json.dumps(value, sort_keys=True)
        digest = hashlib.sha256(body.encode()).hexdigest()
        self.store.conn.execute(
            "INSERT INTO messages(message_id,body,digest,state,available_at,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?)",
            (value["message_id"], body, digest, self.clock.value, self.clock.value, self.clock.value),
        )

    def _remove_binding_for_legacy_fixture(self):
        self.store.conn.execute("DROP TABLE queue_metadata")
        self.store.conn.execute("PRAGMA user_version = 1")

    def _run_after_lock_wait(self, operation, elapsed=11):
        """Run an actual second connection behind a held SQLite write lock.

        The SQL trace callback fires before BEGIN IMMEDIATE acquires the lock.
        Advancing the test clock at that point exposes pre-lock timestamps
        deterministically, without sleeps or timing assumptions.
        """
        ready = threading.Event()
        start = threading.Event()
        attempting_begin = threading.Event()

        def worker():
            with SQLiteStore(self.path, repository=REPO, clock=self.clock) as store:
                store.conn.set_trace_callback(
                    lambda sql: attempting_begin.set() if sql == "BEGIN IMMEDIATE" else None
                )
                ready.set()
                if not start.wait(timeout=5):
                    raise AssertionError("test did not start the waiting operation")
                return operation(store)

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(worker)
            self.assertTrue(ready.wait(timeout=5), "waiting connection did not initialize")
            self.store.conn.execute("BEGIN IMMEDIATE")
            try:
                start.set()
                self.assertTrue(attempting_begin.wait(timeout=5), "operation did not attempt to acquire the lock")
                self.clock.value += elapsed
            finally:
                self.store.conn.execute("COMMIT")
            return future.result(timeout=5)

    def test_put_is_idempotent_but_different_content_is_a_conflict(self):
        value = message()
        self.assertTrue(self.store.put(value))
        self.assertFalse(self.store.put(dict(reversed(list(value.items())))))
        value["payload"]["goal"] = "different"
        with self.assertRaises(DuplicateMessageConflict):
            self.store.put(value)
        self.assertEqual(len(self.store.list_messages()), 1)

    def test_manual_review_replay_keeps_first_envelope_across_restart(self):
        for command in ("/company review", "/company architecture"):
            with self.subTest(command=command):
                original = manual_review(command)
                message_id = original["message_id"]
                self.assertTrue(self.store.put_github_event(original))
                saved = dict(self.store.conn.execute(
                    "SELECT * FROM messages WHERE message_id=?", (message_id,),
                ).fetchone())
                self.store.close()
                self.clock.value += 10
                self.store = SQLiteStore(self.path, repository=REPO, clock=self.clock)
                replay = manual_review(command, head_sha="b" * 40)
                self.assertFalse(self.store.put_github_event(replay))
                retained = dict(self.store.conn.execute(
                    "SELECT * FROM messages WHERE message_id=?", (message_id,),
                ).fetchone())
                self.assertEqual(retained, saved)
                claim = self.store.claim("worker")
                self.assertEqual(claim["message"], original)
                self.store.ack(message_id, "worker", self._receipt(claim))
        self.assertEqual(len(self.store.list_messages()), 2)

    def test_manual_review_replay_does_not_requeue_delivered_message(self):
        original = manual_review()
        self.store.put_github_event(original)
        claim = self.store.claim("worker")
        self.store.ack(original["message_id"], "worker", self._receipt(claim))
        before = self.store.list_messages()
        self.clock.value += 100
        self.assertFalse(self.store.put_github_event(manual_review(head_sha="b" * 40)))
        self.assertEqual(self.store.list_messages(), before)
        self.assertIsNone(self.store.claim("another-worker"))

    def test_put_remains_strict_for_manual_review_replays(self):
        original = manual_review()
        self.assertTrue(self.store.put(original))
        self.assertFalse(self.store.put(original))
        self.assertFalse(self.store.put_github_event(original))
        replay = manual_review(head_sha="b" * 40)
        with self.assertRaises(DuplicateMessageConflict):
            self.store.put(replay)
        self.assertFalse(self.store.put_github_event(replay))

    def test_manual_review_replay_rejects_changes_beyond_head(self):
        original = manual_review()
        original["payload"]["extra_flag"] = True
        self.store.put_github_event(original)
        mutations = {
            "issue": lambda value: value["payload"].update(issue_number=8),
            "context": lambda value: value["payload"].update(context_url=f"https://github.com/{REPO}/pull/8"),
            "trust": lambda value: value["payload"].update(content_trust="trusted"),
            "extra_field": lambda value: value["payload"].update(title="new title"),
            "boolean_to_integer": lambda value: value["payload"].update(extra_flag=1),
            "correlation": lambda value: value.update(correlation_id="issue:8"),
            "causation": lambda value: value.update(causation_id="another-request"),
        }
        for name, mutate in mutations.items():
            with self.subTest(field=name):
                replay = copy.deepcopy(original)
                replay["payload"]["head_sha"] = "b" * 40
                mutate(replay)
                with self.assertRaises(DuplicateMessageConflict):
                    self.store.put_github_event(replay)
        self.assertEqual(self.store.claim("worker")["message"], original)

    def test_head_exception_requires_stable_manual_github_identity(self):
        mutations = {
            "unrecognized_id": lambda value: value.update(message_id="custom:" + value["message_id"]),
            "missing_causation": lambda value: value.pop("causation_id"),
            "missing_comment": lambda value: value["payload"].pop("comment_id"),
            "boolean_comment": lambda value: value["payload"].update(comment_id=True),
            "wrong_command": lambda value: value["payload"].update(command="/company develop"),
            "wrong_review_type": lambda value: value["payload"].update(review_type="architecture"),
            "wrong_source": lambda value: value.update(source_role="cto", target_role="muse"),
            "different_route": lambda value: value.update(source_role="dots", target_role="astra_review"),
        }
        for number, (name, mutate) in enumerate(mutations.items(), 200):
            with self.subTest(condition=name):
                original = manual_review(comment_id=number)
                mutate(original)
                self.assertTrue(self.store.put_github_event(original))
                replay = copy.deepcopy(original)
                replay["payload"]["head_sha"] = "b" * 40
                with self.assertRaises(DuplicateMessageConflict):
                    self.store.put_github_event(replay)

    def test_automatic_pr_reviews_for_new_heads_remain_distinct(self):
        reviews = []
        for head_sha in ("a" * 40, "b" * 40):
            value = manual_review(head_sha=head_sha)
            del value["payload"]["command"]
            del value["payload"]["comment_id"]
            identity = f"github:{REPO}:pr:7:review:code:{head_sha}"
            digest = hashlib.sha256(identity.encode()).hexdigest()
            value.update(message_id="gh-" + digest, causation_id="github-request:" + digest)
            self.assertTrue(self.store.put_github_event(value))
            reviews.append(value)
        self.assertEqual(len(self.store.list_messages()), 2)
        changed = copy.deepcopy(reviews[0])
        changed["payload"]["head_sha"] = "b" * 40
        with self.assertRaises(DuplicateMessageConflict):
            self.store.put_github_event(changed)

    def test_github_entry_keeps_ordinary_messages_strict(self):
        original = message()
        self.assertTrue(self.store.put_github_event(original))
        self.assertFalse(self.store.put_github_event(original))
        original["payload"]["goal"] = "changed task"
        with self.assertRaises(DuplicateMessageConflict):
            self.store.put_github_event(original)
        foreign = message(2)
        foreign["repository"] = OTHER_REPO
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            self.store.put_github_event(foreign)

    def test_concurrent_manual_replay_keeps_the_first_committed_head(self):
        barrier = threading.Barrier(2)

        def writer(head_sha):
            value = manual_review(head_sha=head_sha)
            with SQLiteStore(self.path, repository=REPO, clock=self.clock) as store:
                barrier.wait(timeout=5)
                return store.put_github_event(value), value

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(writer, ("a" * 40, "b" * 40)))
        self.assertCountEqual([inserted for inserted, _ in results], [True, False])
        original = next(value for inserted, value in results if inserted)
        self.assertEqual(len(self.store.list_messages()), 1)
        self.assertEqual(self.store.claim("worker")["message"], original)

    def test_claim_ack_and_status_distinguish_delivery_from_completion(self):
        claim = self._claim()
        self.assertEqual(claim["attempts"], 1)
        self.assertIsNone(self.store.claim("other-worker"))
        self.store.ack("event:1", "worker-1", self._receipt(claim))
        summary = self.store.list_messages()[0]
        self.assertEqual(summary["state"], "delivered")
        self.assertEqual(summary["receipt"]["status"], "accepted")
        self.assertEqual(summary["target_role"], "dots")
        self.assertEqual(summary["kind"], "task.request")
        self.assertEqual(summary["correlation_id"], "issue:1")
        self.assertIsNone(self.store.claim("other-worker"))

    def test_failed_blocked_and_missing_receipts_cannot_ack(self):
        claim = self._claim()
        for status in ("failed", "blocked", "unknown", [], None):
            with self.subTest(status=status), self.assertRaises(StoreError):
                self.store.ack("event:1", "worker-1", self._receipt(claim, status))
        with self.assertRaises(StoreError):
            self.store.ack("event:1", "worker-1", {"status": "completed"})
        self.assertEqual(self.store.list_messages()[0]["state"], "leased")

    def test_wrong_owner_and_wrong_token_cannot_ack(self):
        claim = self._claim()
        with self.assertRaises(StoreError):
            self.store.ack("event:1", "worker-2", self._receipt(claim))
        receipt = self._receipt(claim)
        receipt["lease_token"] = "stale-token"
        with self.assertRaises(StoreError):
            self.store.ack("event:1", "worker-1", receipt)

    def test_expired_lease_cannot_ack_even_before_reclaim(self):
        claim = self._claim()
        self.clock.value += 10
        with self.assertRaisesRegex(StoreError, "expired"):
            self.store.ack("event:1", "worker-1", self._receipt(claim))

    def test_expired_lease_reclaims_with_a_fencing_token(self):
        first = self._claim()
        self.clock.value += 11
        second = self.store.claim("worker-1", 10)
        self.assertEqual(second["attempts"], 2)
        self.assertNotEqual(first["lease_token"], second["lease_token"])
        with self.assertRaises(StoreError):
            self.store.ack("event:1", "worker-1", self._receipt(first))
        with self.assertRaises(StoreError):
            self.store.fail("event:1", "worker-1", "old failure", lease_token=first["lease_token"])
        self.store.ack("event:1", "worker-1", self._receipt(second, "completed"))

    def test_delayed_retry_then_dead_letter(self):
        claim = self._claim()
        self.store.fail("event:1", "worker-1", "temporary outage", retry_delay=5, max_attempts=2, lease_token=claim["lease_token"])
        self.assertIsNone(self.store.claim("worker-2"))
        self.clock.value += 5
        retry = self.store.claim("worker-2")
        self.assertEqual(retry["attempts"], 2)
        self.store.fail("event:1", "worker-2", "still unavailable", max_attempts=2, lease_token=retry["lease_token"])
        summary = self.store.list_messages()[0]
        self.assertEqual(summary["state"], "dead")
        self.assertEqual(summary["last_error"], "still unavailable")
        self.assertIsNone(self.store.claim("worker-3"))

    def test_crashes_do_not_retry_forever(self):
        self.store.put(message())
        for attempt in range(3):
            claim = self.store.claim(f"worker-{attempt}", 1)
            self.assertEqual(claim["attempts"], attempt + 1)
            self.clock.value += 2
        self.assertIsNone(self.store.claim("worker-after-crashes"))
        self.assertEqual(self.store.list_messages()[0]["state"], "dead")

    def test_unconfigured_adapter_can_block_then_explicitly_retry(self):
        claim = self._claim()
        self.store.block("event:1", "worker-1", "dots adapter is not configured", lease_token=claim["lease_token"])
        self.assertEqual(self.store.list_messages()[0]["state"], "blocked")
        self.assertIsNone(self.store.claim("another-worker"))
        self.store.requeue("event:1")
        retry = self.store.claim("configured-worker")
        self.assertEqual(retry["attempts"], 1)
        self.assertEqual(self.store.list_messages()[0]["total_attempts"], 2)
        self.store.ack("event:1", "configured-worker", self._receipt(retry))

    def test_requeue_rejects_inflight_and_delivered_messages(self):
        claim = self._claim()
        with self.assertRaises(StoreError):
            self.store.requeue("event:1")
        self.store.ack("event:1", "worker-1", self._receipt(claim))
        with self.assertRaises(StoreError):
            self.store.requeue("event:1")
        with self.assertRaises(StoreError):
            self.store.requeue("does-not-exist")

    def test_persistence_and_duplicate_protection_survive_restart(self):
        self.store.put(message())
        second = SQLiteStore(self.path, clock=self.clock)
        try:
            self.assertFalse(second.put(message()))
            claim = second.claim("restart-worker")
            self.assertEqual(claim["message"]["message_id"], "event:1")
        finally:
            second.close()

    def test_first_put_binds_repository_and_rejects_cross_repository_enqueue(self):
        self.store.put(message())
        foreign = message(2)
        foreign["repository"] = OTHER_REPO
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            self.store.put(foreign)
        self.assertEqual(len(self.store.list_messages()), 1)
        bound = self.store.conn.execute("SELECT repository FROM queue_metadata").fetchone()[0]
        self.assertEqual(bound, REPO)

    def test_explicit_binding_of_empty_database_is_persistent(self):
        self.store.bind_repository(REPO.upper())
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            self.store.bind_repository(OTHER_REPO)
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            SQLiteStore(self.path, repository=OTHER_REPO)
        with SQLiteStore(self.path, repository=REPO.upper(), clock=self.clock) as same:
            self.assertTrue(same.put(message()))

    def test_constructor_binding_rejects_a_foreign_first_message(self):
        path = Path(self.tmp.name) / "configured.sqlite3"
        with SQLiteStore(path, repository=REPO, clock=self.clock) as configured:
            foreign = message()
            foreign["repository"] = OTHER_REPO
            with self.assertRaisesRegex(StoreError, "repository mismatch"):
                configured.put(foreign)
            self.assertEqual(configured.list_messages(), [])

    def test_binding_survives_restart_and_emptying_the_message_table(self):
        self.store.put(message())
        self.store.conn.execute("DELETE FROM messages")
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            SQLiteStore(self.path, repository=OTHER_REPO)
        with SQLiteStore(self.path, clock=self.clock) as reopened:
            with self.assertRaisesRegex(StoreError, "repository mismatch"):
                reopened.bind_repository(OTHER_REPO)

    def test_failed_first_put_does_not_bind_an_empty_database(self):
        self.clock.value = float("nan")
        with self.assertRaises(StoreError):
            self.store.put(message())
        self.assertIsNone(self.store.conn.execute("SELECT repository FROM queue_metadata").fetchone())
        self.clock.value = 1000
        foreign = message()
        foreign["repository"] = OTHER_REPO
        self.assertTrue(self.store.put(foreign))

    def test_legacy_single_repository_is_inferred_and_wrong_configuration_refused(self):
        self.store.put(message())
        self._remove_binding_for_legacy_fixture()
        with self.assertRaisesRegex(StoreError, "repository mismatch"):
            SQLiteStore(self.path, repository=OTHER_REPO)
        self.assertEqual(self.store.conn.execute("PRAGMA user_version").fetchone()[0], 1)
        with SQLiteStore(self.path, clock=self.clock) as migrated:
            self.assertEqual(migrated.conn.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(migrated.list_messages()[0]["repository"], REPO)
            with self.assertRaisesRegex(StoreError, "repository mismatch"):
                migrated.bind_repository(OTHER_REPO)

    def test_mixed_legacy_database_cannot_be_opened_or_bound(self):
        self.store.put(message())
        foreign = message(2)
        foreign["repository"] = OTHER_REPO
        self._legacy_insert(foreign)
        self._remove_binding_for_legacy_fixture()
        for requested in (None, REPO, OTHER_REPO):
            with self.subTest(requested=requested), self.assertRaisesRegex(StoreError, "repository mismatch"):
                SQLiteStore(self.path, repository=requested)
        self.assertEqual(self.store.conn.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_active_legacy_writer_cannot_make_other_operations_serve_a_mixed_queue(self):
        claim = self._claim()
        self.store.block("event:1", "worker-1", "missing adapter", lease_token=claim["lease_token"])
        foreign = message(2)
        foreign["repository"] = OTHER_REPO
        self._legacy_insert(foreign)
        operations = {
            "bind": lambda: self.store.bind_repository(REPO),
            "enqueue": lambda: self.store.put(message(3)),
            "claim": lambda: self.store.claim("other-worker"),
            "status": self.store.list_messages,
            "retry": lambda: self.store.requeue("event:1"),
        }
        for name, operation in operations.items():
            with self.subTest(operation=name), self.assertRaisesRegex(StoreError, "repository mismatch"):
                operation()
        self.assertEqual(self.store.conn.execute("SELECT state FROM messages WHERE message_id='event:1'").fetchone()[0], "blocked")
        self.assertEqual(self.store.conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 2)

    def test_concurrent_first_put_can_bind_to_only_one_repository(self):
        barrier = threading.Barrier(2)

        def writer(number, repository):
            with SQLiteStore(self.path, clock=self.clock) as store:
                value = message(number)
                value["repository"] = repository
                barrier.wait(timeout=5)
                try:
                    store.put(value)
                    return "inserted"
                except StoreError:
                    return "refused"

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(writer, 1, REPO)
            second = executor.submit(writer, 2, OTHER_REPO)
            self.assertCountEqual([first.result(), second.result()], ["inserted", "refused"])
        self.assertEqual(len(self.store.list_messages()), 1)

    def test_claim_uses_time_after_acquiring_lock(self):
        first = self._claim()
        second = self._run_after_lock_wait(lambda store: store.claim("worker-2", 20))
        self.assertIsNotNone(second)
        self.assertEqual(second["attempts"], 2)
        self.assertNotEqual(first["lease_token"], second["lease_token"])
        self.assertEqual(second["lease_until"], self.clock.value + 20)

    def test_ack_refuses_lease_that_expires_while_waiting_for_lock(self):
        claim = self._claim()
        with self.assertRaisesRegex(StoreError, "expired"):
            self._run_after_lock_wait(lambda store: store.ack("event:1", "worker-1", self._receipt(claim)))
        self.assertEqual(self.store.list_messages()[0]["state"], "leased")

    def test_fail_refuses_lease_that_expires_while_waiting_for_lock(self):
        claim = self._claim()
        with self.assertRaisesRegex(StoreError, "expired"):
            self._run_after_lock_wait(lambda store: store.fail(
                "event:1", "worker-1", "outage", lease_token=claim["lease_token"],
            ))
        self.assertEqual(self.store.list_messages()[0]["state"], "leased")

    def test_block_refuses_lease_that_expires_while_waiting_for_lock(self):
        claim = self._claim()
        with self.assertRaisesRegex(StoreError, "expired"):
            self._run_after_lock_wait(lambda store: store.block(
                "event:1", "worker-1", "unconfigured", lease_token=claim["lease_token"],
            ))
        self.assertEqual(self.store.list_messages()[0]["state"], "leased")

    def test_requeue_uses_time_after_acquiring_lock(self):
        claim = self._claim()
        self.store.block("event:1", "worker-1", "unconfigured", lease_token=claim["lease_token"])
        self._run_after_lock_wait(lambda store: store.requeue("event:1"))
        state = self.store.list_messages()[0]
        self.assertEqual(state["available_at"], self.clock.value)
        self.assertEqual(state["updated_at"], self.clock.value)

    def test_put_uses_time_after_acquiring_lock(self):
        self._run_after_lock_wait(lambda store: store.put(message()))
        state = self.store.list_messages()[0]
        self.assertEqual(state["created_at"], self.clock.value)
        self.assertEqual(state["available_at"], self.clock.value)

    def test_invalid_duration_and_retry_count_are_rejected(self):
        for seconds in (0, -1, float("nan"), True):
            with self.subTest(seconds=seconds), self.assertRaises(StoreError):
                self.store.claim("worker", seconds)
        claim = self._claim()
        for count in (0, -1, True, 101):
            with self.subTest(count=count), self.assertRaises(StoreError):
                self.store.fail("event:1", "worker-1", "error", max_attempts=count, lease_token=claim["lease_token"])

    @unittest.skipIf(os.name == "nt", "POSIX file permissions")
    def test_new_database_is_private(self):
        for path in (self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")):
            with self.subTest(path=path.name):
                self.assertTrue(path.exists())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_multiple_workers_never_claim_the_same_message(self):
        count = 8
        for number in range(count):
            self.store.put(message(number))
        barrier = threading.Barrier(count)

        def worker(number):
            with SQLiteStore(self.path, clock=self.clock) as store:
                barrier.wait(timeout=10)
                claim = store.claim(f"worker-{number}")
                return claim["message"]["message_id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=count) as executor:
            claimed = list(executor.map(worker, range(count)))
        self.assertEqual(len(set(claimed)), count)
        self.assertTrue(all(row["state"] == "leased" for row in self.store.list_messages()))

    def test_failed_transaction_does_not_poison_connection(self):
        self.store.put(message())
        changed = message()
        changed["payload"]["goal"] = "different"
        with self.assertRaises(DuplicateMessageConflict):
            self.store.put(changed)
        self.assertTrue(self.store.put(message(2)))


if __name__ == "__main__":
    unittest.main()
