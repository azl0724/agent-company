"""Normalize GitHub events into data-only Agent Company messages.

This module never executes repository content or contacts a model. Command
comments must consist solely of one exact command, from a configured actor.
PR metadata is untrusted data even when an event was delivered by GitHub.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any


MESSAGE_MARKER = "<!-- agent-company:message:v1 -->"
COMMANDS = {"/company develop", "/company architecture", "/company review"}
REVIEW_MODEL = "gpt-6.2-astra"
REVIEW_EFFORT = "max"
_SHA = re.compile(r"^[0-9a-f]{40}$")
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubEventError(ValueError):
    """An event cannot safely be converted into a message."""


def _number(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GitHubEventError("issue/PR number must be a positive integer")
    return value


def _sha(value: Any) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise GitHubEventError("review requires a current 40-character commit SHA")
    return value


def _context_url(repository: str, number: int, is_pr: bool) -> str:
    return f"https://github.com/{repository}/{'pull' if is_pr else 'issues'}/{number}"


def normalize_event(
    event_name: str,
    payload: dict[str, Any],
    delivery_id: str,
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return zero or one message for a supported, properly scoped event.

    ``delivery_id`` is transport metadata, not part of message identity. A
    webhook replay and an Actions delivery of the same request share identity.
    A manual comment's first persisted receipt freezes its refreshed review
    SHA; later branch movement must not create another task for that comment.
    Automatic PR reviews instead identify each distinct head SHA. Mutable
    titles, authors, timestamps and CI status are not stored in the envelope.

    ``issue_comment`` reviews need ``_company_context.head_sha`` populated by
    the trusted router using GitHub's API. Architecture review of an Issue
    instead needs ``_company_context.base_sha``. Direct PR webhook delivery
    uses the PR's head SHA. A webhook host must verify its signature *before*
    calling this pure function; a JSON payload does not authenticate itself.
    """
    if not isinstance(payload, dict) or not isinstance(config, dict):
        raise GitHubEventError("payload and config must be JSON objects")
    repository = config.get("repository")
    if not isinstance(repository, str) or not _REPOSITORY.fullmatch(repository):
        raise GitHubEventError("config.repository must be owner/repository")
    if (payload.get("repository") or {}).get("full_name") != repository:
        raise GitHubEventError("event repository does not match configuration")
    if not isinstance(delivery_id, str) or not delivery_id or len(delivery_id) > 200:
        raise GitHubEventError("delivery_id must be a non-empty bounded string")
    trusted = config.get("trusted_github_actors", [])
    if not isinstance(trusted, list) or not all(isinstance(x, str) for x in trusted):
        raise GitHubEventError("trusted_github_actors must be a list of logins")
    actor = str((payload.get("sender") or {}).get("login") or "")
    action = payload.get("action")
    context = payload.get("_company_context") or {}
    result: dict[str, Any]
    identity: str

    if event_name == "issue_comment":
        if action != "created":
            return []
        comment = payload.get("comment") or {}
        body = comment.get("body")
        if not isinstance(body, str) or MESSAGE_MARKER in body:
            return []
        # A mention inside prose, a quote, a code fence or another instruction
        # is not an executable command. The entire comment is the command.
        command = body.strip()
        if command not in COMMANDS:
            return []
        comment_actor = str((comment.get("user") or {}).get("login") or "")
        if actor not in trusted or comment_actor != actor:
            return []
        issue = payload.get("issue") or {}
        number = _number(issue.get("number"))
        comment_id = _number(comment.get("id"))
        is_pr = bool(issue.get("pull_request"))
        result = {
            "issue_number": number,
            "comment_id": comment_id,
            "context_url": _context_url(repository, number, is_pr),
            "command": command,
            "content_trust": "untrusted_repository_content",
        }
        identity = f"github:{repository}:comment:{comment_id}:{command.split()[-1]}"
        if is_pr:
            result["pr_number"] = number
        if command == "/company develop":
            kind = "task.request"
            result.update(requested_role="codex", task_type="implementation")
        else:
            if command == "/company review" and not is_pr:
                raise GitHubEventError("/company review belongs on a PR; use /company architecture on an Issue")
            head_sha = context.get("head_sha") if is_pr else context.get("base_sha")
            kind = "review.request"
            result.update(
                requested_role="astra_review",
                review_type="architecture" if command.endswith("architecture") else "code",
                head_sha=_sha(head_sha),
                execution_policy="read_only_review",
            )
            # The trusted API refresh is delivery-time context, not a new
            # user request. Storage and GitHub receipts keep the first body
            # for this stable comment identity when a replay observes a new
            # head. A genuinely new request requires a new comment ID.
    elif event_name in {"pull_request", "pull_request_target"}:
        if action not in {"opened", "reopened", "synchronize", "ready_for_review"}:
            return []
        pr = payload.get("pull_request") or {}
        if pr.get("draft") or pr.get("state", "open") != "open":
            return []
        base_repo = ((pr.get("base") or {}).get("repo") or {}).get("full_name")
        if base_repo != repository:
            raise GitHubEventError("PR base repository must match the configured repository")
        number = _number(pr.get("number", payload.get("number")))
        kind = "review.request"
        result = {
            "requested_role": "astra_review",
            "review_type": "code",
            "issue_number": number,
            "pr_number": number,
            "head_sha": _sha((pr.get("head") or {}).get("sha")),
            "context_url": _context_url(repository, number, True),
            "content_trust": "untrusted_repository_content",
            "execution_policy": "read_only_review",
        }
        identity = f"github:{repository}:pr:{number}:review:code:{result['head_sha']}"
    else:
        return []

    if kind == "review.request":
        if config.get("review_model") != REVIEW_MODEL or config.get("review_reasoning_effort") != REVIEW_EFFORT:
            raise GitHubEventError("review policy must require gpt-6.2-astra with max reasoning")
        result.update(model=REVIEW_MODEL, reasoning_effort=REVIEW_EFFORT)
    message = {
        "schema_version": 1,
        "message_id": "gh-" + hashlib.sha256(identity.encode()).hexdigest(),
        "repository": repository,
        "correlation_id": f"github:{repository}:issue:{result['issue_number']}",
        "causation_id": "github-request:" + hashlib.sha256(identity.encode()).hexdigest(),
        "kind": kind,
        "source_role": "muse",
        "target_role": "dots",
        "payload": result,
    }
    return [message]
