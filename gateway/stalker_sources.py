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
