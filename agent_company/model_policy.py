"""Current execution profiles, separate from provider-specific API parameters.

``reasoning_mode`` is an Agent Company field. Persistent review is a mode,
never a reasoning-effort level. Native connectors map these profiles to their
verified settings; this module neither invokes a model nor attests a run.
Historical envelopes are not migrated by this policy.
"""

from types import MappingProxyType


MODEL = "gpt-6.3-astra"
PROFILE_FIELDS = ("model", "reasoning_mode", "reasoning_effort")
_PROFILES = MappingProxyType({
    "astra_review": MappingProxyType({"model": MODEL, "reasoning_mode": "persistent"}),
    "codex": MappingProxyType({"model": MODEL, "reasoning_mode": "standard", "reasoning_effort": "medium"}),
})


class ModelPolicyError(ValueError):
    """A current request, configuration or receipt uses another profile."""


def profile_for(role: str) -> dict[str, str]:
    """Return an independent copy of one role's current required profile."""
    return dict(_PROFILES[role])


def require_profile(value: dict, role: str) -> None:
    expected = _PROFILES[role]
    observed = {key: value[key] for key in PROFILE_FIELDS if key in value}
    if observed != expected or any(type(item) is not str for item in observed.values()):
        details = ", ".join(f"{key}={item}" for key, item in expected.items())
        if "reasoning_effort" not in expected:
            details += ", reasoning_effort omitted"
        raise ModelPolicyError(
            f"{role} current model policy requires {details}; no fallback or historical upgrade. "
            "Keep the original record and resume the original task/thread with a new current-policy handoff."
        )


def configured_profile(config: dict, role: str) -> dict[str, str]:
    """Validate one prefixed configuration profile without filling defaults."""
    prefix = "review" if role == "astra_review" else role
    value = {key: config[f"{prefix}_{key}"] for key in PROFILE_FIELDS if f"{prefix}_{key}" in config}
    require_profile(value, role)
    return value
