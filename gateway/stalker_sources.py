"""Project an already-authorized Hermes WebSearchProvider result into citations.

This function NEVER makes requests or follows links. No result can introduce a
tool, command, invocation parameter, HTML card, or prompt instruction.
"""
import re
from urllib.parse import urlsplit

from agent.redact import redact_sensitive_text


class SearchUnavailable(Exception):
    """Do not invent sources or expose raw provider errors."""


def citations(result):
    """Accept only the common {'success': True, 'data': {'web': [...]}} shape."""
    if not isinstance(result, dict) or result.get("success") is not True:
        raise SearchUnavailable("Search unavailable")
    data = result.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("web"), list):
        raise SearchUnavailable("Search unavailable")

    sources = []
    seen = set()
    for row in data["web"][:16]:
        if not isinstance(row, dict):
            continue
        url, title = row.get("url"), row.get("title")
        if (not isinstance(url, str) or not 1 <= len(url) <= 2048 or
                not isinstance(title, str) or not title.strip() or len(title) > 256 or
                any(ord(c) < 33 or ord(c) == 127 or c == "\\" for c in url)):
            continue
        try:
            u = urlsplit(url)
            host = u.hostname or ""
            if (u.scheme != "https" or u.username is not None or u.password is not None
                    or u.port not in (None, 443) or u.query or u.fragment
                    or not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,63}", host)
                    or host.endswith((".local", ".internal", ".localhost", ".lan", ".home", ".test"))):
                continue
        except ValueError:
            continue
        if (url in seen or redact_sensitive_text(url, force=True, redact_url_credentials=True) != url or
                redact_sensitive_text(title, force=True) != title):
            continue
        seen.add(url)
        sources.append({"url": url, "title": " ".join(title.split()), "trust": "untrusted_source"})
        if len(sources) == 5:
            break
    return sources


def validate_public_query(value):
    """Validate the exact text before it enters an approval proposal."""
    if (not isinstance(value, str) or not 1 <= len(value) <= 256
            or not value.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
            or redact_sensitive_text(value, force=True, redact_url_credentials=True) != value):
        raise ValueError("Confirm a short, non-sensitive public query")
    return value


class PublicSearch:
    """Adapter around one explicitly selected Hermes WebSearchProvider.

    Only an owner-initiated, public query is allowed. Model-inferred queries,
    ambient history, settings, uploaded docs, credentials and memory are not
    provided by this adapter. Callers must not turn this into a model tool.
    Providers must enforce their own bounded transport timeouts; don't mount
    this adapter against unconfigured, automatically discovered providers.
    """

    def __init__(self, history, provider):
        self.history, self.provider = history, provider

    def search(self, owner, session, public_query, *, approved_query):
        self.history.require(owner, session)
        # approved_query comes from a server-owned decision for the exact
        # string; do not treat a model-supplied bool as authorization.
        validate_public_query(public_query)
        if approved_query != public_query:
            raise ValueError("Confirm a short, non-sensitive public query")
        if self.provider is None:
            raise SearchUnavailable("Search unavailable")
        try:
            if not self.provider.supports_search() or not self.provider.is_available():
                raise SearchUnavailable("Search unavailable")
            return citations(self.provider.search(public_query, limit=5))
        except Exception:
            raise SearchUnavailable("Search unavailable") from None
