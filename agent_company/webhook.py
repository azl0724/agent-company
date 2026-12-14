"""GitHub HMAC ingress and token-authenticated bridge callbacks.

The built-in HTTP server is a local development/integration endpoint. Production
operators put it behind an HTTPS reverse proxy and supervise both server and worker.
"""

from __future__ import annotations

import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re

from .config import MAX_JSON_BYTES, ROLES
from .protocol import ProtocolError, validate_message
from .store import SQLiteStore, StoreError


def verify_github_signature(body: bytes, signature: str | None, secret: str) -> bool:
    if not secret or not signature or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def create_server(config: dict, db_path: str, webhook_secret: str, *,
                  ingest_tokens: dict[str, str] | None = None, github_client=None,
                  host: str = "127.0.0.1", port: int = 8787):
    if not isinstance(webhook_secret, str) or len(webhook_secret) < 24:
        raise ValueError("AGENT_COMPANY_WEBHOOK_SECRET must contain at least 24 characters")
    role_tokens = dict(ingest_tokens or {})
    if any(role not in ROLES or not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{24,256}", token)
           for role, token in role_tokens.items()):
        raise ValueError("Role ingress tokens must be 24–256 ASCII letters, digits, underscores or hyphens")
    if len(set(role_tokens.values())) != len(role_tokens) or webhook_secret in role_tokens.values():
        raise ValueError("Each source role and GitHub webhook must have a distinct credential")
    from .github_api import GitHubAPIError, GitHubClient, incoming_messages
    github_client = github_client or GitHubClient(config["repository"], os.environ.get("AGENT_COMPANY_GITHUB_TOKEN"))
    # Initialize once before accepting concurrent requests.
    initial = SQLiteStore(db_path, repository=config["repository"])
    initial.close()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            # Do not log incoming payloads, credentials, URLs, or provider output.
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def reply(self, code, value):
            encoded = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            if self.path != "/healthz":
                return self.reply(404, {"error": "not_found"})
            return self.reply(200, {"status": "listening", "model_connections_verified": False,
                                    "note": "Health checks do not verify model connections"})

        def do_POST(self):
            if self.path not in {"/webhooks/github", "/messages"}:
                return self.reply(404, {"error": "not_found"})
            if self.headers.get("Transfer-Encoding"):
                return self.reply(400, {"error": "content_length_required"})
            try:
                length = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                return self.reply(400, {"error": "invalid_content_length"})
            if not 0 <= length <= MAX_JSON_BYTES:
                return self.reply(413, {"error": "body_too_large_or_length_missing"})
            body = self.rfile.read(length)
            if len(body) != length:
                return self.reply(400, {"error": "incomplete_body"})
            if self.path == "/webhooks/github":
                if not verify_github_signature(body, self.headers.get("X-Hub-Signature-256"), webhook_secret):
                    return self.reply(401, {"error": "invalid_signature"})
            else:
                source_role = self.headers.get("X-Agent-Role", "")
                role_token = role_tokens.get(source_role)
                expected = ("Bearer " + role_token).encode("utf-8") if role_token else b""
                supplied = self.headers.get("Authorization", "").encode("utf-8")
                if not expected or not hmac.compare_digest(expected, supplied):
                    return self.reply(401, {"error": "invalid_bridge_token"})
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise ValueError("Expected JSON object")
                if self.path == "/webhooks/github":
                    event = self.headers.get("X-GitHub-Event", "")
                    delivery = self.headers.get("X-GitHub-Delivery", "")
                    if event == "ping":
                        return self.reply(200, {"status": "pong"})
                    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", delivery):
                        raise ValueError("Missing or invalid delivery identifier")
                    messages = incoming_messages(event, payload, delivery, config, github_client)
                else:
                    if payload.get("source_role") != source_role:
                        return self.reply(403, {"error": "source_role_does_not_match_credential"})
                    messages = [payload]
                # Validate the entire batch before changing the database.
                messages = [validate_message(message, repository=config["repository"]) for message in messages]
                store = SQLiteStore(db_path, repository=config["repository"])
                try:
                    if self.path == "/webhooks/github":
                        added, conflicts = store.put_github_batch(messages)
                        if conflicts:
                            return self.reply(400, {"error": "DuplicateMessageConflict", "conflicts": conflicts,
                                                    "added": added, "models_invoked": False})
                    else:
                        added = int(store.put(messages[0]))
                finally:
                    store.close()
                return self.reply(202, {"status": "queued", "added": added,
                                        "duplicates": len(messages) - added, "models_invoked": False})
            except GitHubAPIError:
                return self.reply(503, {"error": "github_metadata_unavailable", "retryable": True})
            except (ValueError, KeyError, TypeError, RecursionError, ProtocolError, StoreError):
                return self.reply(400, {"error": "invalid_event_or_protocol"})

    return ThreadingHTTPServer((host, port), Handler)
