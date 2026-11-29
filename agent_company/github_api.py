"""Trusted GitHub metadata enrichment shared by Actions, webhook and installed CLI.

Incoming payload context is never accepted as a replacement for API metadata.
This module does not execute PR content or invoke models.
"""

from __future__ import annotations

import json
import re
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from .github_events import COMMANDS, GitHubEventError, normalize_event


class GitHubAPIError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Reject redirects rather than forwarding an Authorization header."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubClient:
    def __init__(self, repository: str, token: str | None):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise GitHubAPIError("invalid repository")
        self.repository = repository
        self.prefix = f"/repos/{repository}"
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method: str, suffix: str, data: Any = None) -> Any:
        if not suffix.startswith("/") or ".." in suffix or "#" in suffix:
            raise GitHubAPIError("invalid API path")
        if method not in {"GET", "POST"}:
            raise GitHubAPIError("unsupported API method")
        if method == "POST" and not self.token:
            raise GitHubAPIError("GITHUB_TOKEN is required to create a handoff comment")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "agent-company-router",
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            "https://api.github.com" + self.prefix + suffix,
            method=method,
            data=body,
            headers=headers,
        )
        try:
            with self.opener.open(req, timeout=30) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
        except urllib.error.HTTPError as exc:
            # Never print headers, tokens, or the body supplied by an endpoint.
            raise GitHubAPIError(f"GitHub API {method} failed with HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise GitHubAPIError("GitHub API connection failed") from None
        if len(raw) > 5 * 1024 * 1024:
            raise GitHubAPIError("GitHub API response exceeded size limit")
        try:
            return json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            raise GitHubAPIError("GitHub API returned invalid JSON") from None

    def paginated(self, suffix: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        separator = "&" if "?" in suffix else "?"
        for page in range(1, 101):
            batch = self.request("GET", f"{suffix}{separator}per_page=100&page={page}")
            if not isinstance(batch, list):
                raise GitHubAPIError("expected paginated GitHub list")
            items.extend(batch)
            if len(batch) < 100:
                return items
        raise GitHubAPIError("GitHub pagination limit reached; refusing an incomplete duplicate check")


def _current_pr(client: GitHubClient, number: int) -> dict[str, Any]:
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        raise GitHubEventError("invalid PR number")
    pr = client.request("GET", f"/pulls/{number}")
    if not isinstance(pr, dict):
        raise GitHubEventError("GitHub returned invalid PR metadata")
    if ((pr.get("base") or {}).get("repo") or {}).get("full_name") != client.repository:
        raise GitHubEventError("PR metadata belongs to a different repository")
    return pr


def event_messages(
    event_name: str,
    event: dict[str, Any],
    config: dict[str, Any],
    client: GitHubClient,
) -> list[dict[str, Any]]:
    """Enrich GitHub events with current metadata and reject stale CI runs."""
    repository = config["repository"]
    if (event.get("repository") or {}).get("full_name") != repository:
        raise GitHubEventError("event repository does not match configuration")
    if event_name == "issue_comment":
        comment = event.get("comment") or {}
        command = str(comment.get("body") or "").strip()
        actor = (event.get("sender") or {}).get("login")
        comment_actor = (comment.get("user") or {}).get("login")
        if event.get("action") != "created" or command not in COMMANDS:
            return []
        if actor not in config.get("trusted_github_actors", []) or actor != comment_actor:
            return []
        issue = event.get("issue") or {}
        enriched = dict(event)
        enriched["_company_context"] = {}
        if issue.get("pull_request"):
            pr = _current_pr(client, issue.get("number"))
            if pr.get("state") != "open":
                return []
            enriched["_company_context"]["head_sha"] = (pr.get("head") or {}).get("sha")
        elif command == "/company architecture":
            default = (event.get("repository") or {}).get("default_branch")
            if not isinstance(default, str) or not default:
                raise GitHubEventError("repository default branch is missing")
            commit = client.request("GET", "/commits/" + urllib.parse.quote(default, safe=""))
            enriched["_company_context"]["base_sha"] = commit.get("sha")
        identifier = comment.get("id")
        if isinstance(identifier, bool) or not isinstance(identifier, int) or identifier <= 0:
            raise GitHubEventError("GitHub comment ID is missing")
        return normalize_event(event_name, enriched, f"comment:{identifier}", config)

    if event_name != "workflow_run":
        raise GitHubEventError("Actions router accepts issue_comment or workflow_run only")
    run = event.get("workflow_run") or {}
    if event.get("action") != "completed" or run.get("name") != "CI" or run.get("event") != "pull_request":
        return []
    if (run.get("repository") or {}).get("full_name") != repository:
        raise GitHubEventError("workflow run belongs to a different repository")
    run_id = run.get("id")
    if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
        raise GitHubEventError("workflow run ID is missing")
    head_sha = run.get("head_sha")
    if not isinstance(head_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", head_sha):
        raise GitHubEventError("workflow run head SHA is invalid")
    related = run.get("pull_requests") or []
    # Fork workflow payloads may omit associated PRs. The lookup remains in
    # this configured repository and fetches metadata only.
    if not related:
        related = client.paginated(f"/commits/{head_sha}/pulls")
    numbers = sorted({x["number"] for x in related if isinstance(x, dict) and isinstance(x.get("number"), int)})
    if len(numbers) > 20:
        raise GitHubEventError("too many associated PRs; route explicitly with /company review")
    messages = []
    for number in numbers:
        pr = _current_pr(client, number)
        if pr.get("state") != "open" or pr.get("draft"):
            continue
        if (pr.get("head") or {}).get("sha") != head_sha:
            continue  # An old CI completion must not request a review of new code.
        normalized = {
            "repository": event["repository"],
            "sender": run.get("actor") or event.get("sender") or {},
            "action": "synchronize",
            "pull_request": pr,
        }
        messages.extend(normalize_event("pull_request", normalized, f"ci:{run_id}:pr:{number}", config))
    return messages


def incoming_messages(event_name: str, event: dict[str, Any], delivery_id: str,
                      config: dict[str, Any], client: GitHubClient) -> list[dict[str, Any]]:
    """Receive authenticated transport data, enriching native review commands."""
    if not isinstance(delivery_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", delivery_id):
        raise GitHubEventError("invalid delivery identifier")
    if not isinstance(event, dict):
        raise GitHubEventError("event must be an object")
    clean = dict(event)
    clean.pop("_company_context", None)
    if event_name in {"issue_comment", "workflow_run"}:
        return event_messages(event_name, clean, config, client)
    return normalize_event(event_name, clean, delivery_id, config)
