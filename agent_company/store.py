"""Durable, leased SQLite inbox/outbox. No network or command execution.

``delivered`` means the configured adapter acknowledged delivery. It never
means a development task, review, CI check, merge, or release is complete.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import time
from contextlib import contextmanager
from typing import Any, Callable, Iterator
from uuid import uuid4

from .model_policy import PROFILE_FIELDS, profile_for
from .protocol import ProtocolError, canonical_json, validate_message


class StoreError(ValueError):
    """Invalid queue operation or a lost/expired lease."""


class DuplicateMessageConflict(StoreError):
    """A message ID was reused for a different immutable envelope."""


def _text(value: Any, field: str, limit: int = 192) -> str:
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise StoreError(f"{field} must be a nonempty string of at most {limit} characters")
    return value


def _duration(value: Any, field: str, *, zero_allowed: bool = False) -> float:
    if type(value) not in {float, int} or not math.isfinite(value):
        raise StoreError(f"{field} must be a finite number")
    if value < 0 or (value == 0 and not zero_allowed) or value > 86_400:
        raise StoreError(f"{field} is outside the allowed duration range")
    return float(value)


def _repository(value: Any) -> str:
    """Reuse the protocol's repository validation, without another grammar."""
    try:
        validate_message({
            "schema_version": 1, "message_id": "queue:repository:validation",
            "repository": value, "correlation_id": "queue:repository",
            "kind": "task.request", "source_role": "muse", "target_role": "dots",
            "payload": profile_for("codex"),
        })
    except ProtocolError as exc:
        raise StoreError("queue repository must be a valid owner/name") from exc
    return value.casefold()


def _github_replay(stored_body: str, incoming: dict[str, Any]) -> bool:
    """Compare only normalized GitHub requests, never upgrade a stored envelope."""
    payload = incoming["payload"]
    repository = incoming["repository"]
    review = incoming["kind"] == "review.request"
    if (incoming["source_role"] != "muse" or incoming["target_role"] != "dots"
            or incoming["kind"] not in {"task.request", "review.request"}
            or payload.get("requested_role") != ("astra_review" if review else "codex")):
        return False
    manual = "command" in payload
    if manual:
        command = payload["command"]
        comment_id = payload.get("comment_id")
        expected = "/company develop"
        if review:
            expected = "/company architecture" if payload["review_type"] == "architecture" else "/company review"
        if command != expected or type(comment_id) is not int or comment_id <= 0:
            return False
        identity = f"github:{repository}:comment:{comment_id}:{command.split()[-1]}"
    else:
        number = payload.get("pr_number")
        if (not review or payload["review_type"] != "code" or "comment_id" in payload
                or number is None or number != payload.get("issue_number")):
            return False
        identity = f"github:{repository}:pr:{number}:review:code:{payload['head_sha']}"
    digest = hashlib.sha256(identity.encode()).hexdigest()
    if incoming["message_id"] != "gh-" + digest or incoming.get("causation_id") != "github-request:" + digest:
        return False

    try:
        original = json.loads(stored_body)
        if type(original) is not dict or type(original.get("payload")) is not dict:
            return False
        original_json = canonical_json(original)
        comparison = dict(incoming, payload=dict(payload))
        if manual and review:
            # The first authenticated delivery pinned the SHA, even across upgrades.
            comparison["payload"]["head_sha"] = original["payload"].get("head_sha")
            validate_message(comparison)
            if canonical_json(comparison) == original_json:
                return True
        # Only the exact previous GitHub format qualifies. All other fields,
        # including JSON types and the automatic PR head, must match verbatim.
        for key in PROFILE_FIELDS:
            comparison["payload"].pop(key, None)
        if review:
            comparison["payload"].update(model="gpt-6.2-astra", reasoning_effort="max")
        return canonical_json(comparison) == original_json
    except (ValueError, RecursionError):
        return False


class SQLiteStore:
    """Use one instance/connection per worker thread or process.

    Lease fencing requires the token returned by ``claim``. For ``ack``, copy
    the adapter receipt and add its ``lease_token``; for ``fail``/``block``,
    supply the keyword argument. Restarting with the same worker name cannot
    acknowledge an older lease.

    A database is permanently bound to one case-insensitive repository. Pass
    the configured repository on construction (or call bind_repository before
    use). An otherwise empty unconfigured database binds on its first put.
    """

    def __init__(self, dbpath: str | os.PathLike[str], *, repository: str | None = None,
                 clock: Callable[[], float] = time.time):
        self.clock = clock
        self._expected_repository = _repository(repository) if repository is not None else None
        path = os.fspath(dbpath)
        is_memory = path == ":memory:"
        if not is_memory:
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Create privately before SQLite creates WAL/SHM sidecars, which
            # inherit the database mode. A later chmod would leave sidecars
            # created under a permissive umask readable by other users.
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        self.conn = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout = 10000")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = FULL")
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in {0, 1, 2, 3}:
            self.conn.close()
            raise StoreError(f"unsupported queue schema version {version}")
        try:
            with self._transaction():
                # Another opener may have migrated while this one waited for
                # the write lock. Only the locked version can authorize migration.
                version = self.conn.execute("PRAGMA user_version").fetchone()[0]
                if version not in {0, 1, 2, 3}:
                    raise StoreError(f"unsupported queue schema version {version}")
                self.conn.execute("""
                    CREATE TABLE IF NOT EXISTS messages (
                        message_id TEXT PRIMARY KEY,
                        body TEXT NOT NULL,
                        digest TEXT NOT NULL,
                        state TEXT NOT NULL CHECK(state IN ('queued','leased','delivered','blocked','dead')),
                        attempts INTEGER NOT NULL DEFAULT 0,
                        total_attempts INTEGER NOT NULL DEFAULT 0,
                        max_attempts INTEGER NOT NULL DEFAULT 3,
                        available_at REAL NOT NULL,
                        worker_id TEXT,
                        lease_token TEXT,
                        lease_until REAL,
                        last_error TEXT,
                        receipt TEXT,
                        dispatch_id TEXT,
                        dispatch_started_at REAL,
                        reconciliation TEXT,
                        created_at REAL NOT NULL,
                        updated_at REAL NOT NULL
                    )
                """)
                self.conn.execute("CREATE INDEX IF NOT EXISTS queue_ready ON messages(state, available_at, created_at)")
                self.conn.execute("""
                    CREATE TABLE IF NOT EXISTS queue_metadata (
                        singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
                        repository TEXT NOT NULL
                    )
                """)
                # Legacy v1 queues had no repository boundary. Infer it only
                # when all existing messages agree, otherwise refuse migration.
                self._check_repository_locked()
                columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(messages)")}
                for name, sql_type in (("dispatch_id", "TEXT"), ("dispatch_started_at", "REAL"),
                                       ("reconciliation", "TEXT")):
                    if name not in columns:
                        self.conn.execute(f"ALTER TABLE messages ADD COLUMN {name} {sql_type}")
                if version < 3:
                    # Old attempts have no durable pre-send marker. A missing
                    # receipt cannot prove they had no external side effect.
                    self.conn.execute("""
                        UPDATE messages SET state='blocked',
                            dispatch_id='legacy-' || lower(hex(randomblob(16))),
                            dispatch_started_at=?, worker_id=NULL, lease_token=NULL, lease_until=NULL,
                            last_error=substr(COALESCE(last_error || '; ', ''),1,3800) ||
                                'Legacy delivery outcome unknown; reconcile before retrying'
                        WHERE state != 'delivered' AND receipt IS NULL AND dispatch_id IS NULL
                            AND (total_attempts > 0 OR attempts > 0 OR state='leased')
                    """, (self._now(),))
                self.conn.execute("PRAGMA user_version = 3")
        except BaseException:
            self.conn.close()
            raise

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise

    def _now(self) -> float:
        now = self.clock()
        if type(now) not in {float, int} or not math.isfinite(now):
            raise StoreError("clock must return a finite Unix timestamp")
        return float(now)

    def _check_repository_locked(self, requested: str | None = None) -> str | None:
        """Check the whole persisted invariant while holding the write lock.

        Reading message repository values also catches a legacy writer that
        had its connection open before the metadata migration. Invalid/mixed
        queues require deliberate operator repair; they cannot be rebound.
        """
        row = self.conn.execute("SELECT repository FROM queue_metadata WHERE singleton=1").fetchone()
        bound = _repository(row["repository"]) if row is not None else None
        repositories = {value for value in (bound, self._expected_repository, requested) if value is not None}
        for existing in self.conn.execute("SELECT body FROM messages"):
            try:
                body = json.loads(existing["body"])
                stored_repository = _repository(body["repository"])
            except (TypeError, KeyError, ValueError) as exc:
                raise StoreError("existing queue contains an invalid message repository") from exc
            repositories.add(stored_repository)
        if len(repositories) > 1:
            raise StoreError("queue repository mismatch: a database cannot contain or serve multiple repositories")
        if not repositories:
            return None
        selected = repositories.pop()
        if bound is None:
            self.conn.execute("INSERT INTO queue_metadata(singleton,repository) VALUES(1,?)", (selected,))
        return selected

    def bind_repository(self, repository: str) -> None:
        """Bind to the configured repository, refusing a different old queue."""
        normalized = _repository(repository)
        with self._transaction():
            self._check_repository_locked(normalized)
        self._expected_repository = normalized

    def put(self, message: dict[str, Any]) -> bool:
        """Enqueue an immutable message; any changed body under its ID conflicts."""
        return self._put(message, allow_github_replay=False)

    def put_github_event(self, message: dict[str, Any]) -> bool:
        """Enqueue an authenticated, normalized GitHub event.

        The caller must verify the transport and use the GitHub normalizer.
        Keep the first manual review SHA and recognize the preceding GitHub
        profile format on replay. Neither exception changes the stored row.
        """
        return self._put(message, allow_github_replay=True)

    def put_github_batch(self, messages: list[dict[str, Any]]) -> tuple[int, list[str]]:
        """Process a prevalidated GitHub batch, reporting each immutable-ID conflict."""
        added = 0
        conflicts = []
        for message in messages:
            try:
                added += self.put_github_event(message)
            except DuplicateMessageConflict:
                conflicts.append(message["message_id"])
        return added, conflicts

    def _put(self, message: dict[str, Any], *, allow_github_replay: bool) -> bool:
        value = validate_message(message)
        body = canonical_json(value)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        with self._transaction():
            self._check_repository_locked(_repository(value["repository"]))
            now = self._now()
            existing = self.conn.execute("SELECT body FROM messages WHERE message_id = ?", (value["message_id"],)).fetchone()
            if existing is not None:
                if existing["body"] != body:
                    if not allow_github_replay or not _github_replay(existing["body"], value):
                        raise DuplicateMessageConflict("message_id already exists with different content")
                return False
            self.conn.execute(
                "INSERT INTO messages(message_id,body,digest,state,available_at,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?)",
                (value["message_id"], body, digest, now, now, now),
            )
        return True

    def claim(self, worker_id: str, lease_seconds: float = 60) -> dict[str, Any] | None:
        worker_id = _text(worker_id, "worker_id")
        duration = _duration(lease_seconds, "lease_seconds")
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            # Crash recovery is also bounded. A process killed before fail()
            # cannot make the same poison message retry forever.
            self.conn.execute("""
                UPDATE messages SET
                    state = CASE WHEN dispatch_id IS NOT NULL THEN 'blocked'
                        WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END,
                    available_at = ?, worker_id = NULL, lease_token = NULL, lease_until = NULL,
                    last_error = CASE WHEN dispatch_id IS NOT NULL
                        THEN 'Delivery outcome unknown after lease expiry; reconcile before retrying'
                        ELSE 'lease expired before acknowledgement' END, updated_at = ?
                WHERE state = 'leased' AND lease_until <= ?
            """, (now, now, now))
            row = self.conn.execute(
                "SELECT * FROM messages WHERE state = 'queued' AND dispatch_id IS NULL AND available_at <= ? ORDER BY created_at, message_id LIMIT 1", (now,)
            ).fetchone()
            if row is None:
                return None
            token = uuid4().hex
            expires = now + duration
            self.conn.execute("""
                UPDATE messages SET state='leased', attempts=attempts+1,
                    total_attempts=total_attempts+1, worker_id=?, lease_token=?, lease_until=?, updated_at=?
                WHERE message_id=?
            """, (worker_id, token, expires, now, row["message_id"]))
            return {
                "message": json.loads(row["body"]), "attempts": row["attempts"] + 1,
                "lease_until": expires, "lease_token": token,
            }

    def _owned(self, message_id: str, worker_id: str, lease_token: str | None, now: float) -> sqlite3.Row:
        _text(message_id, "message_id")
        _text(worker_id, "worker_id")
        _text(lease_token, "lease_token")
        row = self.conn.execute("SELECT * FROM messages WHERE message_id = ?", (message_id,)).fetchone()
        if row is None:
            raise StoreError("unknown message_id")
        if (row["state"] != "leased" or row["worker_id"] != worker_id
                or row["lease_token"] != lease_token or row["lease_until"] <= now):
            raise StoreError("lease is absent, expired, or belongs to another claim")
        return row

    def begin_dispatch(self, message_id: str, worker_id: str, *, lease_token: str) -> str:
        """Fence and commit an attempt before invoking any external bridge.

        The immutable message_id remains the receiver's lookup/idempotency key;
        dispatch_id identifies this local attempt for compare-and-set recovery.
        """
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self._owned(message_id, worker_id, lease_token, now)
            if row["dispatch_id"] is not None or row["receipt"] is not None:
                raise StoreError("An external dispatch is already recorded; reconcile instead")
            self.conn.execute(
                "UPDATE messages SET dispatch_id=?, dispatch_started_at=?, updated_at=? WHERE message_id=?",
                (lease_token, now, now, message_id),
            )
        return lease_token

    def ack(self, message_id: str, worker_id: str, receipt: dict[str, Any]) -> None:
        if (type(receipt) is not dict or type(receipt.get("status")) is not str
                or receipt["status"] not in {"accepted", "completed"}):
            raise StoreError("ack requires an accepted/completed adapter receipt; blocked/failed is not success")
        encoded = canonical_json(receipt, max_bytes=65_536)
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            self._owned(message_id, worker_id, receipt.get("lease_token"), now)
            self.conn.execute("""
                UPDATE messages SET state='delivered', receipt=?, worker_id=NULL,
                    lease_token=NULL, lease_until=NULL, last_error=NULL, updated_at=? WHERE message_id=?
            """, (encoded, now, message_id))

    def fail(self, message_id: str, worker_id: str, error: str, retry_delay: float = 30,
             max_attempts: int = 3, *, lease_token: str | None = None, not_sent: bool = False) -> None:
        if type(not_sent) is not bool:
            raise StoreError("not_sent must be a boolean")
        error = _text(error, "error", 4_000)
        delay = _duration(retry_delay, "retry_delay", zero_allowed=True)
        if type(max_attempts) is not int or not 1 <= max_attempts <= 100:
            raise StoreError("max_attempts must be an integer from 1 through 100")
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self._owned(message_id, worker_id, lease_token, now)
            if row["receipt"] is not None or (row["dispatch_id"] is not None and not not_sent):
                raise StoreError("External dispatch recorded; an unknown outcome cannot be retried")
            state = "dead" if row["attempts"] >= max_attempts else "queued"
            self.conn.execute("""
                UPDATE messages SET state=?, available_at=?, max_attempts=?, last_error=?,
                    worker_id=NULL, lease_token=NULL, lease_until=NULL, dispatch_id=NULL,
                    dispatch_started_at=NULL, updated_at=? WHERE message_id=?
            """, (state, now + delay, max_attempts, error, now, message_id))

    def block(self, message_id: str, worker_id: str, reason: str, *, lease_token: str,
              receipt: dict[str, Any] | None = None, not_sent: bool = False) -> None:
        if type(not_sent) is not bool:
            raise StoreError("not_sent must be a boolean")
        encoded = canonical_json(receipt, max_bytes=65_536) if receipt is not None else None
        reason = _text(reason, "reason", 4_000)
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self._owned(message_id, worker_id, lease_token, now)
            if not_sent and (receipt is not None or row["receipt"] is not None):
                raise StoreError("A recorded acceptance cannot be classified as not sent")
            self.conn.execute("""
                UPDATE messages SET state='blocked', receipt=COALESCE(receipt,?), last_error=?, worker_id=NULL,
                    dispatch_id=CASE WHEN ? THEN NULL ELSE dispatch_id END,
                    dispatch_started_at=CASE WHEN ? THEN NULL ELSE dispatch_started_at END,
                    lease_token=NULL, lease_until=NULL, updated_at=? WHERE message_id=?
            """, (encoded, reason, not_sent, not_sent, now, message_id))

    def requeue(self, message_id: str) -> None:
        """Explicit operator retry after fixing a dead/blocked delivery cause."""
        _text(message_id, "message_id")
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self.conn.execute("SELECT state, receipt, dispatch_id FROM messages WHERE message_id=?", (message_id,)).fetchone()
            if row is None or row["state"] not in {"blocked", "dead"}:
                raise StoreError("only blocked/dead messages can be explicitly requeued")
            if row["receipt"] is not None:
                raise StoreError("External acceptance recorded; reconcile the original task instead of retrying")
            if row["dispatch_id"] is not None:
                raise StoreError("External dispatch outcome unknown; reconcile the original attempt before retrying")
            self.conn.execute("""
                UPDATE messages SET state='queued', attempts=0, available_at=?, last_error=NULL,
                    receipt=NULL, worker_id=NULL, lease_token=NULL, lease_until=NULL, updated_at=?
                WHERE message_id=?
            """, (now, now, message_id))

    def retain_dispatch_receipt(self, message_id: str, dispatch_id: str,
                                receipt: dict[str, Any], reason: str) -> dict[str, Any]:
        """Preserve an acceptance after lease loss without acknowledging success.

        The original dispatch ID, rather than an unexpired worker lease, fences
        this evidence-only write. It cannot attach an old receipt to a released
        or newer attempt, replace the first receipt, or mark delivery complete.
        Database failures propagate; a receipt is reported only after commit.
        """
        from .adapters import AcceptedReceiptError, AdapterError, validate_receipt

        _text(message_id, "message_id")
        _text(dispatch_id, "dispatch_id")
        reason = _text(reason, "reason", 4_000)
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self.conn.execute("SELECT * FROM messages WHERE message_id=?", (message_id,)).fetchone()
            if (row is None or row["dispatch_id"] != dispatch_id
                    or row["state"] not in {"leased", "blocked"}):
                raise StoreError("Receipt does not belong to the current unresolved dispatch")
            try:
                metadata = validate_receipt(json.loads(row["body"]), receipt)
            except AcceptedReceiptError as exc:
                metadata = exc.receipt
            except AdapterError as exc:
                raise StoreError(str(exc)) from exc
            encoded = canonical_json(metadata, max_bytes=65_536)
            # Keep the first accepted external reference and its original reason.
            retained = json.loads(row["receipt"]) if row["receipt"] is not None else metadata
            retained_reason = row["last_error"] if row["receipt"] is not None else reason
            changed = self.conn.execute("""
                UPDATE messages SET state='blocked', receipt=COALESCE(receipt,?),
                    last_error=?, worker_id=NULL, lease_token=NULL, lease_until=NULL, updated_at=?
                WHERE message_id=? AND dispatch_id=? AND state IN ('leased','blocked')
            """, (encoded, retained_reason, now, message_id, dispatch_id))
            if changed.rowcount != 1:
                raise StoreError("Dispatch changed before its receipt could be retained")
        return {"message_id": message_id, "dispatch_id": dispatch_id, "state": "blocked",
                "receipt": retained, "task_completed": False, "reason": retained_reason}

    def reconcile(self, message_id: str, dispatch_id: str, *, evidence: str,
                  receipt: dict[str, Any] | None = None, not_sent: bool = False,
                  prior_call_ended: bool = False) -> dict[str, Any]:
        """Record an operator's evidence; never call or automatically retry a bridge.

        A not-sent verdict also attests the original call has ended and no late
        acceptance or side effect remains possible. The local operator must
        establish that with the receiver; this method cannot attest a provider.
        """
        from .adapters import AcceptedReceiptError, AdapterError, validate_receipt

        _text(message_id, "message_id")
        _text(dispatch_id, "dispatch_id")
        evidence = _text(evidence, "evidence", 2_000)
        if type(not_sent) is not bool or type(prior_call_ended) is not bool:
            raise StoreError("Reconciliation confirmations must be booleans")
        if (receipt is not None) == not_sent:
            raise StoreError("Choose exactly one of an acceptance receipt or confirmed not-sent")
        if not_sent and not prior_call_ended:
            raise StoreError("Confirm the original call ended with no possible late acceptance or side effect")
        with self._transaction():
            self._check_repository_locked()
            now = self._now()
            row = self.conn.execute("SELECT * FROM messages WHERE message_id=?", (message_id,)).fetchone()
            if row is None or row["state"] != "blocked" or row["dispatch_id"] != dispatch_id:
                raise StoreError("Reconciliation requires the current blocked dispatch_id")
            if row["receipt"] is not None:
                raise StoreError("External acceptance already recorded; preserve and reconcile that original task")
            metadata = None
            state = "blocked"
            reason = "Confirmed not sent; explicit retry is permitted"
            if receipt is not None:
                try:
                    metadata = validate_receipt(json.loads(row["body"]), receipt)
                    state, reason = "delivered", None
                except AcceptedReceiptError as exc:
                    metadata, reason = exc.receipt, str(exc)
                except AdapterError as exc:
                    raise StoreError(str(exc)) from exc
            decision = canonical_json({"dispatch_id": dispatch_id, "evidence": evidence,
                                       "outcome": "not_sent" if not_sent else "acceptance_recorded",
                                       "prior_call_ended": prior_call_ended, "recorded_at": now})
            encoded = canonical_json(metadata, max_bytes=65_536) if metadata is not None else None
            self.conn.execute("""
                UPDATE messages SET state=?, receipt=?, last_error=?, reconciliation=?,
                    dispatch_id=CASE WHEN ? THEN NULL ELSE dispatch_id END,
                    dispatch_started_at=CASE WHEN ? THEN NULL ELSE dispatch_started_at END,
                    updated_at=? WHERE message_id=?
            """, (state, encoded, reason, decision, not_sent, not_sent, now, message_id))
        return {"message_id": message_id, "dispatch_id": dispatch_id, "state": state,
                "receipt": metadata, "task_completed": False}

    def list_messages(self) -> list[dict[str, Any]]:
        summaries = []
        with self._transaction():
            self._check_repository_locked()
            for row in self.conn.execute("SELECT * FROM messages ORDER BY created_at, message_id"):
                message = json.loads(row["body"])
                reconciliation = json.loads(row["reconciliation"]) if row["reconciliation"] else None
                summaries.append({
                    **{key: message[key] for key in ("message_id", "repository", "kind", "source_role", "target_role", "correlation_id")},
                    **{key: row[key] for key in ("state", "attempts", "total_attempts", "available_at", "worker_id", "lease_until", "last_error", "created_at", "updated_at", "dispatch_id", "dispatch_started_at")},
                    "receipt": json.loads(row["receipt"]) if row["receipt"] else None,
                    "reconciliation": reconciliation,
                    "reconciliation_current": bool(reconciliation and row["dispatch_id"] is not None
                                                    and reconciliation["dispatch_id"] == row["dispatch_id"]),
                })
        return summaries

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> SQLiteStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()
