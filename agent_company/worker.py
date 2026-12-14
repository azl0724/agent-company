"""A delivery worker: acknowledgement is separate from task acceptance criteria."""

from __future__ import annotations

import uuid

from .adapters import AcceptedReceiptError, AdapterError, AdapterNotSent, AdapterUnavailable, deliver
from .protocol import ProtocolError, validate_message
from .store import StoreError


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
        # Commit the attempt identity before any bridge can create a side effect.
        # A lost response or a crash after this point requires reconciliation.
        dispatch_id = store.begin_dispatch(mid, worker_id, lease_token=token)
        receipt = deliver(message, config["adapters"][message["target_role"]], base_dir)
        try:
            store.ack(mid, worker_id, {**receipt, "lease_token": token})
        except StoreError:
            return store.retain_dispatch_receipt(
                mid, dispatch_id, receipt,
                "Acceptance retained after lease ownership ended; reconcile the original dispatch",
            )
        return {"message_id": mid, "state": "delivered", "receipt": receipt,
                "task_completed": False, "note": "Delivery receipt is not task or review acceptance"}
    except AcceptedReceiptError as exc:
        try:
            store.block(mid, worker_id, str(exc), lease_token=token, receipt=exc.receipt)
        except StoreError:
            return store.retain_dispatch_receipt(mid, dispatch_id, exc.receipt, str(exc))
        return {"message_id": mid, "state": "blocked", "reason": str(exc),
                "receipt": exc.receipt, "task_completed": False}
    except AdapterUnavailable as exc:
        store.block(mid, worker_id, str(exc), lease_token=token, not_sent=True)
        return {"message_id": mid, "state": "blocked", "reason": str(exc)}
    except AdapterNotSent as exc:
        store.fail(mid, worker_id, str(exc), retry_delay=30, max_attempts=3,
                   lease_token=token, not_sent=True)
        return {"message_id": mid, "state": "delivery_failed", "reason": str(exc)}
    except AdapterError as exc:
        reason = "Delivery outcome unknown; reconcile the original dispatch before retrying. " + str(exc)
        store.block(mid, worker_id, reason[:4_000], lease_token=token)
        return {"message_id": mid, "dispatch_id": dispatch_id, "state": "blocked",
                "delivery_unknown": True, "task_completed": False, "reason": reason[:4_000]}
