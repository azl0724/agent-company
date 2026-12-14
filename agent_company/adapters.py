"""Operator-configured bridges. Messages never choose executable paths or URLs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

from .config import MAX_JSON_BYTES, credential_allowed
from .model_policy import ModelPolicyError, PROFILE_FIELDS, require_profile
from .protocol import ProtocolError, canonical_json, validate_message

_BASE_ENV = frozenset({"PATH", "HOME", "USERPROFILE", "USER", "LOGNAME", "SYSTEMROOT", "WINDIR",
                       "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE",
                       "SSL_CERT_FILE", "SSL_CERT_DIR"})


class AdapterError(RuntimeError):
    pass


class AdapterNotSent(AdapterError):
    """A local failure proves that no bridge process was started."""


class AdapterUnavailable(AdapterNotSent):
    pass


class DeliveryUncertain(AdapterError):
    """A started bridge failed; stdout may still contain a receiver receipt."""

    def __init__(self, reason: str, decoded_receipt: dict | None):
        super().__init__(reason)
        self.decoded_receipt = decoded_receipt


class AcceptedReceiptError(AdapterError):
    """An identifiable external acceptance requires reconciliation, not redelivery."""

    def __init__(self, receipt: dict, reason: str):
        super().__init__(f"Please reconcile the external task before resuming. {reason}")
        self.receipt = receipt


class ReceiptProfileMismatch(AcceptedReceiptError):
    """The reported execution profile does not meet the requested policy."""


def validate_receipt(message: dict, receipt: dict) -> dict:
    if not isinstance(receipt, dict):
        raise AdapterError("Adapter receipt must be a JSON object")
    if receipt.get("message_id") != message["message_id"]:
        raise AdapterError("Receipt message_id does not match the delivered message")
    if not isinstance(receipt.get("status"), str) or receipt["status"] not in {"accepted", "completed"}:
        raise AdapterError("Adapter did not accept the message")
    external_id = receipt.get("external_id")
    if not isinstance(external_id, str) or not external_id.strip() or len(external_id) > 512:
        raise AdapterError("Adapter must return an external task/thread identifier")
    # A decoded acceptance must itself be safe to persist. An invalid extension
    # must never erase that reference or cause another external dispatch.
    metadata = {key: receipt[key] for key in ("message_id", "status", "external_id")}
    try:
        canonical_json(metadata)
    except ProtocolError as exc:
        raise AdapterError("Invalid acceptance identifiers") from exc
    try:
        canonical_json(receipt)
    except ProtocolError as exc:
        raise AcceptedReceiptError(metadata, "Adapter receipt violates the bounded JSON contract") from exc
    for key in PROFILE_FIELDS:
        if isinstance(receipt.get(key), str) and 0 < len(receipt[key]) <= 128:
            metadata[key] = receipt[key]
    role = message["target_role"]
    if role == "astra_review" or (role == "codex" and message["kind"] == "task.request"):
        try:
            require_profile(message["payload"], role)
            require_profile(receipt, role)
        except ModelPolicyError as exc:
            raise ReceiptProfileMismatch(metadata, f"Execution profile mismatch. {exc}") from exc
    for key in PROFILE_FIELDS:
        if key in receipt and key not in metadata:
            raise AcceptedReceiptError(metadata, f"Receipt {key} must be a bounded string")
    return metadata


def _reject_non_json_constant(value: str) -> None:
    # Python's decoder otherwise accepts NaN and Infinity as JSON literals.
    raise ValueError("Invalid JSON number")


def _decode(raw: bytes) -> dict:
    if len(raw) > MAX_JSON_BYTES:
        raise AdapterError("Adapter response exceeds 1 MiB")
    try:
        result = json.loads(raw, parse_constant=_reject_non_json_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise AdapterError("Adapter must emit one UTF-8 JSON receipt") from exc
    if not isinstance(result, dict):
        raise AdapterError("Adapter must emit a JSON object")
    return result


def _terminate(process: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass


def _uncertain(reason: str, raw: bytes | None) -> DeliveryUncertain:
    if raw is None:
        return DeliveryUncertain(reason, None)
    try:
        receipt = _decode(raw)
    except AdapterError:
        receipt = None
    return DeliveryUncertain(reason, receipt)


def _run_process(argv: list[str], cwd: Path, timeout: float, encoded: bytes, env: dict) -> dict:
    try:
        process = subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
            start_new_session=(os.name == "posix"), env=env,
        )
    except OSError as exc:
        # Intentionally omit provider path/arguments and OS error text from public logs.
        raise AdapterUnavailable("Configured bridge executable is not available") from exc
    output = bytearray()
    exceeded = threading.Event()
    stdout_exceeded = threading.Event()
    read_failed = threading.Event()
    stdout_eof = threading.Event()
    stderr_eof = threading.Event()

    def drain(stream, eof, retain=False):
        size = 0
        try:
            while True:
                chunk = stream.read(8192)
                if chunk == b"":
                    eof.set()
                    break
                if not isinstance(chunk, bytes):
                    raise OSError("Bridge pipe did not return bytes")
                size += len(chunk)
                if size > MAX_JSON_BYTES:
                    exceeded.set()
                    if retain:
                        stdout_exceeded.set()
                    _terminate(process)
                    break
                if retain:
                    output.extend(chunk)
        except Exception:
            # Thread termination is not EOF. Never decode a prefix left by a
            # read error, even if it happens to form a complete JSON object.
            read_failed.set()
            try:
                _terminate(process)
            except OSError:
                pass

    assert process.stdout is not None and process.stderr is not None and process.stdin is not None
    readers = [
        threading.Thread(target=drain, args=(process.stdout, stdout_eof, True), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, stderr_eof), daemon=True),
    ]
    for reader in readers:
        reader.start()
    def feed():
        try:
            process.stdin.write(encoded)
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                process.stdin.close()
            except (BrokenPipeError, OSError):
                pass

    writer = threading.Thread(target=feed, daemon=True)
    writer.start()
    timed_out = False
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _terminate(process)
        process.wait()
        timed_out = True
    finally:
        # Also stop any children retaining the pipes after their parent exits.
        for reader in readers:
            reader.join(timeout=1)
        if any(reader.is_alive() for reader in readers):
            _terminate(process)
            for reader in readers:
                reader.join(timeout=1)
        writer.join(timeout=1)
        for stream, reader in zip((process.stdout, process.stderr), readers):
            # Closing a buffered pipe while another thread owns its read lock
            # can wait indefinitely. An unfinished reader is already unknown.
            if not reader.is_alive():
                try:
                    stream.close()
                except (OSError, ValueError):
                    read_failed.set()
    # All exits require a bounded stdout with observed EOF. Neither a read
    # error nor an oversized prefix can provide a trustworthy complete receipt.
    receipt_bytes = (bytes(output) if stdout_eof.is_set() and not stdout_exceeded.is_set()
                     else None)
    if timed_out:
        raise _uncertain("Configured bridge exceeded its delivery timeout", receipt_bytes)
    if exceeded.is_set():
        raise _uncertain("Configured bridge exceeded its output limit", receipt_bytes)
    if read_failed.is_set() or not stdout_eof.is_set() or not stderr_eof.is_set():
        raise _uncertain("Configured bridge output did not reach a clean EOF", receipt_bytes)
    if process.returncode:
        raise _uncertain(f"Configured bridge exited unsuccessfully ({process.returncode})", receipt_bytes)
    return _decode(receipt_bytes)


def _command(adapter: dict, message: dict, base_dir: Path) -> dict:
    cwd = Path(adapter.get("cwd", "."))
    if not cwd.is_absolute():
        cwd = base_dir / cwd
    names = _BASE_ENV | set(adapter.get("env_allowlist", []))
    if any(not credential_allowed(message["target_role"], name) for name in names):
        raise AdapterNotSent("Bridge environment includes another role's ingress credential")
    env = {name: value for name, value in os.environ.items() if name in names}
    encoded = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
    return _run_process(adapter["argv"], cwd, adapter.get("timeout_seconds", 60), encoded, env)


def _http(adapter: dict, message: dict) -> dict:
    # Isolate the blocking HTTP client so the deadline also bounds DNS, connection,
    # and slow streaming. A socket's per-read timeout alone cannot bound delivery.
    env = {name: value for name, value in os.environ.items() if name in _BASE_ENV}
    token_var = adapter.get("bearer_env")
    if token_var:
        if not credential_allowed(message["target_role"], token_var):
            raise AdapterNotSent("HTTP bridge cannot receive another role's ingress credential or the webhook secret")
        token = os.environ.get(token_var)
        if not token:
            raise AdapterUnavailable("Configured bridge credential is missing from the environment")
        env["AGENT_COMPANY_HTTP_BRIDGE_TOKEN"] = token
    encoded = json.dumps({"url": adapter["url"], "timeout": adapter.get("timeout_seconds", 60),
                          "message": message}, ensure_ascii=False).encode("utf-8")
    helper = Path(__file__).resolve().with_name("_http_transport.py")
    return _run_process([sys.executable, "-I", str(helper)], helper.parent,
                        adapter.get("timeout_seconds", 60), encoded, env)


def deliver(message: dict, adapter: dict, base_dir: str | Path = ".") -> dict:
    try:
        message = validate_message(message)
    except ProtocolError as exc:
        raise AdapterNotSent(str(exc)) from exc
    kind = adapter.get("kind", "unconfigured")
    if kind == "unconfigured":
        raise AdapterUnavailable(f"No bridge configured for role {message['target_role']}")
    try:
        if kind == "command":
            result = _command(adapter, message, Path(base_dir).resolve())
        elif kind == "http":
            result = _http(adapter, message)
        else:
            raise AdapterUnavailable("Unsupported bridge kind")
    except DeliveryUncertain as exc:
        if exc.decoded_receipt is not None:
            try:
                receipt = validate_receipt(message, exc.decoded_receipt)
            except AcceptedReceiptError:
                raise
            except AdapterError:
                pass
            else:
                raise AcceptedReceiptError(receipt, str(exc)) from exc
        raise
    return validate_receipt(message, result)
