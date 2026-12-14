"""Versioned, transport-independent messages for Agent Company.

Role names are protocol declarations, not authentication. A transport MUST
authenticate the sender before admitting a message to this validator/queue.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any
from urllib.parse import unquote, urlsplit

from .model_policy import ModelPolicyError, require_profile

SCHEMA_VERSION = 1
MAX_MESSAGE_BYTES = 262_144
MAX_STRING_LENGTH = 65_536
MAX_DEPTH = 12
ROLES = frozenset({"ceo", "cto", "dots", "muse", "codex", "deepseek", "astra_review"})
KINDS = frozenset({"task.request", "review.request", "task.result", "review.result", "task.blocked"})

_REQUIRED = frozenset({
    "schema_version", "message_id", "repository", "correlation_id", "kind",
    "source_role", "target_role", "payload",
})
_OPTIONAL = frozenset({"causation_id", "created_at"})
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,191}\Z")
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,99}/[A-Za-z0-9_.-]{1,100}\Z")
_SHA = re.compile(r"[0-9a-f]{40}\Z")

# These are permitted transport hops, not the responsibility hierarchy.
# Muse manages GitHub records; dots dispatches to Codex and Astra. CEO/CTO
# governance is outside the automatic route graph, with CTO/Muse as its boundary.
# Codex reports review-ready work as task.result; Muse records the PR before a
# GitHub command/CI event creates the review.request. A permitted hop alone does
# not prove that the preceding hops, record write, or task acceptance happened.
_ROUTES = {
    "task.request": {
        ("cto", "muse"), ("muse", "dots"),
        ("dots", "codex"), ("codex", "deepseek"),
    },
    "review.request": {
        ("cto", "muse"), ("muse", "dots"), ("dots", "astra_review"),
    },
    "task.result": {
        ("deepseek", "codex"), ("codex", "dots"), ("dots", "muse"),
        ("muse", "dots"), ("muse", "cto"),
    },
    "review.result": {
        ("astra_review", "dots"), ("dots", "muse"), ("muse", "cto"),
        ("muse", "dots"), ("dots", "codex"),
    },
    "task.blocked": {
        ("deepseek", "codex"), ("codex", "dots"), ("astra_review", "dots"),
        ("dots", "muse"), ("muse", "dots"), ("muse", "cto"),
    },
}

# Configuration retains governance roles, but only roles with an incoming hop
# need delivery adapters. Keep operational checks aligned with the route policy.
DELIVERY_TARGET_ROLES = frozenset(target for hops in _ROUTES.values() for _, target in hops)


class ProtocolError(ValueError):
    """An envelope or review does not satisfy the protocol."""


def _json_value(value: Any, path: str = "$", depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise ProtocolError(f"{path}: JSON nesting exceeds {MAX_DEPTH}")
    if value is None or type(value) is bool:
        return
    if type(value) is str:
        if len(value) > MAX_STRING_LENGTH:
            raise ProtocolError(f"{path}: string exceeds {MAX_STRING_LENGTH} characters")
        return
    if type(value) is int:
        if abs(value) > 2**63 - 1:
            raise ProtocolError(f"{path}: integer is outside the signed 64-bit range")
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ProtocolError(f"{path}: non-finite numbers are not JSON values")
        return
    if type(value) is list:
        if len(value) > 500:
            raise ProtocolError(f"{path}: array exceeds 500 entries")
        for i, item in enumerate(value):
            _json_value(item, f"{path}[{i}]", depth + 1)
        return
    if type(value) is dict:
        if len(value) > 500:
            raise ProtocolError(f"{path}: object exceeds 500 entries")
        for key, item in value.items():
            if type(key) is not str or not key or len(key) > 128:
                raise ProtocolError(f"{path}: keys must be nonempty strings of at most 128 characters")
            _json_value(item, f"{path}.{key}", depth + 1)
        return
    raise ProtocolError(f"{path}: unsupported JSON value type {type(value).__name__}")


def canonical_json(value: Any, *, max_bytes: int = MAX_MESSAGE_BYTES) -> str:
    """Validate bounded JSON and serialize it deterministically."""
    _json_value(value)
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
        size = len(encoded.encode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise ProtocolError("message is not valid UTF-8 JSON") from exc
    if size > max_bytes:
        raise ProtocolError(f"JSON document exceeds {max_bytes} bytes")
    return encoded


def _identifier(value: Any, name: str) -> None:
    if type(value) is not str or not _IDENTIFIER.fullmatch(value):
        raise ProtocolError(f"{name} must be a bounded ASCII identifier")


def _sha(value: Any, name: str) -> None:
    if type(value) is not str or not _SHA.fullmatch(value):
        raise ProtocolError(f"{name} must be a full lowercase 40-character commit SHA")


def _repository(value: Any) -> None:
    if type(value) is not str or not _REPOSITORY.fullmatch(value):
        raise ProtocolError("repository must be an owner/name GitHub repository")
    if value.split("/", 1)[1] in {".", ".."}:
        raise ProtocolError("repository name cannot be . or ..")


def _evidence_url(value: Any, repository: str) -> None:
    if type(value) is not str or len(value) > 2_048:
        raise ProtocolError("payload.evidence_url must be a bounded HTTPS GitHub URL")
    try:
        url = urlsplit(value)
        valid = (
            url.scheme == "https" and url.hostname == "github.com"
            and url.username is None and url.password is None and url.port is None
            and url.path.casefold().startswith("/" + repository.casefold() + "/")
            and not any(ord(c) < 32 for c in value)
            and value == value.strip()
            and not any(part in {".", ".."} for part in unquote(url.path).split("/"))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ProtocolError("payload.evidence_url must point to this repository on https://github.com")


def validate_message(message: dict[str, Any], repository: str | None = None) -> dict[str, Any]:
    """Validate and detach an envelope from its caller's mutable objects.

    ``repository`` is an optional trust boundary, compared case-insensitively.
    This does not verify that GitHub evidence exists or that a model actually
    ran. Provider/bridge evidence and sender authentication are separate gates.
    """
    if type(message) is not dict:
        raise ProtocolError("message must be a JSON object")
    encoded = canonical_json(message)
    missing, extra = _REQUIRED - message.keys(), message.keys() - (_REQUIRED | _OPTIONAL)
    if missing:
        raise ProtocolError("missing envelope fields: " + ", ".join(sorted(missing)))
    if extra:
        raise ProtocolError("unknown envelope fields: " + ", ".join(sorted(extra)))
    if type(message["schema_version"]) is not int or message["schema_version"] != SCHEMA_VERSION:
        raise ProtocolError("schema_version must be integer 1")
    for name in ("message_id", "correlation_id"):
        _identifier(message[name], name)
    if "causation_id" in message:
        _identifier(message["causation_id"], "causation_id")
    _repository(message["repository"])
    if repository is not None:
        _repository(repository)
        if message["repository"].casefold() != repository.casefold():
            raise ProtocolError("message repository does not match the configured repository")
    if "created_at" in message:
        value = message["created_at"]
        if type(value) is not str or len(value) > 40 or "T" not in value:
            raise ProtocolError("created_at must be an ISO 8601 timestamp with a timezone")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ProtocolError("created_at must be an ISO 8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise ProtocolError("created_at must include a timezone")
    kind, source, target = message["kind"], message["source_role"], message["target_role"]
    if type(kind) is not str or kind not in KINDS:
        raise ProtocolError("unsupported message kind")
    if type(source) is not str or source not in ROLES or type(target) is not str or target not in ROLES:
        raise ProtocolError("source_role and target_role must be known roles")
    if (source, target) not in _ROUTES[kind]:
        raise ProtocolError(f"route {source} -> {target} is not allowed for {kind}")
    payload = message["payload"]
    if type(payload) is not dict:
        raise ProtocolError("payload must be an object")
    for number in ("issue_number", "pr_number"):
        if number in payload and (type(payload[number]) is not int or payload[number] <= 0):
            raise ProtocolError(f"payload.{number} must be a positive integer")
    if "requested_role" in payload:
        requested = payload["requested_role"]
        if type(requested) is not str or requested not in ROLES:
            raise ProtocolError("payload.requested_role must be a known role")
        if kind == "task.request" and requested == "astra_review":
            raise ProtocolError("Astra review work must use review.request with the pinned review profile")
        if kind == "task.request":
            expected = "deepseek" if (source, target) == ("codex", "deepseek") else "codex"
            if requested != expected:
                raise ProtocolError(f"task.request requested_role must be {expected} for this route")
        if kind == "review.request" and requested != "astra_review":
            raise ProtocolError("review.request requested_role must be astra_review")
    try:
        if kind in {"review.request", "review.result"}:
            require_profile(payload, "astra_review")
        elif kind == "task.request" and target != "deepseek":
            require_profile(payload, "codex")
    except ModelPolicyError as exc:
        raise ProtocolError(str(exc)) from exc
    if kind == "review.request":
        _sha(payload.get("head_sha"), "payload.head_sha")
        if type(payload.get("review_type")) is not str or payload["review_type"] not in {"architecture", "code"}:
            raise ProtocolError("payload.review_type must be architecture or code")
    elif kind == "review.result":
        _sha(payload.get("reviewed_sha"), "payload.reviewed_sha")
        if type(payload.get("outcome")) is not str or payload["outcome"] not in {"approve", "changes_requested"}:
            raise ProtocolError("payload.outcome must be approve or changes_requested")
        count = payload.get("blocking_findings")
        if type(count) is not int or count < 0 or count > 10_000:
            raise ProtocolError("payload.blocking_findings must be a nonnegative integer")
        if payload["outcome"] == "approve" and count != 0:
            raise ProtocolError("a review with blocking findings cannot approve")
        _evidence_url(payload.get("evidence_url"), message["repository"])
    elif kind == "task.blocked":
        reason = payload.get("reason")
        if type(reason) is not str or not reason.strip() or len(reason) > 4_000:
            raise ProtocolError("task.blocked requires a bounded nonempty payload.reason")
    return json.loads(encoded)


def validate_review(message: dict[str, Any], current_head_sha: str,
                    repository: str | None = None) -> dict[str, Any]:
    """Validate a review result against the current exact PR/design commit."""
    _sha(current_head_sha, "current_head_sha")
    validated = validate_message(message, repository)
    if validated["kind"] != "review.result":
        raise ProtocolError("a request or delivery receipt is not a review result")
    if validated["payload"]["reviewed_sha"] != current_head_sha:
        raise ProtocolError("review is stale: reviewed_sha does not match the current HEAD")
    return validated
