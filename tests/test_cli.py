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
        profiles = json.loads(validation.stdout)
        self.assertFalse(profiles["model_connections_verified"])
        self.assertEqual(profiles["review_profile"], {"model": "gpt-6.3-astra", "reasoning_mode": "persistent"})
        self.assertEqual(profiles["codex_profile"], {
            "model": "gpt-6.3-astra", "reasoning_mode": "standard", "reasoning_effort": "medium"})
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

    def test_doctor_checks_delivery_targets_without_requiring_a_ceo_bridge(self):
        default = self.run_cli("doctor")
        self.assertEqual(default.returncode, 3, default.stderr)
        config = json.loads((ROOT / "company.json").read_text())
        targets = {"cto", "muse", "dots", "astra_review", "codex", "deepseek"}
        command = {"kind": "command", "argv": [sys.executable]}
        for role in targets:
            config["adapters"][role] = command.copy()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "company.json"
            path.write_text(json.dumps(config))
            ready = self.run_cli("doctor", "--config", str(path))
            self.assertEqual(ready.returncode, 0, ready.stderr)
            result = json.loads(ready.stdout)
            self.assertEqual(result["bridges"]["ceo"]["state"], "unconfigured")
            self.assertFalse(result["bridges"]["ceo"]["has_incoming_route"])
            self.assertEqual({role for role, bridge in result["bridges"].items()
                              if bridge["has_incoming_route"]}, targets)
            self.assertFalse(result["model_connections_verified"])
            for role in sorted(targets):
                with self.subTest(unconfigured_target=role):
                    config["adapters"][role] = {"kind": "unconfigured"}
                    path.write_text(json.dumps(config))
                    missing = self.run_cli("doctor", "--config", str(path))
                    self.assertEqual(missing.returncode, 3, missing.stderr)
                    self.assertEqual(json.loads(missing.stdout)["bridges"][role]["state"], "unconfigured")
                    config["adapters"][role] = command.copy()
            config["adapters"]["codex"] = {"kind": "command", "argv": [str(Path(tmp) / "missing-cli")]}
            path.write_text(json.dumps(config))
            unavailable = self.run_cli("doctor", "--config", str(path))
            self.assertEqual(unavailable.returncode, 3, unavailable.stderr)
            self.assertEqual(json.loads(unavailable.stdout)["bridges"]["codex"]["state"],
                             "executable_not_on_path_or_absolute_path_missing")

    def test_missing_config_is_readable_failure(self):
        result = self.run_cli("validate", "--config", "missing-test-only.json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stdout))


if __name__ == "__main__":
    unittest.main()
