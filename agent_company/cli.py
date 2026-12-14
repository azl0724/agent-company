"""Small, dependency-free operational CLI; mutations require explicit commands."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time

from .config import ConfigError, ROLES, load_config, read_json
from .model_policy import configured_profile
from .protocol import DELIVERY_TARGET_ROLES, ProtocolError, validate_message, validate_review
from .store import SQLiteStore, StoreError


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def parser():
    p = argparse.ArgumentParser(description="Agent Company — GitHub-native multi-agent handoffs")
    p.add_argument("--config", default="company.json", help="Operator-owned JSON configuration")
    commands = p.add_subparsers(dest="command", required=True)

    def command(name, help, *, db=False):
        child = commands.add_parser(name, help=help)
        child.add_argument("--config", default=argparse.SUPPRESS)
        if db:
            child.add_argument("--db", default=".state/company.sqlite3")
        return child

    command("validate", "Validate review and development model profiles; no model invocation")
    command("doctor", "Report local bridge configuration; no network probes")
    command("demo", "Exercise synthetic handoffs offline; no external agents")
    q = command("enqueue", "Add a trusted operator-created envelope", db=True)
    q.add_argument("--message", required=True)
    q = command("ingest", "Normalize a recorded GitHub webhook event", db=True)
    q.add_argument("--event", required=True)
    q.add_argument("--file", "--event-file", dest="file", required=True)
    q.add_argument("--delivery-id", required=True)
    q = command("status", "Show durable message delivery state", db=True)
    q = command("retry", "Requeue a blocked/dead delivery with no unresolved external dispatch", db=True)
    q.add_argument("--message-id", required=True)
    q = command("reconcile", "Record evidence for an unknown delivery; never dispatch", db=True)
    q.add_argument("--message-id", required=True)
    q.add_argument("--dispatch-id", required=True)
    q.add_argument("--evidence", required=True, help="Reference to receiver/operator reconciliation evidence")
    outcome = q.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--receipt", help="Recovered receiver JSON receipt")
    outcome.add_argument("--not-sent", action="store_true", help="Confirmed no external acceptance or side effect")
    q.add_argument("--prior-call-ended", action="store_true",
                   help="Attest no running old call or late acceptance remains; required with --not-sent")
    q = command("work", "Deliver queued envelopes to configured local/HTTP bridges", db=True)
    q.add_argument("--execute", action="store_true", help="Actually invoke configured bridges")
    q.add_argument("--loop", action="store_true", help="Stay running; requires --execute")
    q.add_argument("--poll-seconds", type=float, default=2)
    q = command("review-check", "Validate a review result against the current commit")
    q.add_argument("--message", required=True)
    q.add_argument("--head-sha", required=True)
    q = command("serve", "Receive signed GitHub webhooks and authenticated messages", db=True)
    q.add_argument("--host", default="127.0.0.1")
    q.add_argument("--port", type=int, default=8787)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    store = None
    try:
        config = load_config(args.config)
        base_dir = Path(args.config).resolve().parent
        if args.command == "validate":
            emit({"valid": True, "repository": config["repository"],
                  "review_profile": configured_profile(config, "astra_review"),
                  "codex_profile": configured_profile(config, "codex"),
                  "model_connections_verified": False})
            return 0
        if args.command == "doctor":
            bridges = {}
            for role, bridge in config["adapters"].items():
                kind = bridge["kind"]
                state = "unconfigured" if kind == "unconfigured" else "configured_not_verified"
                if kind == "command" and not shutil.which(bridge["argv"][0]):
                    state = "executable_not_on_path_or_absolute_path_missing"
                if kind == "http" and bridge.get("bearer_env") and not os.environ.get(bridge["bearer_env"]):
                    state = "credential_missing"
                bridges[role] = {"kind": kind, "state": state,
                                 "has_incoming_route": role in DELIVERY_TARGET_ROLES}
            ready = all(item["state"] == "configured_not_verified"
                        for item in bridges.values() if item["has_incoming_route"])
            emit({"repository": config["repository"], "bridges": bridges,
                  "model_connections_verified": False, "github_repository_creation_verified": False,
                  "note": "Configuration is not proof of provider authentication, a running Muse listener, or a real model task"})
            return 0 if ready else 3
        if args.command == "demo":
            from .demo import run_demo
            emit(run_demo(config["repository"]))
            return 0
        if args.command == "review-check":
            message = read_json(args.message)
            validate_review(message, args.head_sha, repository=config["repository"])
            emit({"contract_valid": True, "outcome": message["payload"]["outcome"],
                  "reviewed_sha": args.head_sha, "merged": False,
                  "note": "Checks a trusted bridge's reported model/mode/effort and commit; does not independently attest provider identity"})
            return 0
        if args.command == "serve":
            from .webhook import create_server
            if os.environ.get("AGENT_COMPANY_INGEST_TOKEN"):
                raise ConfigError("Use distinct AGENT_COMPANY_INGEST_TOKEN_<ROLE> credentials; the shared token is unsupported")
            tokens = {role: os.environ["AGENT_COMPANY_INGEST_TOKEN_" + role.upper()] for role in ROLES
                      if os.environ.get("AGENT_COMPANY_INGEST_TOKEN_" + role.upper())}
            server = create_server(config, args.db, os.environ.get("AGENT_COMPANY_WEBHOOK_SECRET", ""),
                                   ingest_tokens=tokens,
                                   host=args.host, port=args.port)
            emit({"state": "listening", "host": args.host, "port": server.server_port,
                  "note": "Run a separate worker; use an HTTPS reverse proxy for external webhook delivery"})
            try:
                server.serve_forever()
            finally:
                server.server_close()
            return 0
        store = SQLiteStore(args.db, repository=config["repository"])
        if args.command == "enqueue":
            message = validate_message(read_json(args.message), repository=config["repository"])
            added = store.put(message)
            emit({"message_id": message["message_id"], "queued": added, "duplicate": not added})
            return 0
        if args.command == "ingest":
            from .github_api import GitHubAPIError, GitHubClient, incoming_messages
            try:
                messages = incoming_messages(args.event, read_json(args.file), args.delivery_id, config,
                                             GitHubClient(config["repository"], os.environ.get("AGENT_COMPANY_GITHUB_TOKEN")))
            except GitHubAPIError as exc:
                raise ConfigError("GitHub metadata could not be verified; retry ingestion later") from exc
            messages = [validate_message(msg, repository=config["repository"]) for msg in messages]
            queued, conflicts = store.put_github_batch(messages)
            result = {"queued": queued, "matched": len(messages), "models_invoked": False}
            if conflicts:
                result.update(error="DuplicateMessageConflict", conflicts=conflicts)
            emit(result)
            return 2 if conflicts else 0
        if args.command == "status":
            emit({"repository": config["repository"], "messages": store.list_messages(),
                  "note": "delivered means acknowledged handoff, not finished product work"})
            return 0
        if args.command == "retry":
            store.requeue(args.message_id)
            emit({"message_id": args.message_id, "state": "queued"})
            return 0
        if args.command == "reconcile":
            result = store.reconcile(args.message_id, args.dispatch_id, evidence=args.evidence,
                                     receipt=read_json(args.receipt) if args.receipt else None,
                                     not_sent=args.not_sent, prior_call_ended=args.prior_call_ended)
            emit(result)
            return 3 if result["state"] == "blocked" and not args.not_sent else 0
        if args.command == "work":
            if args.loop and not args.execute:
                raise ConfigError("--loop requires --execute")
            if not 0.1 <= args.poll_seconds <= 60:
                raise ConfigError("--poll-seconds must be between 0.1 and 60")
            from .worker import work_once
            while True:
                result = work_once(store, config, execute=args.execute, base_dir=base_dir)
                if result.get("state") != "idle" or not args.loop:
                    emit(result)
                if not args.loop:
                    return 3 if result.get("state") in {"blocked", "delivery_failed"} else 0
                time.sleep(args.poll_seconds)
        return 0
    except (ConfigError, ProtocolError, StoreError, ValueError, OSError) as exc:
        emit({"error": type(exc).__name__, "message": str(exc)})
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if store is not None:
            store.close()
