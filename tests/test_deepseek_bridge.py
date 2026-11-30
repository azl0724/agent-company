"""Offline contract tests. The subprocess fixture is explicitly NOT DeepSeek."""

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from agent_company.adapters import validate_receipt
try:
    from agent_company import deepseek_bridge as bridge
except ImportError:
    import deepseek_bridge as bridge


MESSAGE = {
    "schema_version": 1, "message_id": "cognitive:deepseek/001", "repository": "example/agent-company",
    "correlation_id": "cognitive-test-001", "kind": "task.request", "source_role": "codex",
    "target_role": "deepseek", "payload": {"requested_role": "deepseek", "task": "Identify your role and reading entry.",
                                          "base_sha": "a" * 40},
}


def success_events(workspace, session="synthetic-session-1", text="Synthetic deputy report."):
    return [{"type": "session", "sessionId": session, "cwd": str(workspace)},
            {"type": "final", "sessionId": session, "reason": {"kind": "completed"}, "text": text}]


def encode(events):
    return ("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n").encode()


class NativeStreamContractTests(unittest.TestCase):
    def test_complete_native_result_requires_both_exit_zero_and_terminal_reason(self):
        cwd = Path("/synthetic")
        good = success_events(cwd)
        self.assertEqual(bridge.parse_run(encode(good), 0, cwd)[0], "synthetic-session-1")
        for code, changed in [(1, good), (0, good[:1]), (0, good + [{"type": "text", "text": "late"}])]:
            with self.subTest(code=code, changed=changed), self.assertRaises(bridge.BridgeError):
                bridge.parse_run(encode(changed), code, cwd)
        failed = success_events(cwd)
        failed[-1]["reason"] = {"kind": "error", "error": {"code": "MISSING_CREDENTIAL"}}
        with self.assertRaises(bridge.BridgeError):
            bridge.parse_run(encode(failed), 0, cwd)

    def test_rejects_cross_session_truncated_and_empty_reports(self):
        cwd = Path("/synthetic")
        for mutation in ({"sessionId": "different"}, {"truncated": True}, {"text": ""}):
            events = success_events(cwd)
            events[-1].update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(bridge.BridgeError):
                bridge.parse_run(encode(events), 0, cwd)
        with self.assertRaisesRegex(bridge.BridgeError, "WORKSPACE_MISMATCH"):
            bridge.parse_run(encode(success_events(Path("/other"))), 0, cwd)

    def test_driver_and_malformed_json_never_become_receipts(self):
        with self.assertRaisesRegex(bridge.BridgeError, "NATIVE_DRIVER_ERROR"):
            bridge.parse_run(encode([{"type": "error", "message": "synthetic usage failure"}]), 1, Path("/synthetic"))
        for raw in (b'{"type": "final"', b'not-json\n', b'[]\n'):
            with self.subTest(raw=raw), self.assertRaises(bridge.BridgeError):
                bridge.parse_run(raw, 0, Path("/synthetic"))

    def test_unicode_line_separators_inside_json_strings_are_not_ndjson_delimiters(self):
        answer = "One\u2028two\u0085three"
        self.assertEqual(bridge.parse_run(encode(success_events(Path("/synthetic"), text=answer)), 0,
                                         Path("/synthetic"))[1], answer)


FAKE_DSH = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
root = Path(__file__).parent
if sys.argv[1:] == ['--version']:
    with (root/'versions.txt').open('a') as f: f.write('queried\n')
    if (root/'mode.txt').read_text() == 'version-oversize':
        sys.stdout.write('x' * 20000)
        raise SystemExit(0)
    print('0.2.2-rc.5')
    raise SystemExit(0)
with (root/'calls.txt').open('a') as f: f.write('called\n')
(root/'seen-argv.json').write_text(json.dumps(sys.argv[1:]))
(root/'seen-env-names.json').write_text(json.dumps(sorted(os.environ)))
mode = (root/'mode.txt').read_text()
sys.stdin.read()
if mode == 'stubborn-child':
    import subprocess
    child = subprocess.Popen([sys.executable, '-c', 'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(30)'])
    (root/'stubborn-child.pid').write_text(str(child.pid))
    time.sleep(30)
if mode == 'timeout':
    time.sleep(30)
if mode == 'oversize':
    sys.stdout.write('x' * (17 * 1024 * 1024))
    raise SystemExit(0)
if mode == 'stderr':
    sys.stderr.write('SYNTHETIC_SECRET_DO_NOT_FORWARD' * 60000)
    raise SystemExit(1)
print(json.dumps({'type':'session','sessionId':'synthetic-session-1','cwd':os.getcwd()}))
reason = {'kind':'completed'} if mode == 'success' else {'kind':'error','error':{'code':'MISSING_CREDENTIAL'}}
print(json.dumps({'type':'final','sessionId':'synthetic-session-1','reason':reason,'text':'Synthetic deputy report.'}))
raise SystemExit(0 if mode == 'success' else 1)
'''


class SubprocessBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        subprocess.run(["git", "init", "--quiet"], cwd=self.workspace, check=True)
        (self.workspace / "README.md").write_text("Synthetic bridge test repository.\n")
        subprocess.run(["git", "add", "README.md"], cwd=self.workspace, check=True)
        subprocess.run(["git", "-c", "user.name=Bridge Test", "-c", "user.email=test@example.invalid",
                        "commit", "--quiet", "-m", "Synthetic fixture"], cwd=self.workspace, check=True)
        self.message = copy.deepcopy(MESSAGE)
        self.message["payload"]["base_sha"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.workspace, text=True).strip()
        self.binary = self.root / "synthetic-dsh"
        self.binary.write_text(FAKE_DSH)
        self.binary.chmod(0o700)
        (self.root / "mode.txt").write_text("success")
        self.args = [sys.executable, str(Path(bridge.__file__).resolve()),
                     "--repository", MESSAGE["repository"], "--dsh-binary", str(self.binary),
                     "--workspace", str(self.workspace), "--state-dir", str(self.root / "state"),
                     "--dsh-home", str(self.root / "home"), "--auth-mode", "account",
                     "--model-id", "synthetic-catalog-model", "--timeout-seconds", "5"]

    def tearDown(self):
        self.temporary.cleanup()

    def call(self, message=None, timeout=None):
        args = list(self.args)
        if timeout is not None:
            args[-1] = str(timeout)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path),
                   AGENT_COMPANY_INGEST_TOKEN_CODEX="synthetic-excluded",
                   AGENT_COMPANY_WEBHOOK_SECRET="synthetic-excluded")
        return subprocess.run(args, input=json.dumps(message or self.message), text=True,
                              capture_output=True, env=env, timeout=12, start_new_session=True)

    def run_directory(self):
        return next((self.root / "state").iterdir())

    def test_preserves_message_id_and_separates_delivery_receipt_from_work_result(self):
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = validate_receipt(MESSAGE, json.loads(result.stdout))
        self.assertEqual(receipt, {"message_id": MESSAGE["message_id"], "status": "completed", "external_id": "synthetic-session-1"})
        run = self.run_directory()
        work = json.loads((run / "result-envelope.json").read_text())
        self.assertEqual((work["source_role"], work["target_role"], work["kind"]), ("deepseek", "codex", "task.result"))
        self.assertEqual(work["causation_id"], MESSAGE["message_id"])
        self.assertEqual(work["correlation_id"], MESSAGE["correlation_id"])
        self.assertNotEqual(work["message_id"], MESSAGE["message_id"])
        self.assertFalse(work["payload"]["model_identity_verified"])
        self.assertNotIn("model", receipt)
        self.assertEqual((run / "answer.txt").stat().st_mode & 0o777, 0o600)
        self.assertEqual(run.stat().st_mode & 0o777, 0o700)
        argv = json.loads((self.root / "seen-argv.json").read_text())
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "read-only")
        self.assertEqual(argv[argv.index("--approval-policy") + 1], "never")
        names = json.loads((self.root / "seen-env-names.json").read_text())
        self.assertFalse(any(name.startswith("AGENT_COMPANY_") for name in names))
        patch = json.loads((run / "invocation.patch.yml").read_text())
        permission = next(row for row in patch if row["id"] == "permission")
        self.assertEqual(permission["config"], {"presets": {"read-only": {"sandbox": "read-only", "approval": "never"}},
                                                "defaultPreset": "read-only"})
        self.assertEqual({row["id"] for row in patch if row.get("disabled") is False},
                         {"credentials", "authorization", "deepseek-account"})

    def test_success_is_idempotent_but_same_id_changed_content_is_rejected(self):
        first, second = self.call(), self.call()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.stdout, first.stdout)
        self.assertEqual((self.root / "calls.txt").read_text(), "called\n")

    def test_valid_completed_receipt_replays_after_worktree_and_cli_are_removed(self):
        first = self.call()
        self.assertEqual(first.returncode, 0, first.stderr)
        shutil.rmtree(self.workspace)
        self.binary.unlink()
        cached = self.call()
        self.assertEqual(cached.returncode, 0, cached.stderr)
        self.assertEqual(json.loads(cached.stdout), json.loads(first.stdout))
        self.assertEqual((self.root / "calls.txt").read_text(), "called\n")
        changed = copy.deepcopy(self.message)
        changed["payload"]["task"] = "Different task under the same id"
        conflict = self.call(changed)
        self.assertNotEqual(conflict.returncode, 0)
        self.assertIn("MESSAGE_ID_CONTENT_CONFLICT", conflict.stderr)
        self.assertEqual((self.root / "calls.txt").read_text(), "called\n")

    def test_native_error_blocks_automatic_retry_without_success_receipt(self):
        (self.root / "mode.txt").write_text("failure")
        first = self.call()
        self.assertNotEqual(first.returncode, 0)
        self.assertEqual(first.stdout, "")
        self.assertIn("NATIVE_MISSING_CREDENTIAL", first.stderr)
        work = json.loads((self.run_directory() / "result-envelope.json").read_text())
        self.assertEqual(work["kind"], "task.blocked")
        second = self.call()
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("REQUIRES_OPERATOR_CHECK", second.stderr)
        self.assertEqual((self.root / "calls.txt").read_text(), "called\n")

    def test_timeout_is_uncertain_and_never_automatically_relaunches(self):
        (self.root / "mode.txt").write_text("timeout")
        first = self.call(timeout=0.2)
        self.assertNotEqual(first.returncode, 0)
        self.assertIn("NATIVE_TIMEOUT", first.stderr)
        state = json.loads((self.run_directory() / "state.json").read_text())
        self.assertEqual(state["status"], "uncertain")
        self.assertNotEqual(self.call().returncode, 0)
        self.assertEqual((self.root / "calls.txt").read_text(), "called\n")

    def test_stdout_and_stderr_caps_keep_provider_logs_out_of_receipt_channel(self):
        for mode, filename, limit in [("oversize", "native.jsonl", bridge.MAX_EVENTS_BYTES),
                                      ("stderr", "native.stderr", bridge.MAX_STDERR_BYTES)]:
            with self.subTest(mode=mode):
                (self.root / "mode.txt").write_text(mode)
                message = copy.deepcopy(self.message)
                message["message_id"] += "-" + mode
                result = self.call(message)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("SYNTHETIC_SECRET_DO_NOT_FORWARD", result.stderr)
                matched = [p for p in (self.root / "state").iterdir()
                           if json.loads((p / "request.json").read_text())["message_id"] == message["message_id"]][0]
                self.assertLessEqual((matched / filename).stat().st_size, limit)

    def test_wrong_route_is_refused_before_native_execution(self):
        wrong = copy.deepcopy(self.message)
        wrong.update(source_role="dots", target_role="codex")
        wrong["payload"]["requested_role"] = "codex"
        result = self.call(wrong)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls.txt").exists())

    def test_corrupt_completed_evidence_is_refused_without_relaunch(self):
        cases = ("request", "receipt", "correlation", "causation", "role", "artifact", "missing-artifact")
        for case in cases:
            with self.subTest(case=case):
                message = copy.deepcopy(self.message)
                message["message_id"] += "-" + case
                prior_dirs = set((self.root / "state").iterdir()) if (self.root / "state").exists() else set()
                completed = self.call(message)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                run = (set((self.root / "state").iterdir()) - prior_dirs).pop()
                if case in {"artifact", "missing-artifact"}:
                    if case == "artifact":
                        (run / "answer.txt").write_text("Tampered answer")
                    else:
                        (run / "answer.txt").unlink()
                else:
                    filename = "request.json" if case == "request" else "receipt.json" if case == "receipt" else "result-envelope.json"
                    value = json.loads((run / filename).read_text())
                    if case == "request": value["payload"]["task"] = "Tampered request"
                    elif case == "receipt": value["external_id"] = "wrong-session"
                    elif case == "correlation": value["correlation_id"] = "wrong-correlation"
                    elif case == "causation": value["causation_id"] = "wrong-cause"
                    elif case == "role": value.update(source_role="codex", target_role="dots")
                    (run / filename).write_text(json.dumps(value))
                calls_before = (self.root / "calls.txt").read_text()
                replay = self.call(message)
                self.assertNotEqual(replay.returncode, 0)
                self.assertEqual(replay.stdout, "")
                self.assertEqual((self.root / "calls.txt").read_text(), calls_before)

    def test_version_probe_is_bounded_before_native_task_starts(self):
        (self.root / "mode.txt").write_text("version-oversize")
        result = self.call()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertFalse((self.root / "calls.txt").exists())
        self.assertLessEqual((self.run_directory() / "version.stdout").stat().st_size, 4096)

    @unittest.skipUnless(Path("/proc").is_dir(), "process liveness check is Linux-specific")
    def test_timeout_kills_same_group_child_even_when_it_ignores_sigterm(self):
        (self.root / "mode.txt").write_text("stubborn-child")
        result = self.call(timeout=0.4)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NATIVE_TIMEOUT", result.stderr)
        pid = (self.root / "stubborn-child.pid").read_text()
        child_stat = Path("/proc") / pid / "stat"
        if child_stat.exists():
            self.assertEqual(child_stat.read_text().rsplit(")", 1)[1].split()[0], "Z")

    def test_missing_or_wrong_base_commit_prevents_any_dsh_execution(self):
        for base in (None, "ABC", "0" * 40):
            with self.subTest(base=base):
                message = copy.deepcopy(self.message)
                message["message_id"] += "-" + str(base)
                message["payload"]["base_sha"] = base
                result = self.call(message)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse((self.root / "versions.txt").exists())
                self.assertFalse((self.root / "calls.txt").exists())


if __name__ == "__main__":
    unittest.main()
