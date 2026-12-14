import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent_company.adapters import AdapterError, AdapterUnavailable, deliver, validate_receipt
from agent_company.config import ConfigError, load_config, validate_config
from agent_company.model_policy import profile_for
from agent_company.store import SQLiteStore
from agent_company.worker import work_once

ROOT = Path(__file__).resolve().parents[1]


def task():
    return {"schema_version": 1, "message_id": "test:bridge:1", "repository": "azl0724/agent-company",
            "correlation_id": "test:issue:1", "kind": "task.request", "source_role": "dots",
            "target_role": "codex", "payload": {"objective": "literal $(touch should-not-exist); test", **profile_for("codex")}}


class AdapterTests(unittest.TestCase):
    def test_policy_pins_each_role_and_separates_mode_from_effort(self):
        config = load_config(ROOT / "company.json")
        for key, value in [("review_model", "gpt-6.2-astra"), ("review_reasoning_mode", "standard"),
                           ("review_reasoning_effort", "max"), ("review_reasoning_effort", "persistent"),
                           ("codex_model", "gpt-6.2-astra"), ("codex_reasoning_mode", "persistent"),
                           ("codex_reasoning_effort", "high")]:
            changed = copy.deepcopy(config)
            changed[key] = value
            with self.assertRaises(ConfigError):
                validate_config(changed)

    def test_remote_http_requires_https_and_named_credential(self):
        config = load_config(ROOT / "company.json")
        for url in ["http://example.com/bridge", "https://user:password@example.com/bridge", "https://example.com/bridge"]:
            config["adapters"]["dots"] = {"kind": "http", "url": url}
            with self.assertRaises(ConfigError):
                validate_config(config)

    def test_http_bridge_rejects_reserved_credentials_before_reading_or_sending(self):
        for name in ("AGENT_COMPANY_INGEST_TOKEN_ASTRA_REVIEW", "AGENT_COMPANY_WEBHOOK_SECRET",
                     "AGENT_COMPANY_INGEST_TOKEN"):
            adapter = {"kind": "http", "url": "https://example.invalid/bridge", "bearer_env": name}
            config = load_config(ROOT / "company.json")
            config["adapters"]["codex"] = adapter
            with self.subTest(name=name), self.assertRaises(ConfigError):
                validate_config(config)
            with patch("agent_company.adapters._run_process") as transport:
                with self.assertRaisesRegex(AdapterError, "credential|secret"):
                    deliver(task(), adapter)
                transport.assert_not_called()
        config["adapters"]["codex"] = {"kind": "http", "url": "https://example.invalid/bridge",
                                        "bearer_env": "AGENT_COMPANY_INGEST_TOKEN_CODEX"}
        validate_config(config)

    def test_command_receives_json_stdin_and_cannot_interpolate_payload(self):
        code = "import json,sys; m=json.load(sys.stdin); print(json.dumps({'message_id':m['message_id'],'status':'accepted','external_id':m['payload']['objective'],**m['payload']}))"
        with tempfile.TemporaryDirectory() as tmp:
            receipt = deliver(task(), {"kind": "command", "argv": [sys.executable, "-c", code]}, tmp)
            self.assertEqual(receipt["external_id"], task()["payload"]["objective"])
            self.assertFalse((Path(tmp) / "should-not-exist").exists())

    def test_provider_error_output_is_not_reflected(self):
        with self.assertRaises(AdapterError) as error:
            deliver(task(), {"kind": "command", "argv": [sys.executable, "-c", "import sys; sys.stderr.write('SECRET-value'); sys.exit(7)"]})
        self.assertNotIn("SECRET", str(error.exception))

    def test_bridge_response_is_bounded(self):
        with self.assertRaisesRegex(AdapterError, "output limit"):
            deliver(task(), {"kind": "command", "argv": [sys.executable, "-c", "print('x' * 1100000)"]})

    def test_bridge_timeout_is_failure(self):
        with self.assertRaisesRegex(AdapterError, "timeout"):
            deliver(task(), {"kind": "command", "argv": [sys.executable, "-c", "import time; time.sleep(2)"], "timeout_seconds": 0.05})

    def test_unconfigured_is_not_simulated_success(self):
        with self.assertRaises(AdapterUnavailable):
            deliver(task(), {"kind": "unconfigured"})

    def test_response_must_match_request(self):
        with self.assertRaises(AdapterError):
            validate_receipt(task(), {"message_id": "another-message", "status": "completed", "external_id": "thread-1"})

    def test_malformed_receipt_is_a_delivery_error(self):
        for status in ([], {}, None, 7):
            with self.subTest(status=status), self.assertRaises(AdapterError):
                validate_receipt(task(), {"message_id": task()["message_id"], "status": status,
                                          "external_id": "thread-1"})
        for extra in ({"model": []}, {"reasoning_effort": "x" * 200}, {"extra": float("nan")},
                      {"extra": "x" * 65537}):
            with self.subTest(extra=list(extra)), self.assertRaises(AdapterError):
                validate_receipt(task(), {"message_id": task()["message_id"], "status": "accepted",
                                          "external_id": "thread-1", **extra})

    def test_command_only_inherits_explicit_own_credentials(self):
        code = ("import json,os,sys; m=json.load(sys.stdin); "
                "print(json.dumps({'message_id':m['message_id'],'status':'accepted',"
                "'external_id':json.dumps({k:os.environ.get(k) for k in "
                "['AGENT_COMPANY_INGEST_TOKEN_CODEX','AGENT_COMPANY_INGEST_TOKEN_CTO','AGENT_COMPANY_WEBHOOK_SECRET','UNRELATED_SECRET']}),**m['payload']}))")
        environment = {"AGENT_COMPANY_INGEST_TOKEN_CODEX": "own-test-secret",
                       "AGENT_COMPANY_INGEST_TOKEN_CTO": "other-test-secret",
                       "AGENT_COMPANY_WEBHOOK_SECRET": "webhook-test-secret", "UNRELATED_SECRET": "private-test"}
        with patch.dict(os.environ, environment):
            receipt = deliver(task(), {"kind": "command", "argv": [sys.executable, "-c", code],
                                      "env_allowlist": ["AGENT_COMPANY_INGEST_TOKEN_CODEX"]})
        actual = json.loads(receipt["external_id"])
        self.assertEqual(actual["AGENT_COMPANY_INGEST_TOKEN_CODEX"], "own-test-secret")
        self.assertTrue(all(value is None for key, value in actual.items() if key != "AGENT_COMPANY_INGEST_TOKEN_CODEX"))
        config = load_config(ROOT / "company.json")
        config["adapters"]["codex"] = {"kind": "command", "argv": [sys.executable],
                                        "env_allowlist": ["AGENT_COMPANY_INGEST_TOKEN_CTO"]}
        with self.assertRaises(ConfigError):
            validate_config(config)

    def test_http_has_a_total_deadline_even_when_bytes_keep_arriving(self):
        class SlowHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Length", "200")
                self.end_headers()
                try:
                    for _ in range(200):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        time.sleep(0.03)
                except OSError:
                    pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        started = time.monotonic()
        try:
            with self.assertRaisesRegex(AdapterError, "timeout"):
                deliver(task(), {"kind": "http", "url": f"http://127.0.0.1:{server.server_port}/",
                                 "timeout_seconds": 0.25})
            self.assertLess(time.monotonic() - started, 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_http_passes_only_configured_auth_and_does_not_follow_redirects(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, self.headers.get("Authorization"), self.headers.get("Idempotency-Key")))
                if self.path == "/redirect":
                    self.send_response(307)
                    self.send_header("Location", "/should-not-be-called")
                    self.end_headers()
                    return
                body = json.dumps({"message_id": message["message_id"], "status": "accepted",
                                   "external_id": "http-test", **profile_for("codex")}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            adapter = {"kind": "http", "url": f"http://127.0.0.1:{server.server_port}/bridge",
                       "bearer_env": "TEST_BRIDGE_TOKEN", "timeout_seconds": 3}
            with patch.dict(os.environ, {"TEST_BRIDGE_TOKEN": "synthetic-token"}):
                self.assertEqual(deliver(task(), adapter)["external_id"], "http-test")
                adapter["url"] = f"http://127.0.0.1:{server.server_port}/redirect"
                with self.assertRaises(AdapterError):
                    deliver(task(), adapter)
            self.assertEqual([row[0] for row in requests], ["/bridge", "/redirect"])
            self.assertTrue(all(row[1:] == ("Bearer synthetic-token", task()["message_id"]) for row in requests))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_invalid_receipt_does_not_stop_the_next_queued_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(Path(tmp) / "queue.sqlite3")
            try:
                first = task()
                second = {**task(), "message_id": "test:bridge:2"}
                store.put(first)
                store.put(second)
                config = load_config(ROOT / "company.json")
                config["adapters"]["codex"] = {"kind": "command", "argv": [sys.executable, "-c",
                    "import json,sys; m=json.load(sys.stdin); print(json.dumps({'message_id':m['message_id'],'status':[],'external_id':'bad'}))"]}
                self.assertEqual(work_once(store, config, execute=True)["state"], "delivery_failed")
                config["adapters"]["codex"] = {"kind": "command", "argv": [sys.executable, str(ROOT / "examples/bridge_receipt.py")]}
                result = work_once(store, config, execute=True)
                self.assertEqual(result["message_id"], second["message_id"])
                self.assertEqual(result["state"], "delivered")
            finally:
                store.close()

    def test_old_route_is_blocked_without_rewriting_or_stalling_other_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.sqlite3"
            legacy = {**task(), "message_id": "legacy:cto:dots", "source_role": "cto", "target_role": "dots"}
            body = json.dumps(legacy, sort_keys=True)
            digest = hashlib.sha256(body.encode()).hexdigest()
            with SQLiteStore(path, clock=lambda: 1000.0) as store:
                # This was valid under the previous route policy. Seed the old
                # persisted format directly so today's enqueue cannot bless it.
                store.conn.execute(
                    "INSERT INTO messages(message_id,body,digest,state,available_at,created_at,updated_at) VALUES(?,?,?,'queued',?,?,?)",
                    (legacy["message_id"], body, digest, 999.0, 999.0, 999.0),
                )
                store.put(task())
            with SQLiteStore(path, clock=lambda: 1000.0) as store:
                config = load_config(ROOT / "company.json")
                with patch("agent_company.worker.deliver") as bridge:
                    blocked = work_once(store, config, execute=True)
                    bridge.assert_not_called()
                self.assertEqual(blocked["message_id"], legacy["message_id"])
                self.assertEqual(blocked["state"], "blocked")
                self.assertIn("current protocol", blocked["reason"])
                saved = store.conn.execute(
                    "SELECT body,digest,state,lease_token,lease_until FROM messages WHERE message_id=?",
                    (legacy["message_id"],),
                ).fetchone()
                self.assertEqual((saved["body"], saved["digest"]), (body, digest))
                self.assertEqual(saved["state"], "blocked")
                self.assertIsNone(saved["lease_token"])
                self.assertIsNone(saved["lease_until"])
                config["adapters"]["codex"] = {
                    "kind": "command", "argv": [sys.executable, str(ROOT / "examples/bridge_receipt.py")],
                }
                next_result = work_once(store, config, execute=True)
                self.assertEqual(next_result["message_id"], task()["message_id"])
                self.assertEqual(next_result["state"], "delivered")

    def test_astra_cannot_silently_downgrade(self):
        message = task()
        message.update(kind="review.request", target_role="astra_review",
                       payload={"head_sha": "a" * 40, "review_type": "code", **profile_for("astra_review")})
        receipt = {"message_id": message["message_id"], "status": "accepted", "external_id": "thread-1",
                   **profile_for("astra_review"), "reasoning_effort": "max"}
        with self.assertRaises(AdapterError):
            validate_receipt(message, receipt)
        del receipt["reasoning_effort"]
        self.assertEqual(validate_receipt(message, receipt)["status"], "accepted")

    def test_dry_run_does_not_claim_and_unconfigured_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(Path(tmp) / "queue.sqlite3")
            try:
                store.put(task())
                config = load_config(ROOT / "company.json")
                self.assertFalse(work_once(store, config)["executed"])
                self.assertEqual(store.list_messages()[0]["attempts"], 0)
                result = work_once(store, config, execute=True)
                self.assertEqual(result["state"], "blocked")
                self.assertEqual(store.list_messages()[0]["state"], "blocked")
                self.assertEqual(work_once(store, config, execute=True)["state"], "idle")
            finally:
                store.close()

    def test_accepted_delivery_does_not_complete_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(Path(tmp) / "queue.sqlite3")
            try:
                store.put(task())
                config = load_config(ROOT / "company.json")
                config["adapters"]["codex"] = {"kind": "command", "argv": [sys.executable, str(ROOT / "examples/bridge_receipt.py")]}
                result = work_once(store, config, execute=True, base_dir=ROOT)
                self.assertEqual(result["state"], "delivered")
                self.assertFalse(result["task_completed"])
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
