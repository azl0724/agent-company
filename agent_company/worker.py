"""A delivery worker: acknowledgement is separate from task acceptance criteria."""

from __future__ import annotations

import uuid

from .adapters import AdapterError, AdapterUnavailable, ReceiptProfileMismatch, deliver
from .protocol import ProtocolError, validate_message


def work_once(store, config: dict, *, execute: bool = False, worker_id: str | None = None, base_dir=".") -> dict:
    store.bind_repository(config["repository"])
    if not execute:
        return {"mode": "dry-run", "executed": False,
                "note": "No messages claimed; use --execute only with operator-owned bridge configuration",
                "queue": store.list_messages()}
    worker_id = worker_id or "worker-" + uuid.uuid4().hex
    # Bridge delivery is bounded at 300s. A bridge should promptly return a task ID
    # for long model runs; this lease is for handoff, not the model's whole task.
    claimed = store.claim(worker_id, lease_seconds=330)
    if claimed is None:
        return {"state": "idle"}
    token = claimed["lease_token"]
    mid = claimed["message"]["message_id"]
    try:
        message = validate_message(claimed["message"], repository=config["repository"])
    except ProtocolError as exc:
        # Old queues can contain routes that a newer policy no longer permits.
        # Keep their immutable bodies for audit, release the lease, and let the
        # operator create a new handoff instead of silently rerouting history.
        reason = ("Message rejected by current protocol: " + str(exc))[:4_000]
        store.block(mid, worker_id, reason, lease_token=token)
        return {"message_id": mid, "state": "blocked", "reason": reason}
    try:
        receipt = deliver(message, config["adapters"][message["target_role"]], base_dir)
        store.ack(mid, worker_id, {**receipt, "lease_token": token})
        return {"message_id": mid, "state": "delivered", "receipt": receipt,
                "task_completed": False, "note": "Delivery receipt is not task or review acceptance"}
    except ReceiptProfileMismatch as exc:
        store.block(mid, worker_id, str(exc), lease_token=token, receipt=exc.receipt)
        return {"message_id": mid, "state": "blocked", "reason": str(exc),
                "receipt": exc.receipt, "task_completed": False}
    except AdapterUnavailable as exc:
        store.block(mid, worker_id, str(exc), lease_token=token)
        return {"message_id": mid, "state": "blocked", "reason": str(exc)}
    except AdapterError as exc:
        store.fail(mid, worker_id, str(exc), retry_delay=30, max_attempts=3, lease_token=token)
        return {"message_id": mid, "state": "delivery_failed", "reason": str(exc)}
