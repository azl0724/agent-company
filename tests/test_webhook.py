import hashlib
import hmac
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from agent_company.config import load_config
from agent_company.store import SQLiteStore
from agent_company.webhook import create_server, verify_github_signature

ROOT = Path(__file__).resolve().parents[1]
SECRET = "test-only-webhook-secret-123456789"
TOKEN = "test-only-integration-token-123456"
CODEX_TOKEN = "test-only-codex-token-123456789012"


class MetadataClient:
    repository = "azl0724/agent-company"

    def __init__(self):
        self.calls = []
        self.pr_sha = "a" * 40
        self.base_sha = "b" * 40

    def request(self, method, suffix, data=None):
        self.calls.append((method, suffix))
        if suffix.startswith("/pulls/"):
            return {"state": "open", "base": {"repo": {"full_name": self.repository}},
                    "head": {"sha": self.pr_sha}}
        if suffix == "/commits/main":
            return {"sha": self.base_sha}
        raise AssertionError("unexpected metadata request")


class SignatureTests(unittest.TestCase):
    def test_github_official_test_vector_and_mutation(self):
        signature = "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"
        self.assertTrue(verify_github_signature(b"Hello, World!", signature, "It's a Secret to Everybody"))
        self.assertFalse(verify_github_signature(b"Hello, World?", signature, "It's a Secret to Everybody"))
        self.assertFalse(verify_github_signature(b"Hello, World!", None, SECRET))


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.temp.name) / "queue.sqlite3")
        self.config = load_config(ROOT / "company.json")
        self.client = MetadataClient()
        self.server = create_server(self.config, self.db, SECRET,
                                    ingest_tokens={"muse": TOKEN, "codex": CODEX_TOKEN},
                                    github_client=self.client, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def post(self, payload, path="/webhooks/github", *, signed=True, authorization=None, role=None):
        body = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json", "X-GitHub-Event": "issue_comment", "X-GitHub-Delivery": "delivery-1"}
        if signed:
            headers["X-Hub-Signature-256"] = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        if authorization:
            headers["Authorization"] = authorization
        if role:
            headers["X-Agent-Role"] = role
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            connection.request("POST", path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def event(self, actor="azl0724"):
        return {"action": "created", "repository": {"full_name": "azl0724/agent-company"},
                "sender": {"login": actor}, "issue": {"number": 1, "title": "Test task"},
                "comment": {"id": 1, "body": "/company develop", "user": {"login": actor}}}

    def messages(self):
        store = SQLiteStore(self.db)
        try:
            return store.list_messages()
        finally:
            store.close()

    def test_signed_command_is_durable_and_idempotent(self):
        code, first = self.post(self.event())
        self.assertEqual(code, 202)
        self.assertEqual(first["added"], 1)
        self.assertFalse(first["models_invoked"])
        code, second = self.post(self.event())
        self.assertEqual(second["duplicates"], 1)
        self.assertEqual(len(self.messages()), 1)

    def test_unsigned_and_foreign_events_do_not_enqueue(self):
        self.assertEqual(self.post(self.event(), signed=False)[0], 401)
        event = self.event()
        event["repository"]["full_name"] = "someone/else"
        self.assertEqual(self.post(event)[0], 400)
        self.assertEqual(self.messages(), [])

    def test_signature_does_not_authorize_a_random_commenter(self):
        code, result = self.post(self.event("random-contributor"))
        self.assertEqual(code, 202)
        self.assertEqual(result["added"], 0)

    def test_callback_needs_a_credential_bound_to_its_source_role(self):
        message = json.loads((ROOT / "examples/task-request.json").read_text())
        self.assertEqual(self.post(message, "/messages")[0], 401)
        self.assertEqual(self.post(message, "/messages", authorization="Bearer " + TOKEN)[0], 401)
        self.assertEqual(self.post(message, "/messages", authorization="Bearer " + CODEX_TOKEN, role="muse")[0], 401)
        self.assertEqual(self.post(message, "/messages", authorization="Bearer " + CODEX_TOKEN, role="codex")[0], 403)
        self.assertEqual(self.post(message, "/messages", authorization="Bearer " + TOKEN, role="muse")[0], 202)
        message["message_id"] = "invalid:muse:bypasses:dots"
        message["target_role"] = "codex"
        self.assertEqual(self.post(message, "/messages", authorization="Bearer " + TOKEN, role="muse")[0], 400)
        self.assertEqual(len(self.messages()), 1)

    def test_shared_role_credentials_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            create_server(self.config, self.db, SECRET, ingest_tokens={"cto": TOKEN, "codex": TOKEN}, port=0)

    def test_real_review_comment_fetches_current_pr_head(self):
        event = self.event()
        event["comment"]["body"] = "/company review"
        event["issue"]["pull_request"] = {"url": "https://api.github.com/repos/azl0724/agent-company/pulls/1"}
        event["_company_context"] = {"head_sha": "f" * 40}
        self.assertEqual(self.post(event)[0], 202)
        self.assertEqual(self.client.calls, [("GET", "/pulls/1")])
        self.client.pr_sha = "c" * 40
        code, replay = self.post(event)
        self.assertEqual(code, 202)
        self.assertEqual(replay["duplicates"], 1)
        self.assertEqual(len(self.messages()), 1)
        store = SQLiteStore(self.db)
        try:
            message = store.claim("test")["message"]
            self.assertEqual(message["payload"]["head_sha"], "a" * 40)
        finally:
            store.close()

    def test_architecture_issue_fetches_default_branch_design_version(self):
        event = self.event()
        event["repository"]["default_branch"] = "main"
        event["comment"]["body"] = "/company architecture"
        self.assertEqual(self.post(event)[0], 202)
        self.assertEqual(self.client.calls, [("GET", "/commits/main")])
        self.client.base_sha = "c" * 40
        code, replay = self.post(event)
        self.assertEqual(code, 202)
        self.assertEqual(replay["duplicates"], 1)
        store = SQLiteStore(self.db)
        try:
            message = store.claim("test")["message"]
            self.assertEqual(message["payload"]["head_sha"], "b" * 40)
        finally:
            store.close()

    def test_unauthorized_review_does_not_query_github(self):
        event = self.event("stranger")
        event["comment"]["body"] = "/company review"
        event["issue"]["pull_request"] = {"url": "ignored"}
        self.assertEqual(self.post(event)[0], 202)
        self.assertEqual(self.client.calls, [])

    def test_unknown_route_is_rejected(self):
        self.assertEqual(self.post(self.event(), "/run-shell")[0], 404)


if __name__ == "__main__":
    unittest.main()
