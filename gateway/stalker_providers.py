"""Stalker route selection at the edge of Hermes, not a second provider registry.

Inputs are authenticated Hermes discovery responses plus the operator's route
allowlist. Nothing here contacts a provider or resolves secrets. Only the
native session-chat endpoints honor the confirmed model lock.
"""

from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
import re
from types import MappingProxyType

from agent.usage_pricing import resolve_billing_route


_MODES = {"agent", "chat", "coding"}
_ALIAS = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
_PROVIDER = re.compile(r"(?:custom:)?[a-zA-Z0-9][a-zA-Z0-9._-]{0,71}")
_MODEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9./:_-]{0,199}")


class RouteError(ValueError):
    """Client-safe status code. Never include upstream auth errors or URLs."""


def _id(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _rows(payload, key):
    values = payload.get(key) if isinstance(payload, dict) else None
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def _unique(rows, key, identifier):
    matches = [r for r in rows if r.get(key) == identifier]
    return matches[0] if len(matches) == 1 else {}


@dataclass(frozen=True)
class Route:
    id: str
    provider: str
    model: str
    status: str
    capabilities: tuple[str, ...]

    def lock_fields(self):
        if self.status != "configured":
            raise RouteError(self.status)
        return {"model": self.id, "provider": self.provider, "require_model_lock": True}


class RouteCatalog:
    """Immutable, redacted snapshot. Rebuild before submission, not just at startup."""

    def __init__(self, *, allowed, model_routes, advertised, inventory, capabilities,
                 defaults=None, probe_failures=None):
        if not isinstance(allowed, list) or not isinstance(model_routes, dict):
            raise RouteError("invalid_route_configuration")
        routes = {}
        models = _rows(advertised, "data")  # Hermes /v1/models
        providers = _rows(inventory, "providers")  # Hermes /api/model/options
        features = capabilities.get("features") if isinstance(capabilities, dict) else None
        locked = isinstance(features, dict) and all(
            features.get(key) is True for key in ("session_chat_streaming", "session_model_lock")
        )
        virtual = capabilities.get("model") if isinstance(capabilities, dict) else None
        # Only provider-specific outcomes from explicit probes/submissions, not
        # errors authenticating the Stalker bridge to Hermes itself.
        failures = probe_failures if isinstance(probe_failures, dict) else {}
        for alias in allowed:
            if not _id(alias, _ALIAS) or alias in routes:
                raise RouteError("invalid_route_configuration")
            config = model_routes.get(alias)
            # Named Hermes providers own endpoints and secrets. Never inherit a
            # global provider key for a per-alias URL or pass through a raw URL.
            if not isinstance(config, dict) or set(config) != {"provider", "model"}:
                raise RouteError("unsafe_or_missing_route")
            provider, model = config["provider"], config["model"]
            if (not _id(provider, _PROVIDER) or provider in {"auto", "custom"}
                    or not _id(model, _MODEL) or "//" in model):
                raise RouteError("invalid_route_configuration")
            advert = _unique(models, "id", alias)
            entry = _unique(providers, "slug", provider)
            caps = entry.get("capabilities")
            caps = caps.get(model) if isinstance(caps, dict) else None
            safe_caps = tuple(k for k in ("reasoning", "fast", "can_disable_reasoning")
                              if isinstance(caps, dict) and caps.get(k) is True)
            if (not locked or not _id(virtual, _ALIAS) or alias == virtual or not advert
                    or advert.get("root") != model or advert.get("parent") != virtual):
                status = "route_unavailable"
            elif not entry:
                status = "provider_unavailable"
            elif entry.get("authenticated") is not True:
                status = "credentials_unavailable"
            elif not isinstance(entry.get("models"), list) or model not in entry["models"]:
                status = "unsupported_model"
            elif failures.get(alias) in (401, 403):
                status = "credentials_rejected"
            elif alias in failures:
                status = "endpoint_unavailable"
            else:
                status = "configured"  # presence is not proof of a valid key
            routes[alias] = Route(alias, provider, model, status, safe_caps)
        self.routes = MappingProxyType(routes)
        if defaults is not None and (not isinstance(defaults, dict) or
                any(k not in _MODES or not _id(v, _ALIAS) for k, v in defaults.items())):
            raise RouteError("invalid_defaults")
        self.defaults = MappingProxyType(dict(defaults or {}))

    @classmethod
    def from_profile(cls, *, advertised, inventory, capabilities, probe_failures=None):
        """Load operator allowlist + route declarations on the Hermes host.

        On a separately provisioned edge use the constructor with the operator
        mirror instead. Never transfer the raw gateway config/credentials.
        """
        from gateway.config import Platform, load_gateway_config
        from hermes_cli.config import read_raw_config_readonly

        config = read_raw_config_readonly().get("stalker", {})
        if not isinstance(config, dict):
            raise RouteError("invalid_route_configuration")
        platform = load_gateway_config().platforms.get(Platform.API_SERVER)
        return cls(allowed=config.get("allowed_routes", []),
                   defaults=config.get("route_defaults", {}),
                   model_routes=platform.extra.get("model_routes", {}) if platform else {},
                   advertised=advertised, inventory=inventory, capabilities=capabilities,
                   probe_failures=probe_failures)

    def public(self):
        return {"routes": [asdict(route) for route in self.routes.values()],
                "defaults": {k: v for k, v in self.defaults.items() if v in self.routes}}

    def select(self, mode, route_id=None):
        if not isinstance(mode, str) or mode not in _MODES:
            raise RouteError("unknown_mode")
        alias = self.defaults.get(mode) if route_id is None else route_id
        if not _id(alias, _ALIAS) or alias not in self.routes:
            raise RouteError("route_not_configured")
        route = self.routes[alias]
        if route.status != "configured":
            raise RouteError(route.status)
        return route

    def save_default(self, mode, route_id):
        """Persist only one validated route ID in the current Hermes profile."""
        if route_id is None:
            raise RouteError("route_not_configured")
        route = self.select(mode, route_id)
        from hermes_cli.config import is_managed, save_config, read_raw_config_readonly
        if is_managed():
            raise RouteError("settings_managed")
        save_config({"stalker": {"route_defaults": {mode: route.id}}}, merge_existing=True)
        if read_raw_config_readonly().get("stalker", {}).get("route_defaults", {}).get(mode) != route.id:
            raise RouteError("settings_not_saved")


def _amount(value):
    if type(value) not in (str, int, float, Decimal):
        return None
    try:
        value = Decimal(str(value))
        return str(value) if value.is_finite() and value >= 0 else None
    except (ValueError, InvalidOperation):
        return None


def usage_summary(runtime, usage, *, cost=None):
    """Summarize one completed run; never infer actual route from requested.

    'usage' is Hermes session-chat's per-turn aggregate, already normalized by
    the agent. 'cost' is optional Hermes accounting for the SAME run, never a
    cumulative session aggregate. Unknown is not a zero-dollar charge.
    """
    runtime = runtime if isinstance(runtime, dict) else {}
    usage = usage if isinstance(usage, dict) else {}
    cost = cost if isinstance(cost, dict) else usage
    provider = runtime.get("provider")
    model = runtime.get("model")
    provider = provider if _id(provider, _PROVIDER) else None
    model = model if _id(model, _MODEL) and "//" not in model else None
    amount, status = None, "unknown"
    if provider and model:
        actual = _amount(cost.get("actual_cost_usd"))
        estimate = _amount(cost.get("estimated_cost_usd"))
        if actual is not None:
            amount, status = actual, "actual"
        elif resolve_billing_route(model, provider=provider).billing_mode == "subscription_included":
            status = "included"
        elif cost.get("cost_status") == "estimated" and estimate is not None:
            amount, status = estimate, "estimated"
    return {
        "provider": provider, "model": model, "cost_status": status, "cost_usd": amount,
        **{k: usage[k] if type(usage.get(k)) is int and usage[k] >= 0 else None
           for k in ("input_tokens", "output_tokens", "total_tokens")},
    }
