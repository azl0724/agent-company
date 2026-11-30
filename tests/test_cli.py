import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "agent_company", *args], cwd=ROOT,
                              capture_output=True, text=True, timeout=10)

    def test_validate_and_offline_demo_are_honest_about_connections(self):
        validation = self.run_cli("validate", "--config", "company.json")
        self.assertEqual(validation.returncode, 0, validation.stderr)
        self.assertFalse(json.loads(validation.stdout)["model_connections_verified"])
        demo = self.run_cli("demo")
        self.assertEqual(demo.returncode, 0, demo.stderr)
        result = json.loads(demo.stdout)
        hops = result["transport_hops"]
        self.assertEqual(result["messages_delivered"], len(hops))
        self.assertEqual([(hop["source_role"], hop["target_role"]) for hop in hops
                          if hop["kind"] == "review.result"],
                         [("astra_review", "dots"), ("dots", "muse"), ("muse", "cto")])
        self.assertEqual([(hop["source_role"], hop["target_role"]) for hop in hops
                          if hop["kind"] == "task.request"],
                         [("cto", "muse"), ("muse", "dots"), ("dots", "codex"), ("codex", "deepseek")])
        self.assertTrue(result["duplicate_rejected"])
        self.assertFalse(result["external_models_invoked"])

    def test_unconfigured_delivery_is_blocked_with_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "queue.sqlite3")
            queued = self.run_cli("enqueue", "--message", "examples/task-request.json", "--db", db)
            self.assertEqual(queued.returncode, 0, queued.stderr)
            blocked = self.run_cli("work", "--db", db, "--execute")
            self.assertEqual(blocked.returncode, 3, blocked.stderr)
            self.assertEqual(json.loads(blocked.stdout)["state"], "blocked")
            status = self.run_cli("status", "--db", db)
            self.assertEqual(json.loads(status.stdout)["messages"][0]["state"], "blocked")

    def test_loop_cannot_accidentally_execute(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_cli("work", "--loop", "--db", str(Path(tmp) / "queue.sqlite3"))
            self.assertEqual(result.returncode, 2)

    def test_missing_config_is_readable_failure(self):
        result = self.run_cli("validate", "--config", "missing-test-only.json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stdout))


if __name__ == "__main__":
    unittest.main()
