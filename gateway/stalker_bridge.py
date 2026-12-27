"""Single-owner Stalker edge. The browser never addresses a Hermes API directly."""
import argparse
import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

MAX_REPLY = 512 * 1024
KEEP_SECONDS = 600
MAX_REQUESTS = 128


class Fault(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


@dataclass(frozen=True)
class Config:
    origin: str
    upstream: str
    provider: str | None
    model: str | None
    password: str = field(repr=False)
    key: str = field(repr=False)
    timeout: float = 90
    stalker_bridge_token: str | None = field(default=None, repr=False)

    def __post_init__(self):
        for url in (self.origin, self.upstream):
            parts = urlsplit(url)
            if (not parts.hostname or parts.username is not None or parts.password is not None
                    or parts.path or parts.query or parts.fragment or parts.port == 0
                    or parts.scheme not in ('http', 'https')):
                raise ValueError("Expected an HTTP(S) origin without a path or credentials")
        private = urlsplit(self.upstream)
        if not ipaddress.ip_address(private.hostname).is_loopback:
            raise ValueError("Hermes must be bound to a numeric loopback address")
        public = urlsplit(self.origin)
        if public.scheme != 'https' and public.hostname not in ('127.0.0.1', '::1'):
            raise ValueError("Use HTTPS except on loopback")
        if not (1 <= self.timeout <= 300):
            raise ValueError("Timeout must be between 1 and 300 seconds")
        if any(not re.fullmatch(r'[!-~]{16,512}', v or '') for v in (self.password, self.key)) or self.password == self.key:
            raise ValueError("Use two distinct, strong secrets")
        if self.stalker_bridge_token is not None and (
                not re.fullmatch(r'[!-~]{32,256}', self.stalker_bridge_token) or
                self.stalker_bridge_token in (self.key, self.password)):
            raise ValueError("Use a distinct, server-only Stalker run-admission token")
        if (self.provider is None) != (self.model is None) or (self.provider is not None and any(
                not re.fullmatch(r'[A-Za-z0-9._/-]{1,160}', v or '') for v in (self.provider, self.model))):
            raise ValueError("Provide a server-configured model and provider")


class Hermes:
    def __init__(self, config, session):
        self.config, self.http = config, session

    async def call(self, method, path, body=None):
        # The entry points below construct paths; no browser path/URL is forwarded.
        if not re.fullmatch(r'/(?:health|v1/(?:capabilities|models|toolsets)|api/model/options|api/sessions(?:/stalker_[a-f0-9]{32}/chat)?)', path):
            raise ValueError("Unsupported private route")
        try:
            async with self.http.request(method, self.config.upstream + path, json=body,
                                         headers={'Authorization': 'Bearer ' + self.config.key},
                                         allow_redirects=False) as response:
                if response.status in (401, 403):
                    raise Fault(502, "upstream_auth")
                if not 200 <= response.status < 300:
                    raise Fault(502, "upstream_failed")
                if response.content_type != 'application/json':
                    raise Fault(502, "bad_response")
                buf = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    if len(buf) + len(chunk) > MAX_REPLY:
                        raise Fault(502, "bad_response")
                    buf.extend(chunk)
                value = json.loads(buf)
                if not isinstance(value, dict):
                    raise Fault(502, "bad_response")
                return value
        except asyncio.TimeoutError:
            raise Fault(504, "timeout") from None
        except (aiohttp.ClientError, OSError):
            raise Fault(503, "disconnected") from None
        except (UnicodeError, ValueError, RecursionError):
            raise Fault(502, "bad_response") from None

    def _verify_endpoint(self, health, caps):
        features, auth = caps.get("features"), caps.get("auth")
        if (health.get("status") != "ok" or health.get("platform") != "hermes-agent"
                or caps.get("object") != "hermes.api_server.capabilities" or caps.get("platform") != "hermes-agent"
                or not isinstance(auth, dict) or auth.get("type") != "bearer" or auth.get("required") is not True
                or not isinstance(features, dict) or any(features.get(f) is not True for f in
                ("session_resources", "session_chat", "session_model_lock"))
                or (self.config.stalker_bridge_token is not None and features.get("stalker_private_admission") is not True)):
            raise Fault(503, "incompatible")

    async def check_connection(self):
        # A connectivity heartbeat is not a model/tool admission. Do not repeatedly
        # enumerate tools or probe external credentials on the private gateway.
        health, caps = await asyncio.gather(self.call("GET", "/health"), self.call("GET", "/v1/capabilities"))
        self._verify_endpoint(health, caps)

    async def check(self):
        # Mandatory before real run admission; unlike the heartbeat, never
        # infer that configured tools, models, or a provider route are usable.
        health, caps, models, toolsets = await asyncio.gather(
            self.call("GET", "/health"), self.call("GET", "/v1/capabilities"),
            self.call("GET", "/v1/models"), self.call("GET", "/v1/toolsets"))
        self._verify_endpoint(health, caps)
        catalog = toolsets.get("data")
        if (toolsets.get("platform") != "api_server" or not isinstance(catalog, list) or not catalog
                or any(not isinstance(row, dict) or row.get("enabled") is not False for row in catalog)):
            raise Fault(503, "tools_enabled")
        if (not isinstance(models.get("data"), list) or not any(
                isinstance(m, dict) and m.get("id") == caps.get("model") and bool(m.get("id")) for m in models["data"])):
            raise Fault(503, "incompatible")


HERMES = web.AppKey("hermes", Hermes)


def create_app(config: Config, dist: Path, *, state_dir: Path | None = None, sessions=None,
               activity=None, development_probe=False, fixture_research_provider=None, named_research_provider=None):
    if named_research_provider is not None:
        from gateway.stalker_search_binding import NamedSearchBinding
        if (not isinstance(named_research_provider, NamedSearchBinding)
                or development_probe or fixture_research_provider is not None):
            raise ValueError("Named research needs a composed workspace and explicit binding")
        if named_research_provider.fixture and urlsplit(config.origin).hostname not in ("127.0.0.1", "::1"):
            raise ValueError("Research fixtures require a loopback owner workspace")
    if fixture_research_provider is not None and (
            development_probe or urlsplit(config.origin).hostname not in ("127.0.0.1", "::1")):
        raise ValueError("Research fixtures require a loopback owner workspace")
    if development_probe:
        if state_dir is not None or sessions is not None or activity is not None or not config.provider or not config.model:
            raise ValueError("The diagnostic endpoint cannot be combined with a workspace")
        if urlsplit(config.origin).hostname not in ('127.0.0.1', '::1'):
            raise ValueError("The diagnostic endpoint is loopback only")
    elif state_dir is None:
        raise ValueError("Supply a private Stalker state directory")
    elif not config.stalker_bridge_token:
        raise ValueError("Workspace runs require an independently provisioned STALKER_BRIDGE_TOKEN")
    dist = dist.resolve()
    index = dist / 'index.html'
    if not index.is_file() or '<meta name="stalker-mode" content="live"' not in index.read_text():
        raise ValueError("Build the live PWA first; never serve a demo as live")
    # Snapshot the known immutable shell; never serve directories or arbitrary paths.
    assets = {p.relative_to(dist).as_posix(): p for p in dist.rglob('*')
              if p.is_file() and p.resolve().is_relative_to(dist) and re.fullmatch(
                  r'(?:index\.html|manifest\.webmanifest|push-worker\.js|frog-(?:180|192|512)\.png|assets/[\w.-]+\.(?:js|css|woff2?|ttf))',
                  p.relative_to(dist).as_posix())}
    expected = aiohttp.BasicAuth('owner', config.password).encode().encode()

    @web.middleware
    async def guard(request, handler):
        # Opening the owner URL from a message is a top-level navigation, not a
        # cross-origin API call. Authentication still applies to the document.
        open_home = (request.method == 'GET' and request.path in ('/', '/index.html')
                     and request.headers.get('Sec-Fetch-Mode') == 'navigate'
                     and request.headers.get('Sec-Fetch-Dest') == 'document')
        if (request.headers.get('Host') != urlsplit(config.origin).netloc
                or (request.headers.get("Sec-Fetch-Site") == "cross-site" and not open_home)
                or ("Origin" in request.headers and request.headers['Origin'] != config.origin)
                or (request.method not in ("GET", "HEAD") and request.headers.get("Origin") != config.origin)):
            response = web.json_response({"error": "forbidden"}, status=403)
        elif not hmac.compare_digest(request.headers.get("Authorization", "").encode(), expected):
            response = web.json_response({"error": "unauthorized"}, status=401,
                                          headers={'WWW-Authenticate': 'Basic realm="Stalker", charset="UTF-8"'})
        else:
            request["owner"] = "owner"
            try:
                response = await handler(request)
            except Fault as exc:
                response = web.json_response({"error": exc.code}, status=exc.status)
            except web.HTTPException as exc:
                response = web.json_response({"error": "invalid_request"}, status=exc.status)
        return response

    app = web.Application(middlewares=[guard], client_max_size=32768)

    async def private_headers(_request, response):
        # Prepared SSE responses bypass ordinary post-handler mutation. Apply
        # defaults at header write time and preserve stricter attachment CSP.
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Vary'] = 'Authorization'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers.setdefault('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
    app.on_response_prepare.append(private_headers)

    async def startup(app):
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=config.timeout),
                                         cookie_jar=aiohttp.DummyCookieJar(), trust_env=False) as client:
            app[HERMES] = Hermes(config, client)
            yield
    app.cleanup_ctx.append(startup)
    session_id = None
    lock = asyncio.Lock()
    ledger = {}

    async def status(request):
        await request.app[HERMES].check_connection()
        return web.json_response({"ready": True})

    async def message(request):
        nonlocal session_id
        if request.content_type != 'application/json':
            raise Fault(415, "invalid_request")
        try:
            body = await request.json()
        except (ValueError, UnicodeError, RecursionError):
            raise Fault(400, "invalid_request") from None
        if (not isinstance(body, dict) or set(body) != {"requestId", "text"}
                or not isinstance(body['requestId'], str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', body['requestId'])
                or not isinstance(body['text'], str) or not 1 <= len(body['text'].strip()) <= 8192):
            raise Fault(400, "invalid_request")
        ident, text = body['requestId'], body['text'].strip()
        try:
            digest = hashlib.sha256(text.encode()).digest()
        except UnicodeError:
            raise Fault(400, "invalid_request") from None
        now = time.monotonic()
        for expired in [k for k, v in ledger.items() if now - v[0] > KEEP_SECONDS]:
            del ledger[expired]
        if ident in ledger:
            _, known, result = ledger[ident]
            if known != digest:
                raise Fault(409, "id_conflict")
            if isinstance(result, Fault):
                raise result
            return web.json_response(result)
        if lock.locked() or len(ledger) >= MAX_REQUESTS:
            raise Fault(429, "busy")
        async with lock:
            upstream = request.app[HERMES]
            await upstream.check()
            pin = {"provider": config.provider, "model": config.model, "require_model_lock": True}
            if session_id is None:
                candidate = "stalker_" + uuid.uuid4().hex
                created = await upstream.call("POST", "/api/sessions", {"id": candidate, **pin})
                record = created.get("session")
                if created.get("object") != "hermes.session" or not isinstance(record, dict) or record.get("id") != candidate:
                    raise Fault(502, "bad_response")
                session_id = candidate
            # Reserve before invoking Hermes. A lost reply is not permission to replay a tool/run.
            ledger[ident] = (now, digest, Fault(409, "delivery_unknown"))
            try:
                response = await upstream.call("POST", f"/api/sessions/{session_id}/chat", {"message": text, **pin})
                runtime, msg = response.get('runtime'), response.get('message')
                if (not isinstance(runtime, dict) or (runtime.get('provider'), runtime.get('model'), runtime.get('model_lock'))
                        != (config.provider, config.model, 'confirmed') or not isinstance(msg, dict) or msg.get('role') != 'assistant'
                        or not isinstance(msg.get('content'), str) or not msg['content'].strip()
                        or any(key in msg['content'] for key in (config.password, config.key))):
                    raise Fault(502, "bad_response")
                result = {"text": msg['content'], "requestId": ident}
            except Fault as exc:
                ledger[ident] = (now, digest, Fault(exc.status, exc.code))
                raise
            ledger[ident] = (now, digest, result)
            return web.json_response(result)

    async def shell(request):
        path = assets.get(request.match_info.get('name') or 'index.html')
        if not path:
            raise web.HTTPNotFound()
        return web.FileResponse(path)
    app.router.add_get('/api/stalker/status', status)
    if development_probe:
        app.router.add_post('/api/stalker/messages', message)
    else:
        from gateway.stalker_workspace import register_workspace
        register_workspace(app, state_dir, lambda req: req.app[HERMES], sessions=sessions, activity=activity,
                           fixture_research_provider=fixture_research_provider, named_research_provider=named_research_provider)
    app.router.add_get('/{name:.*}', shell)
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=4174)
    parser.add_argument('--origin', default='http://127.0.0.1:4174')
    parser.add_argument('--upstream', default='http://127.0.0.1:8642')
    parser.add_argument('--state-dir', type=Path, required=True,
                        help='Private Stalker state directory for this Hermes installation')
    parser.add_argument('--profile-dir', type=Path, required=True,
                        help='Explicit trusted local Hermes profile or its operator-provisioned route mirror')
    parser.add_argument('--shared-profile-services', action='store_true',
                        help='Explicitly bind recall and Activity to this same gateway profile and running ticker')
    parser.add_argument('--dist', type=Path, default=Path('web/stalker-pwa/dist-live'))
    args = parser.parse_args()
    profile = args.profile_dir.resolve(strict=True)
    if not profile.is_dir() or not (profile / 'config.yaml').is_file():
        parser.error('--profile-dir must identify a provisioned Hermes config')
    os.environ['HERMES_HOME'] = str(profile)
    config = Config(args.origin, args.upstream, None, None, os.getenv('STALKER_OWNER_PASSWORD', ''),
                    os.getenv('API_SERVER_KEY', ''), stalker_bridge_token=os.getenv('STALKER_BRIDGE_TOKEN'))
    activity = sessions = None
    if args.shared_profile_services:
        from hermes_constants import get_hermes_home
        from hermes_state import SessionDB
        from gateway.stalker_activity import Activity
        if get_hermes_home().resolve() != profile or not (profile / 'state.db').is_file():
            parser.error('Shared services must explicitly match the provisioned Hermes profile and session store')
        sessions = SessionDB(profile / 'state.db', read_only=True)
        activity = Activity()
    try:
        app = create_app(config, args.dist, state_dir=args.state_dir, sessions=sessions, activity=activity)
        web.run_app(app, host='127.0.0.1', port=args.port, access_log=None)
    finally:
        if sessions is not None:
            sessions.close()


if __name__ == '__main__':
    main()
