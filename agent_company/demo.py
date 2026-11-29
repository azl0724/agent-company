"""Offline protocol exercise. No external API, model, shell, or browser is used."""

from copy import deepcopy
from pathlib import Path
import tempfile

from .protocol import validate_review
from .store import SQLiteStore


def run_demo(repository: str) -> dict:
    head = "a" * 40
    messages = [
        {"schema_version": 1, "message_id": "demo:cto:dots", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "task.request", "source_role": "cto",
         "target_role": "dots", "payload": {"requested_role": "codex", "objective": "Offline demo only"}},
        {"schema_version": 1, "message_id": "demo:dots:codex", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "task.request", "source_role": "dots",
         "target_role": "codex", "payload": {"objective": "Offline demo only"}},
        {"schema_version": 1, "message_id": "demo:codex:deepseek", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "task.request", "source_role": "codex",
         "target_role": "deepseek", "payload": {"objective": "Offline demo only"}},
        {"schema_version": 1, "message_id": "demo:deepseek:codex", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "task.result", "source_role": "deepseek",
         "target_role": "codex", "payload": {"summary": "Simulated implementation result; not real code delivery"}},
        {"schema_version": 1, "message_id": "demo:dots:review", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "review.request", "source_role": "dots",
         "target_role": "astra_review", "payload": {"review_type": "code", "head_sha": head,
          "model": "gpt-6.2-astra", "reasoning_effort": "max"}},
        {"schema_version": 1, "message_id": "demo:review:cto", "repository": repository,
         "correlation_id": "demo:issue:1", "kind": "review.result", "source_role": "astra_review",
         "target_role": "cto", "payload": {"reviewed_sha": head, "model": "gpt-6.2-astra",
          "reasoning_effort": "max", "outcome": "approve", "blocking_findings": 0,
          "evidence_url": "https://github.com/" + repository + "/issues/1"}},
    ]
    with tempfile.TemporaryDirectory(prefix="agent-company-demo-") as tmp:
        store = SQLiteStore(str(Path(tmp) / "demo.sqlite3"))
        try:
            for message in messages:
                store.put(message)
            duplicate_rejected = not store.put(deepcopy(messages[0]))
            delivered = 0
            while claimed := store.claim("offline-demo"):
                mid = claimed["message"]["message_id"]
                store.ack(mid, "offline-demo", {"status": "accepted", "external_id": "simulation",
                          "message_id": mid, "lease_token": claimed["lease_token"]})
                delivered += 1
            validate_review(messages[-1], head, repository=repository)
            return {"mode": "offline_simulation", "external_models_invoked": False,
                    "repository_changed": False, "messages_delivered": delivered,
                    "duplicate_rejected": duplicate_rejected,
                    "review_contract": {"model": "gpt-6.2-astra", "reasoning_effort": "max",
                                        "head_sha_checked": True},
                    "note": "Protocol and durable delivery exercised with synthetic data; no real review approval"}
        finally:
            store.close()
