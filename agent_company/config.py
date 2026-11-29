"""Validate an operator-owned configuration without contacting any model."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

ROLES = frozenset({"ceo", "cto", "muse", "dots", "astra_review", "codex", "deepseek"})
REVIEW_MODEL = "gpt-6.2-astra"
REVIEW_EFFORT = "max"
MAX_JSON_BYTES = 1_048_576


def credential_allowed(role: str, name: str) -> bool:
    """A bridge may receive its own callback credential, never another role's."""
    return name != "AGENT_COMPANY_WEBHOOK_SECRET" and (
        not name.startswith("AGENT_COMPANY_INGEST_TOKEN")
        or name == "AGENT_COMPANY_INGEST_TOKEN_" + role.upper()
    )


class ConfigError(ValueError):
    pass


def read_json(path: str | Path) -> dict:
    raw = Path(path).read_bytes()
    if len(raw) > MAX_JSON_BYTES:
        raise ConfigError("JSON input exceeds 1 MiB")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ConfigError("Invalid UTF-8 JSON input") from exc
    if not isinstance(value, dict):
        raise ConfigError("JSON input must be an object")
    return value


def validate_config(config: dict) -> dict:
    if type(config.get("schema_version")) is not int or config["schema_version"] != 1:
        raise ConfigError("schema_version must be 1")
    repository = config.get("repository", "")
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ConfigError("repository must be an explicit owner/name")
    actors = config.get("trusted_github_actors")
    if not isinstance(actors, list) or not actors or any(
        not isinstance(actor, str) or not re.fullmatch(r"[A-Za-z0-9_\[\]-]+", actor)
        for actor in actors
    ):
        raise ConfigError("trusted_github_actors must contain explicit GitHub logins")
    if config.get("review_model") != REVIEW_MODEL or config.get("review_reasoning_effort") != REVIEW_EFFORT:
        raise ConfigError("Independent review requires gpt-6.2-astra with max reasoning; no fallback")
    limit = config.get("max_active_implementation_tasks")
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ConfigError("max_active_implementation_tasks must be between 1 and 3")
    adapters = config.get("adapters")
    if not isinstance(adapters, dict) or set(adapters) != ROLES:
        raise ConfigError("adapters must explicitly declare all seven roles")
    for role, adapter in adapters.items():
        if not isinstance(adapter, dict):
            raise ConfigError(f"{role}: adapter must be an object")
        kind = adapter.get("kind")
        if kind not in {"unconfigured", "command", "http"}:
            raise ConfigError(f"{role}: unsupported adapter kind")
        if kind == "unconfigured":
            continue
        timeout = adapter.get("timeout_seconds", 60)
        if type(timeout) not in (int, float) or not 0 < timeout <= 300:
            raise ConfigError(f"{role}: timeout_seconds must be > 0 and <= 300")
        if kind == "command":
            argv = adapter.get("argv")
            if not isinstance(argv, list) or not argv or any(
                not isinstance(arg, str) or not arg or "\0" in arg for arg in argv
            ):
                raise ConfigError(f"{role}: argv must be a nonempty array of strings")
            if "cwd" in adapter and not isinstance(adapter["cwd"], str):
                raise ConfigError(f"{role}: cwd must be a path string")
            allowed = adapter.get("env_allowlist", [])
            if not isinstance(allowed, list) or any(
                not isinstance(name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name)
                for name in allowed
            ):
                raise ConfigError(f"{role}: env_allowlist must contain environment variable names")
            if any(not credential_allowed(role, name) for name in allowed):
                raise ConfigError(f"{role}: a bridge cannot inherit another role's ingress credential")
        if kind == "http":
            url = adapter.get("url", "")
            if not isinstance(url, str):
                raise ConfigError(f"{role}: url must be a string")
            parts = urlsplit(url)
            if parts.username or parts.password or parts.fragment or not parts.hostname:
                raise ConfigError(f"{role}: URL must not contain credentials or a fragment")
            local = parts.hostname in {"127.0.0.1", "localhost", "::1"}
            if parts.scheme != "https" and not (parts.scheme == "http" and local):
                raise ConfigError(f"{role}: remote adapters require HTTPS")
            env_name = adapter.get("bearer_env")
            if env_name is not None and (not isinstance(env_name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]+", env_name)):
                raise ConfigError(f"{role}: bearer_env must name an environment variable")
            if env_name and not credential_allowed(role, env_name):
                raise ConfigError(f"{role}: a bridge cannot receive another role's ingress credential or the webhook secret")
            if not local and not env_name:
                raise ConfigError(f"{role}: remote HTTP adapter requires bearer_env")
    return config


def load_config(path: str | Path) -> dict:
    return validate_config(read_json(path))
