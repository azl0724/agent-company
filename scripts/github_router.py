#!/usr/bin/env python3
"""Create durable GitHub handoff comments from authenticated Actions events.

The privileged job uses only default-branch code. It fetches PR metadata, never
PR code or workflow artifacts. Posting a message does not invoke Muse/dots or
constitute a completed review. External adapters consume this handoff later.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_company.github_events import (  # noqa: E402
    COMMANDS,
    GitHubEventError,
    MESSAGE_MARKER,
    normalize_event,
)
from agent_company.protocol import validate_message  # noqa: E402
from agent_company.config import load_config  # noqa: E402


# Re-export for existing operator scripts; implementation belongs to the package.
from agent_company.github_api import GitHubAPIError, GitHubClient, NoRedirect, event_messages  # noqa: E402


def message_comment(message: dict[str, Any]) -> str:
    identifier = message["message_id"]
    encoded = json.dumps(message, ensure_ascii=False, sort_keys=True, indent=2)
    return (
        f"{MESSAGE_MARKER}\n<!-- agent-company:id:{identifier} -->\n"
        "## Agent Company · 任务交接\n\n"
        "状态：**已记录，等待外部 Muse/dots 接入消费**。此评论仅是持久交接消息，"
        "不代表模型已被唤醒、任务已完成或审查已通过。\n\n"
        f"```json\n{encoded}\n```\n"
    )


def post_once(client: GitHubClient, message: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Best-effort GitHub dedup; consumers must also dedup on message_id.

    GitHub comments have no idempotency-key API. The workflow serializes a
    delivery's reruns; a crash after POST is recovered by this paginated read.
    Concurrent independent callers can still post the same message twice.
    """
    number = message["payload"]["issue_number"]
    marker = "<!-- agent-company:id:" + message["message_id"] + " -->"
    authors = {"github-actions[bot]", *config.get("trusted_github_actors", [])}
    for item in client.paginated(f"/issues/{number}/comments"):
        if (item.get("user") or {}).get("login") in authors and marker in str(item.get("body") or ""):
            return {"message_id": message["message_id"], "status": "already_recorded", "url": item.get("html_url")}
    response = client.request("POST", f"/issues/{number}/comments", {"body": message_comment(message)})
    return {"message_id": message["message_id"], "status": "recorded_waiting_for_adapter", "url": response.get("html_url")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="company.json")
    parser.add_argument("--event-path", default=os.environ.get("GITHUB_EVENT_PATH"))
    parser.add_argument("--event-name", default=os.environ.get("GITHUB_EVENT_NAME"))
    parser.add_argument("--dry-run", action="store_true", help="print messages without posting GitHub comments")
    args = parser.parse_args(argv)
    if not args.event_path or not args.event_name:
        parser.error("provide --event-path and --event-name or GitHub Actions environment")
    try:
        event_path = Path(args.event_path)
        if event_path.stat().st_size > 10 * 1024 * 1024:
            raise GitHubEventError("event exceeds 10 MiB")
        config = load_config(args.config)
        event = json.loads(event_path.read_text(encoding="utf-8"))
        if not isinstance(event, dict):
            raise GitHubEventError("event must be a JSON object")
        client = GitHubClient(config["repository"], os.environ.get("GITHUB_TOKEN"))
        messages = event_messages(args.event_name, event, config, client)
        messages = [validate_message(message, repository=config["repository"]) for message in messages]
        if args.dry_run:
            print(json.dumps({"dry_run": True, "messages": messages}, ensure_ascii=False, indent=2))
        else:
            outcomes = [post_once(client, message, config) for message in messages]
            print(json.dumps({"messages": outcomes}, ensure_ascii=False))
        return 0
    except (GitHubAPIError, ValueError, OSError, KeyError, TypeError) as exc:
        print(f"router: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
