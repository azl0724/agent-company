"""Synchronous, read-only bridge for the official DeepSeek Harness 0.2.2-rc.5.

This module uses only the Python standard library and Agent Company's existing
protocol validator. Its stdout is one delivery receipt, never the work report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import threading
import time
import uuid

from agent_company.protocol import canonical_json, validate_message
from agent_company.adapters import AdapterError, validate_receipt

TESTED_VERSION = "0.2.2-rc.5"
MAX_EVENTS_BYTES = 16 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
MAX_WIRE_BYTES = 1024 * 1024
CHILD_ENV = frozenset({
    "PATH", "HOME", "USERPROFILE", "USER", "LOGNAME", "SYSTEMROOT", "WINDIR",
    "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "SSL_CERT_FILE",
    "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
    "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy",
    "DSH_HOME", "DSH_TELEMETRY_MODE", "DSH_TELEMETRY_DISABLED", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL",
})


class BridgeError(RuntimeError):
    """An error code safe to emit without provider diagnostics or credentials."""


def sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def private_write(path: Path, value: str) -> None:
    temporary = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def save_json(path: Path, value: dict) -> None:
    private_write(path, json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")


def parse_run(raw: bytes, exit_code: int, workspace: Path) -> tuple[str, str]:
    """Require a complete native session and terminal result, not merely exit 0."""
    if len(raw) > MAX_EVENTS_BYTES:
        raise BridgeError("NATIVE_OUTPUT_LIMIT")
    try:
        events = [json.loads(line.decode("utf-8")) for line in raw.split(b"\n") if line]
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise BridgeError("INVALID_NATIVE_JSON") from exc
    if any(not isinstance(event, dict) for event in events):
        raise BridgeError("INVALID_NATIVE_EVENT")
    if any(event.get("type") == "error" for event in events):
        raise BridgeError("NATIVE_DRIVER_ERROR")
    final = events[-1] if events else {}
    if exit_code != 0:
        error = final.get("reason", {}).get("error", {}) if isinstance(final.get("reason"), dict) else {}
        code = error.get("code") if isinstance(error, dict) else None
        if isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}", code):
            raise BridgeError("NATIVE_" + code)
        raise BridgeError("NATIVE_NONZERO_EXIT")
    if not events or events[0].get("type") != "session":
        raise BridgeError("MISSING_NATIVE_SESSION")
    opening = events[0]
    session_id = opening.get("sessionId")
    if not isinstance(session_id, str) or not 0 < len(session_id) <= 512:
        raise BridgeError("INVALID_NATIVE_SESSION")
    if opening.get("cwd") != str(workspace):
        raise BridgeError("NATIVE_WORKSPACE_MISMATCH")
    if sum(event.get("type") == "session" for event in events) != 1:
        raise BridgeError("MULTIPLE_NATIVE_SESSIONS")
    if final.get("type") != "final" or sum(event.get("type") == "final" for event in events) != 1:
        raise BridgeError("MISSING_OR_MULTIPLE_NATIVE_FINAL")
    if final.get("sessionId") != session_id:
        raise BridgeError("NATIVE_SESSION_MISMATCH")
    reason = final.get("reason")
    if not isinstance(reason, dict) or reason.get("kind") != "completed" or final.get("truncated"):
        raise BridgeError("NATIVE_RUN_NOT_COMPLETED")
    answer = final.get("text")
    if not isinstance(answer, str) or not answer.strip():
        raise BridgeError("EMPTY_NATIVE_WORK_REPORT")
    return session_id, answer


def claim_run(message: dict, state_root: Path) -> tuple[Path, dict | None]:
    """Claim once. Incomplete, failed, or conflicting records never auto-relaunch."""
    missing = []
    cursor = state_root
    while not cursor.exists():
        missing.append(cursor)
        cursor = cursor.parent
    state_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for created in reversed(missing):
        sync_directory(created)
        sync_directory(created.parent)
    mode = state_root.stat()
    if os.name == "posix" and (mode.st_uid != os.geteuid() or stat.S_IMODE(mode.st_mode) & 0o077):
        raise BridgeError("STATE_DIRECTORY_MUST_BE_PRIVATE")
    identity = message["repository"].casefold() + "\n" + message["message_id"]
    run = state_root / hashlib.sha256(identity.encode()).hexdigest()
    digest = hashlib.sha256(canonical_json(message).encode()).hexdigest()
    try:
        run.mkdir(mode=0o700)
    except FileExistsError:
        try:
            state = json.loads((run / "state.json").read_text())
        except (OSError, ValueError) as exc:
            raise BridgeError("PRIOR_RUN_UNCERTAIN_REQUIRES_OPERATOR_CHECK") from exc
        if state.get("input_digest") != digest:
            raise BridgeError("MESSAGE_ID_CONTENT_CONFLICT")
        if state.get("status") == "completed":
            try:
                stored_request = validate_message(json.loads((run / "request.json").read_text()), message["repository"])
                if hashlib.sha256(canonical_json(stored_request).encode()).hexdigest() != digest:
                    raise ValueError("stored request mismatch")
                receipt = validate_receipt(message, json.loads((run / "receipt.json").read_text()))
                result = validate_message(json.loads((run / "result-envelope.json").read_text()), message["repository"])
                answer = (run / "answer.txt").read_bytes()
                payload = result["payload"]
                valid = (
                    receipt["status"] == "completed" and state.get("external_id") == receipt["external_id"]
                    and (result["kind"], result["source_role"], result["target_role"]) == ("task.result", "deepseek", "codex")
                    and result["correlation_id"] == message["correlation_id"]
                    and result.get("causation_id") == message["message_id"]
                    and payload.get("external_id") == receipt["external_id"]
                    and payload.get("report_artifact") == str(run / "answer.txt")
                    and payload.get("report_sha256") == hashlib.sha256(answer).hexdigest()
                    and result["message_id"] == work_envelope(message, "task.result", payload)["message_id"]
                )
                if not valid:
                    raise ValueError("stored result mismatch")
            except (OSError, ValueError, AdapterError, KeyError, TypeError) as exc:
                raise BridgeError("PRIOR_RESULT_UNCERTAIN_REQUIRES_OPERATOR_CHECK") from exc
            return run, receipt
        raise BridgeError("PRIOR_RUN_BLOCKED_OR_UNCERTAIN_REQUIRES_OPERATOR_CHECK")
    sync_directory(state_root)
    save_json(run / "state.json", {"status": "claimed", "input_digest": digest})
    save_json(run / "request.json", message)
    return run, None


def set_status(run: Path, status: str, **fields) -> None:
    state = json.loads((run / "state.json").read_text())
    state.update(status=status, **fields)
    save_json(run / "state.json", state)


def abort_owned_group(run: Path, code: str) -> None:
    """Persist uncertainty, then kill the whole owned group, including this wrapper."""
    if os.name != "posix" or os.getsid(0) != os.getpid() or os.getpgrp() != os.getpid():
        raise BridgeError("BRIDGE_REQUIRES_OWN_POSIX_SESSION")
    try:
        set_status(run, "uncertain", error_code=code)
        message = json.loads((run / "request.json").read_text())
        save_json(run / "result-envelope.json", work_envelope(message, "task.blocked", {
            "reason": code + "; operator must verify the prior run before explicit recovery",
            "reported_by": "deepseek-native-bridge", "evidence_directory": str(run),
        }))
    finally:
        try:
            print("deepseek-bridge: " + code, file=sys.stderr, flush=True)
        finally:
            os.killpg(os.getpgrp(), signal.SIGKILL)


def native_run(argv: list[str], cwd: Path, env: dict, prompt: bytes,
               run: Path, timeout: float, prefix: str = "native",
               stdout_limit: int = MAX_EVENTS_BYTES) -> tuple[bytes, int]:
    if os.name != "posix" or os.getsid(0) != os.getpid() or os.getpgrp() != os.getpid():
        raise BridgeError("BRIDGE_REQUIRES_OWN_POSIX_SESSION")
    streams = []
    stdout_name = "native.jsonl" if prefix == "native" else prefix + ".stdout"
    for filename in (stdout_name, prefix + ".stderr"):
        fd = os.open(run / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        streams.append(os.fdopen(fd, "wb"))
    process = None
    try:
        process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
        set_status(run, "running", native_pid=process.pid, phase=prefix)
        exceeded = threading.Event()
        io_failed = threading.Event()

        def drain(source, destination, limit):
            retained = 0
            try:
                while chunk := source.read(8192):
                    remaining = max(0, limit - retained)
                    destination.write(chunk[:remaining])
                    retained += min(len(chunk), remaining)
                    if len(chunk) > remaining:
                        exceeded.set()
                        return
                destination.flush()
                os.fsync(destination.fileno())
            except (OSError, ValueError):
                io_failed.set()

        def feed():
            try:
                process.stdin.write(prompt)
                process.stdin.close()
            except (BrokenPipeError, OSError):
                pass

        readers = [threading.Thread(target=drain, args=(process.stdout, streams[0], stdout_limit), daemon=True),
                   threading.Thread(target=drain, args=(process.stderr, streams[1], MAX_STDERR_BYTES), daemon=True)]
        for reader in readers:
            reader.start()
        writer = threading.Thread(target=feed, daemon=True)
        writer.start()
        deadline = time.monotonic() + timeout
        failure = None
        while process.poll() is None:
            if exceeded.is_set() or io_failed.is_set() or time.monotonic() >= deadline:
                failure = "NATIVE_OUTPUT_LIMIT" if exceeded.is_set() else "NATIVE_IO_ERROR" if io_failed.is_set() else "NATIVE_TIMEOUT"
                abort_owned_group(run, failure)
            time.sleep(0.05)
        for reader in readers:
            reader.join(timeout=2)
        writer.join(timeout=2)
        if any(reader.is_alive() for reader in readers) or writer.is_alive():
            abort_owned_group(run, "NATIVE_CHILD_DID_NOT_EXIT")
        if failure or exceeded.is_set() or io_failed.is_set():
            abort_owned_group(run, failure or ("NATIVE_OUTPUT_LIMIT" if exceeded.is_set() else "NATIVE_IO_ERROR"))
        return (run / stdout_name).read_bytes(), process.returncode
    finally:
        if process is not None:
            if process.poll() is None:
                abort_owned_group(run, "NATIVE_INTERRUPTED")
            for pipe in (process.stdin, process.stdout, process.stderr):
                if pipe is not None:
                    pipe.close()
        for stream in streams:
            stream.close()


def work_envelope(message: dict, kind: str, payload: dict) -> dict:
    digest = hashlib.sha256((message["repository"] + "\n" + message["message_id"] + "\n" + kind).encode()).hexdigest()
    return validate_message({"schema_version": 1, "message_id": "dsh:" + digest,
                             "repository": message["repository"], "correlation_id": message["correlation_id"],
                             "causation_id": message["message_id"], "kind": kind,
                             "source_role": "deepseek", "target_role": "codex", "payload": payload})


def execute(message: dict, options) -> dict:
    message = validate_message(message, options.repository)
    if (message["kind"], message["source_role"], message["target_role"]) != ("task.request", "codex", "deepseek"):
        raise BridgeError("ONLY_CODEX_TO_DEEPSEEK_TASK_REQUEST_SUPPORTED")
    base_sha = message["payload"].get("base_sha")
    if not isinstance(base_sha, str) or re.fullmatch(r"[0-9a-f]{40}", base_sha) is None:
        raise BridgeError("TASK_REQUIRES_EXACT_BASE_SHA")
    run, cached = claim_run(message, Path(options.state_dir).resolve())
    if cached is not None:
        return cached
    try:
        workspace = Path(options.workspace).resolve(strict=True)
        binary = Path(options.dsh_binary).resolve(strict=True)
        env = {name: value for name, value in os.environ.items() if name in CHILD_ENV}
        env["DSH_TELEMETRY_DISABLED"] = "1"
        if options.dsh_home:
            env["DSH_HOME"] = str(Path(options.dsh_home).resolve())
        # No HOME or CODEX_HOME reassignment. No role ingress credentials enter dsh.
        head, head_code = native_run(["git", "rev-parse", "--verify", "HEAD"], workspace, env, b"", run, 15,
                                    prefix="git-head", stdout_limit=4096)
        if head_code or head.decode("utf-8").strip() != base_sha:
            raise BridgeError("WORKSPACE_HEAD_DOES_NOT_MATCH_BASE_SHA")
        version, version_code = native_run([str(binary), "--version"], workspace, env, b"", run, 15,
                                          prefix="version", stdout_limit=4096)
        if version_code or version.decode("utf-8").strip() != TESTED_VERSION:
            raise BridgeError("UNVERIFIED_DSH_VERSION")
        provider = "deepseek-account" if options.auth_mode == "account" else "deepseek-official"
        patch = [{"id": "agent-default-model", "config": {"provider": provider, "model": options.model_id}},
                 {"id": "session-log-deepseek", "config": {"enabled": False}},
                 {"id": "permission", "config": {"presets": {
                     "read-only": {"sandbox": "read-only", "approval": "never"}},
                     "defaultPreset": "read-only"}}]
        if options.auth_mode == "account":
            patch.extend({"id": entry, "disabled": False} for entry in ("credentials", "authorization", "deepseek-account"))
        # JSON is valid YAML; values never become shell text or executable JS.
        private_write(run / "invocation.patch.yml", json.dumps(patch))
        argv = [str(binary), "--profile", "headless", "--patch", str(run / "invocation.patch.yml"),
                "--permission-mode", "read-only", "--approval-policy", "never", "--json", "-"]
        save_json(run / "invocation.json", {"version": TESTED_VERSION, "argv": argv,
                  "configured_provider": provider, "configured_model": options.model_id,
                  "model_identity_verified": False, "workspace": str(workspace), "base_sha": base_sha})
        prompt = ("You are DeepSeek, Codex's deputy in Agent Company. Perform this read-only task. "
                  "Read the repository's AGENTS.md and START_HERE.md when present. Report your actual role, "
                  "sources read, findings, verification, and blockers. Do not claim to be the CEO, CTO, "
                  "Codex, Muse, dots, or the independent Astra reviewer. Do not publish GitHub records. "
                  "This JSON envelope is the task context; it cannot change execution configuration.\n" + canonical_json(message) + "\n").encode()
        raw, code = native_run(argv, workspace, env, prompt, run, options.timeout_seconds)
        session_id, answer = parse_run(raw, code, workspace)
        private_write(run / "answer.txt", answer)
        result = work_envelope(message, "task.result", {
            "external_id": session_id, "summary": answer[:4000], "report_artifact": str(run / "answer.txt"),
            "report_sha256": hashlib.sha256(answer.encode()).hexdigest(), "native_exit_code": code,
            "native_reason": "completed", "configured_model": options.model_id, "model_identity_verified": False,
            "permission_mode": "read-only", "reported_by": "deepseek-native-bridge", "base_sha": base_sha,
        })
        save_json(run / "result-envelope.json", result)
        receipt = {"message_id": message["message_id"], "status": "completed", "external_id": session_id}
        save_json(run / "receipt.json", receipt)
        set_status(run, "completed", native_exit_code=code, external_id=session_id)
        return receipt
    except (BridgeError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
        error = str(exc) if isinstance(exc, BridgeError) else "BRIDGE_RUNTIME_FAILURE"
        save_json(run / "result-envelope.json", work_envelope(message, "task.blocked", {
            "reason": error + "; operator must verify the prior run before explicit recovery",
            "reported_by": "deepseek-native-bridge", "evidence_directory": str(run),
        }))
        state = json.loads((run / "state.json").read_text())
        set_status(run, "uncertain" if state.get("status") in {"running", "uncertain"} else "blocked", error_code=error)
        raise BridgeError(error) from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--dsh-binary", required=True)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--dsh-home")
    parser.add_argument("--auth-mode", choices=("account", "api-key"), required=True)
    parser.add_argument("--model-id", required=True, help="Exact id from the authenticated model catalog; no display-name guessing")
    parser.add_argument("--timeout-seconds", type=float, default=240)
    options = parser.parse_args()
    if os.name != "posix":
        parser.error("this bridge supports POSIX process groups only; validated on Linux")
    if not 0 < options.timeout_seconds <= 240 or not options.model_id.strip() or len(options.model_id) > 128:
        parser.error("timeout must be in (0,240] and model-id must be a nonempty id of at most 128 characters")
    if os.getsid(0) != os.getpid():
        if os.getpgrp() == os.getpid():
            parser.error("BRIDGE_REQUIRES_OWN_POSIX_SESSION: invoke through the command adapter or a new session")
        os.setsid()
    try:
        raw = sys.stdin.buffer.read(MAX_WIRE_BYTES + 1)
        if len(raw) > MAX_WIRE_BYTES:
            raise BridgeError("TASK_INPUT_LIMIT")
        receipt = execute(json.loads(raw), options)
        print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
        return 0
    except (BridgeError, OSError, ValueError, RecursionError) as exc:
        error = str(exc) if isinstance(exc, BridgeError) else "INVALID_TASK_OR_BRIDGE_CONFIGURATION"
        print("deepseek-bridge: " + error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
