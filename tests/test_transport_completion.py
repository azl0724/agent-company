"""Transport framing regressions: parseable JSON alone is not a full receipt."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from agent_company.config import load_config
from agent_company.model_policy import profile_for
from agent_company.store import SQLiteStore, StoreError
from agent_company.worker import work_once


ROOT = Path(__file__).resolve().parents[1]
REPO = "azl0724/agent-company"


def message():
    return {"schema_version": 1, "message_id": "transport:complete:1", "repository": REPO,
            "correlation_id": "transport:issue:1", "kind": "task.request",
            "source_role": "dots", "target_role": "codex", "payload": profile_for("codex")}


def receipt():
    return {"message_id": message()["message_id"], "status": "accepted",
            "external_id": "synthetic-original-task", **profile_for("codex")}


class ReadSequence:
    """Inject a pipe read error after a valid-looking but incomplete prefix."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.closed = False

    def read(self, amount):
        value = self.steps.pop(0) if self.steps else b""
        if isinstance(value, Exception):
            raise value
        return value

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self, stdout, stderr, returncode):
        self.stdout, self.stderr = stdout, stderr
        self.stdin = io.BytesIO()
        self.returncode = returncode
        self.pid = 123456789  # _terminate is mocked; this is never signalled.

    def wait(self, timeout=None):
        return self.returncode


class CommandCompletionTests(unittest.TestCase):
    def run_bridge(self, stdout, stderr=None, code=0, *, expected_receipt=None,
                   expected_state="blocked"):
        process = FakeProcess(stdout, stderr or ReadSequence(b""), code)
        config = load_config(ROOT / "company.json")
        config["adapters"]["codex"] = {"kind": "command", "argv": ["synthetic-bridge"]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.sqlite3"
            with SQLiteStore(path, repository=REPO, clock=lambda: 1000) as store:
                store.put(message())
                with patch("agent_company.adapters.subprocess.Popen", return_value=process) as launch:
                    with patch("agent_company.adapters._terminate"):
                        result = work_once(store, config, execute=True)
                self.assertEqual(launch.call_count, 1)
                self.assertEqual(result["state"], expected_state)
                row, = store.list_messages()
                self.assertTrue(row["dispatch_id"])
                stored = dict(row["receipt"]) if row["receipt"] is not None else None
                if stored is not None:
                    stored.pop("lease_token", None)
                self.assertEqual(stored, expected_receipt)
            with SQLiteStore(path, repository=REPO, clock=lambda: 2000) as store:
                with patch("agent_company.adapters.subprocess.Popen") as again:
                    self.assertEqual(work_once(store, config, execute=True)["state"], "idle")
                    again.assert_not_called()
                with self.assertRaises(StoreError):
                    store.requeue(message()["message_id"])

    def test_stdout_read_error_never_accepts_json_prefix(self):
        body = json.dumps(receipt()).encode()
        for code in (0, 7):
            with self.subTest(exit_code=code):
                self.run_bridge(ReadSequence(body, OSError("synthetic read failure"), b"invalid tail"), code=code)

    def test_complete_stdout_with_trailing_invalid_data_is_rejected(self):
        self.run_bridge(ReadSequence(json.dumps(receipt()).encode(), b"invalid tail", b""))

    def test_complete_stdout_and_real_eof_accept(self):
        self.run_bridge(ReadSequence(json.dumps(receipt()).encode(), b""),
                        expected_state="delivered", expected_receipt=receipt())

    def test_stderr_read_error_preserves_only_complete_stdout_receipt(self):
        self.run_bridge(ReadSequence(json.dumps(receipt()).encode(), b""),
                        stderr=ReadSequence(OSError("synthetic stderr failure")),
                        expected_receipt=receipt())


@contextmanager
def receiver(body, *, status=200, length_delta=0, chunked=None):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_POST(self):
            incoming = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((incoming["message_id"], self.headers["Idempotency-Key"]))
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Connection", "close")
            if chunked is None:
                self.send_header("Content-Length", str(len(body) + length_delta))
                wire = body
            else:
                self.send_header("Transfer-Encoding", "chunked")
                wire = f"{len(body):x}\r\n".encode() + body + b"\r\n"
                if chunked == "complete":
                    wire += b"0\r\n\r\n"
                elif chunked == "missing-trailer-end":
                    wire += b"0\r\n"
                elif chunked == "unterminated-trailer":
                    wire += b"0\r\nX-Trace: synthetic\r\n"
                elif chunked == "complete-trailer":
                    wire += b"0\r\nX-Trace: synthetic\r\n\r\n"
                if isinstance(chunked, bytes):
                    wire = chunked
            self.end_headers()
            self.wfile.write(wire)
            self.wfile.flush()
            self.close_connection = True

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/receiver", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


class HTTPCompletionTests(unittest.TestCase):
    def cli(self, config, database, *args):
        return subprocess.run([sys.executable, "-m", "agent_company", *args,
                               "--config", str(config), "--db", str(database)],
                              cwd=ROOT, capture_output=True, text=True, timeout=10)

    def check_response(self, body, *, expected_receipt=None, expected_exit=3, **options):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            database = path / "queue.sqlite3"
            config_file = path / "company.json"
            with SQLiteStore(database, repository=REPO) as store:
                store.put(message())
            with receiver(body, **options) as (url, calls):
                config = load_config(ROOT / "company.json")
                config["adapters"]["codex"] = {"kind": "http", "url": url, "timeout_seconds": 2}
                config_file.write_text(json.dumps(config))
                result = self.cli(config_file, database, "work", "--execute")
                self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["state"], "delivered" if expected_exit == 0 else "blocked")
                self.assertNotIn("DO_NOT_PRINT_PROVIDER_BODY", result.stdout + result.stderr)
                with SQLiteStore(database, repository=REPO) as store:
                    row, = store.list_messages()
                    self.assertTrue(row["dispatch_id"])
                    stored = dict(row["receipt"]) if row["receipt"] is not None else None
                    if stored is not None:
                        stored.pop("lease_token", None)
                    self.assertEqual(stored, expected_receipt)
                later = self.cli(config_file, database, "work", "--execute")
                self.assertEqual(later.returncode, 0, later.stdout + later.stderr)
                self.assertEqual(json.loads(later.stdout)["state"], "idle")
                retry = self.cli(config_file, database, "retry", "--message-id", message()["message_id"])
                self.assertNotEqual(retry.returncode, 0)
                self.assertEqual(calls, [(message()["message_id"], message()["message_id"])])

    def test_complete_content_length_accepts(self):
        self.check_response(json.dumps(receipt()).encode(), expected_exit=0, expected_receipt=receipt())

    def test_short_content_length_rejects_even_parseable_json(self):
        self.check_response(json.dumps(receipt()).encode(), length_delta=1)

    def test_truncated_json_with_accurate_length_is_not_accepted(self):
        self.check_response(json.dumps(receipt()).encode()[:-1])

    def test_complete_chunked_body_accepts(self):
        self.check_response(json.dumps(receipt()).encode(), chunked="complete",
                            expected_exit=0, expected_receipt=receipt())

    def test_missing_chunk_terminator_rejects_parseable_json(self):
        self.check_response(json.dumps(receipt()).encode(), chunked="missing-terminator")

    def test_trailer_section_requires_final_empty_line(self):
        for status in (200, 503):
            for ending in ("missing-trailer-end", "unterminated-trailer"):
                with self.subTest(status=status, ending=ending):
                    self.check_response(json.dumps(receipt()).encode(), status=status, chunked=ending)

    def test_complete_trailer_section_keeps_status_semantics(self):
        for status in (200, 503):
            with self.subTest(status=status):
                self.check_response(json.dumps(receipt()).encode(), status=status,
                                    chunked="complete-trailer", expected_receipt=receipt(),
                                    expected_exit=0 if status == 200 else 3)

    def test_complete_503_receipt_is_retained_but_not_success(self):
        body = json.dumps({**receipt(), "provider_debug": "DO_NOT_PRINT_PROVIDER_BODY"}).encode()
        self.check_response(body, status=503, expected_receipt=receipt())

    def test_short_503_receipt_is_not_retained(self):
        self.check_response(json.dumps(receipt()).encode(), status=503, length_delta=1)

    def test_503_receipt_for_another_message_is_not_retained(self):
        self.check_response(json.dumps({**receipt(), "message_id": "other-message"}).encode(), status=503)


if __name__ == "__main__":
    unittest.main()
