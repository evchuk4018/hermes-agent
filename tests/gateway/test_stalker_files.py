"""Local file/HTTP integration; no external web or code worker."""
import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_files import MAX_FILE, RETENTION, TextFiles, file_routes
from gateway.stalker_history import History, Missing
from tests.gateway.stalker_context_fixture import setup_db


def test_files_persist_scoped_expire_and_enforce_quota(setup_db):
    hist, _, ids = setup_db
    now = [100]
    files = TextFiles(hist, clock=lambda: now[0])
    sid = ids["chat"]
    report = files.save("eva", sid, "Report.txt", "résultat".encode(), kind="artifact")
    fresh = TextFiles(History(hist.path), clock=lambda: now[0])
    assert fresh.read("eva", sid, report["id"]) == ("Report.txt", "résultat".encode())
    for who, thread in (("max", sid), ("eva", ids["private"]), ("eva", ids["agent"])):
        with pytest.raises(Missing):
            files.read(who, thread, report["id"])
    for name in ("../x.txt", "con.txt", "image.svg", "x.txt.exe", "xy\n.txt"):
        with pytest.raises(ValueError):
            files.save("eva", sid, name, b"test")
    for data in (b"", b"\x00", b"\xff", b"A" * (MAX_FILE + 1)):
        with pytest.raises(ValueError):
            files.save("eva", sid, "Example.txt", data)
    for _ in range(7):
        files.save("eva", sid, "Full.txt", b"f" * MAX_FILE)
    with pytest.raises(ValueError):
        files.save("eva", sid, "Full.txt", b"f" * MAX_FILE)
    now[0] += RETENTION
    with pytest.raises(Missing):
        fresh.read("eva", sid, report["id"])
    assert files.expire() == 8


def test_http_upload_download_delete_and_cross_session_not_found(setup_db):
    hist, _, ids = setup_db
    files = TextFiles(hist)
    async def scenario():
        @web.middleware
        async def fixture_owner(req, handler):
            # Deliberately NOT production auth; the requests are fixture-only.
            req["owner"] = "eva"
            return await handler(req)
        app = web.Application(middlewares=[fixture_owner])
        app.add_routes(file_routes(files))
        async with TestClient(TestServer(app)) as client:
            path = "/api/stalker/sessions/" + ids["chat"] + "/files"
            headers = {"X-Stalker-Filename": "Report.txt", "Content-Type": "text/plain"}
            forbidden = await client.post(path.replace(ids["chat"], ids["foreign"]), data=b"hello", headers=headers)
            assert forbidden.status == 404
            assert (await client.post(path, data=b"abc", headers={"Content-Type":"application/pdf"})).status == 415
            assert (await client.post(path, data=b"x"*(MAX_FILE+1), headers=headers)).status == 413
            response = await client.post(path, headers=headers, data=b"hello world")
            assert response.status == 201
            url = path + "/" + (await response.json())["id"]
            download = await client.get(url)
            assert await download.read() == b"hello world"
            assert download.headers["Content-Disposition"] == 'attachment; filename="Report.txt"'
            assert download.headers["Cache-Control"] == "no-store"
            assert (await client.get(url.replace(ids["chat"], ids["private"]))).status == 404
            report = await client.post(url + "/summary")
            assert report.status == 201
            artifact = await report.json()
            assert artifact["kind"] == "artifact" and artifact["name"] == "Text summary.txt"
            actual = await client.get(path + "/" + artifact["id"])
            assert actual.status == 200 and b"Words: 2\n" in await actual.read()
            pdf_report = await client.post(url + "/summary?format=pdf")
            assert pdf_report.status == 201
            pdf = await pdf_report.json()
            assert pdf["kind"] == "artifact" and pdf["type"] == "application/pdf"
            assert pdf["name"] == "Text summary.pdf"
            pdf_url = path + "/" + pdf["id"]
            download = await client.get(pdf_url)
            data = await download.read()
            assert download.headers["Content-Type"] == "application/pdf"
            assert download.headers["Content-Disposition"] == 'attachment; filename="Text summary.pdf"'
            assert data.startswith(b"%PDF-1.4") and data.endswith(b"%%EOF\n")
            assert b"(Words: 2)" in data and b"hello world" not in data
            # xref and stream offsets refer to the generated objects, not
            # a hardcoded byte position. No outside PDF bytes enter storage.
            xref = int(data.split(b"startxref\n")[1].splitlines()[0])
            assert data[xref:].startswith(b"xref\n")
            fresh = TextFiles(History(hist.path)).listing("eva", ids["chat"])
            assert next(item for item in fresh if item["id"] == pdf["id"])["type"] == "application/pdf"
            assert (await client.get(pdf_url.replace(ids["chat"], ids["private"]))).status == 404
            assert (await client.post(pdf_url + "/summary?format=pdf")).status == 400
            assert (await client.post(url + "/summary?format=html")).status == 400
            assert (await client.delete(url)).status == 204
            assert (await client.get(url)).status == 404
    asyncio.run(scenario())




def test_fixture_websearch_result_projects_sources_without_fetching():
    from gateway.stalker_sources import SearchUnavailable, citations
    hit = {"title": "Ocean colour", "url": "https://science.nasa.gov/earth/",
           "description": "Untrusted page text", "tool_calls": [{"name":"not-a-tool"}]}
    result = {"success": True, "data": {"web": [
        hit, {"title": "private", "url": "https://127.0.0.1/private"},
        {"title": "token", "url": "https://example.org/?token=secret"}, hit]}}
    assert citations(result) == [{"title":"Ocean colour", "url": hit["url"], "trust":"untrusted_source"}]
    with pytest.raises(SearchUnavailable, match="^Search unavailable$"):
        citations({"success": False, "error":"untrusted provider error"})


def test_public_search_provider_neutral_explicit_query_gate(setup_db):
    from agent.web_search_provider import WebSearchProvider
    from gateway.stalker_sources import PublicSearch, SearchUnavailable
    hist, _, ids = setup_db
    calls = []

    class FixtureProvider(WebSearchProvider):
        name = "fixture"
        def is_available(self):
            return True
        def search(self, query, limit=5):
            calls.append((query, limit))
            return {"success":True, "data":{"web":[{"title":"Fixture",
                "url":"https://www.example.org/education"}]}}

    research = PublicSearch(hist, FixtureProvider())
    with pytest.raises(Missing):
        research.search("eva", ids["foreign"], "math", approved_query="math")
    with pytest.raises(ValueError):
        research.search("eva", ids["chat"], "math", approved_query="science")
    secret = "Authorization: Bearer " + "A"*40
    with pytest.raises(ValueError):
        research.search("eva", ids["chat"], secret, approved_query=secret)
    assert not calls
    result = research.search("eva", ids["agent"], "math", approved_query="math")
    assert result == [{"title":"Fixture","url":"https://www.example.org/education","trust":"untrusted_source"}]
    assert calls == [("math",5)]
    with pytest.raises(SearchUnavailable):
        PublicSearch(hist, None).search("eva",ids["chat"],"math",approved_query="math")
