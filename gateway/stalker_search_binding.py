"""An explicit, server-owned named Hermes search registration.

No plugin discovery, active-provider resolution, global lookup or credential
fallback. The operator must provision the actual reviewed fixed-transport
provider in a dedicated registry namespace before handing a binding to
Stalker. Built-ins that consult ambient keys or fallback internally are not
automatically adapted by this module.
"""
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re

from agent.web_search_provider import WebSearchProvider
from agent.web_search_registry import snapshot_registration
from gateway.stalker_sources import SearchUnavailable


def workspace_research_scope(directory):
    """Derive a dedicated registry namespace from a trusted workspace path."""
    canonical = str(Path(directory).resolve()).encode("utf-8")
    return "stalker-research:" + hashlib.sha256(canonical).hexdigest()


@dataclass(frozen=True)
class NamedSearchBinding:
    name: str
    scope: str
    provider: WebSearchProvider = field(repr=False)
    fixture: bool = False

    def __post_init__(self):
        if (not isinstance(self.name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", self.name)
                or not isinstance(self.scope, str)
                or not re.fullmatch(r"stalker-research:[a-zA-Z0-9_-]{1,64}", self.scope)
                or not isinstance(self.provider, WebSearchProvider)
                or self.provider.name != self.name or type(self.fixture) is not bool):
            raise ValueError("Explicit scoped search provider required")
        self.current()

    @classmethod
    def bind(cls, name, *, scope, fixture=False):
        # Validate before lookup; snapshot_registration(name, scope=None)
        # addresses the GLOBAL table, which is not authorized here.
        if (not isinstance(scope, str)
                or not re.fullmatch(r"stalker-research:[a-zA-Z0-9_-]{1,64}", scope)
                or not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", name)):
            raise ValueError("Explicit scoped search provider required")
        provider = snapshot_registration(name, scope=scope)
        if provider is None:
            raise SearchUnavailable()
        return cls(name, scope, provider, fixture)

    def current(self):
        # Never resolve a new provider from the same name after approval.
        if (snapshot_registration(self.name, scope=self.scope) is not self.provider
                or self.provider.name != self.name):
            raise SearchUnavailable()
        return self.provider
