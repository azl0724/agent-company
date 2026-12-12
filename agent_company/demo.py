"""Offline protocol exercise. No external API, model, shell, or browser is used."""

from copy import deepcopy
from pathlib import Path
import tempfile

from .protocol import validate_review
from .model_policy import profile_for
from .store import SQLiteStore


def run_demo(repository: str) -> dict:
    head = "a" * 40
    messages = []

    def add(kind: str, source: str, target: str, payload: dict) -> None:
        message = {
            "schema_version": 1, "message_id": f"demo:{len(messages) + 1}:{source}:{target}",
            "repository": repository, "correlation_id": "demo:issue:1", "kind": kind,
            "source_role": source, "target_role": target, "payload": deepcopy(payload),
        }
        if messages:
            message["causation_id"] = messages[-1]["message_id"]
        messages.append(message)

    # Governance supplies the task to Muse. Each envelope describes only one
    # transport hop; forwarding does not transfer delivery accountability.
    task = {"requested_role": "codex", "objective": "Offline demo only", **profile_for("codex")}
    add("task.request", "cto", "muse", task)
    add("task.request", "muse", "dots", task)
    add("task.request", "dots", "codex", task)
    add("task.request", "codex", "deepseek", {"objective": "Offline demo only", "requested_role": "deepseek"})
    result = {"summary": "Simulated implementation result; not real code delivery"}
    add("task.result", "deepseek", "codex", result)
    add("task.result", "codex", "dots", result)
    add("task.result", "dots", "muse", result)

    # Muse would record the PR in GitHub before emitting its review request.
    # This demo constructs synthetic inputs; it does not perform those actions.
    review = {"review_type": "code", "head_sha": head, "requested_role": "astra_review",
              **profile_for("astra_review")}
    add("review.request", "muse", "dots", review)
    add("review.request", "dots", "astra_review", review)
    findings = {"reviewed_sha": head, **profile_for("astra_review"),
                "outcome": "approve", "blocking_findings": 0,
                "evidence_url": "https://github.com/" + repository + "/issues/1"}
    add("review.result", "astra_review", "dots", findings)
    add("review.result", "dots", "muse", findings)
    add("review.result", "muse", "cto", findings)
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
                    "transport_hops": [{key: message[key] for key in ("kind", "source_role", "target_role")}
                                       for message in messages],
                    "duplicate_rejected": duplicate_rejected,
                    "review_contract": {**profile_for("astra_review"),
                                        "head_sha_checked": True},
                    "note": "Protocol and durable delivery exercised with synthetic data; no real review approval"}
        finally:
            store.close()
