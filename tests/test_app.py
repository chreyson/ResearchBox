import io
import os
import tempfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

tmp = tempfile.TemporaryDirectory()
os.environ.update(
    DATA_DIR=tmp.name,
    DATABASE_URL="",
    REDIS_URL="",
    MASTER_KEY="",
    ALLOWED_HOSTS="testserver",
    OPENALEX_API_KEY="",
    S2_API_KEY="",
)
from backend import archive, documents, sources
from backend.main import app
from backend.store import DB, Base, Provider, cipher, engine

if engine.url.database != str(Path(tmp.name).resolve() / "library.db"):
    raise RuntimeError("Refusing to test against a non-temporary database")


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    with TestClient(app) as c:
        yield c
    engine.dispose()


def pdf():
    stream = io.BytesIO()
    doc = Canvas(stream)
    doc.setTitle("Data analysis")
    for line in ("Page one. We study light.", "Page two. Green is visible."):
        doc.drawString(100, 700, line)
        doc.showPage()
    doc.save()
    return stream.getvalue()


def upload(c, data):
    r = c.post(
        "/api/papers/upload", files={"file": ("local.pdf", data, "application/pdf")}
    )
    assert r.status_code == 200, r.text
    return "/api/papers/" + r.json()["id"]


def config(c, kind="openai"):
    payload = {
        "model": "demo",
        "base": "https://mock.example/v1",
        "kind": kind,
        "key": "secret-fixture-123",
    }
    response = c.post("/api/providers", json=payload)
    assert response.is_success, response.text
    assert "secret-fixture" not in response.text + c.get("/api/providers").text
    return response.json()


def test_paper_round_trip(client):
    c = client
    data = pdf()
    base = upload(c, data)
    assert upload(c, data) == base
    assert c.get(base + "/document").content == data
    assert c.get(base + "/document", headers={"Range": "bytes=0-3"}).content == b"%PDF"
    assert len(c.get("/api/papers?q=green").json()) == 1
    assert c.patch(base, json={"page": 2, "favorite": True}).is_success
    assert c.patch(base, json={"page": 3}).status_code == 422
    assert c.post(base + "/notes", json={"notes": "测试笔记"}).is_success
    m = c.post(
        base + "/highlights",
        json={"page": 2, "text": "Green", "rects": [[0.1, 0.1, 0.2, 0.03]]},
    ).json()[0]
    m["comment"] = "annotation"
    assert c.post(base + "/highlights", json=m).json() == [m]
    item = c.get("/api/export").json()[0]
    assert (
        item["page"] == 2
        and item["favorite"]
        and item["notes"] == "测试笔记"
        and item["marks"] == [m]
    )
    assert c.delete(base + "/highlights/" + m["id"]).json() == []
    assert (
        c.post("/api/papers/upload", files={"file": ("oops.pdf", b"bad")}).status_code
        == 422
    )


def test_dedup():
    work = sources.Work
    items = [
        work(title="An Example", authors=["A Smith"], doi="10.1000/A"),
        work(title="Different", doi="https://doi.org/10.1000/a", pmid="12"),
        work(title="AN EXAMPLE!", authors=["Alan Smith"], arxiv="1234.12345v1"),
        work(title="Another", pmid="12"),
        work(title="New", arxiv="1234.12345", pdf="https://example.org/test.pdf"),
    ]
    rows = sources.merge([i.model_dump() for i in items])
    assert len(rows) == 1 and rows[0]["pmid"] == "12" and rows[0]["pdf"]
    assert (
        sources.identifier("https://arxiv.org/pdf/1706.03762.pdf")[0]
        == "arXiv:1706.03762"
    )
    assert (
        sources.identifier("https://pubmed.ncbi.nlm.nih.gov/12345/")[0] == "PMID:12345"
    )


@pytest.mark.parametrize("kind", ["openai", "anthropic", "google"])
def test_provider_chat(kind, client, monkeypatch):
    c = client
    cfg = config(c, kind)
    secret = "secret-fixture-123"
    with DB() as db:
        token = db.get(Provider, cfg["id"]).secret
        assert (
            secret not in token and cipher().decrypt(token.encode()).decode() == secret
        )
    assert (
        c.post(
            "/api/providers", json={**cfg, "base": "https://other.example"}
        ).status_code
        == 422
    )
    assert c.post("/api/providers", json={**cfg, "model": "demo2"}).json()["active"]

    def post(url, json, headers, **kw):
        assert any(secret in v for v in headers.values())
        answer = "A fact [p.2] [p.999]"
        if kind == "openai":
            assert url.endswith("/chat/completions")
            data = {
                "choices": [{"message": {"content": answer}}],
                "usage": {"total_tokens": 8},
            }
        elif kind == "anthropic":
            assert url.endswith("/messages")
            data = {"content": [{"type": "text", "text": answer}]}
        else:
            assert url.endswith("/models/demo2:generateContent")
            data = {"candidates": [{"content": {"parts": [{"text": answer}]}}]}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    assert c.post("/api/providers/" + cfg["id"] + "/test").is_success
    base = upload(c, pdf())
    msg = c.post(
        base + "/selection-chat",
        json={"page": 2, "question": "meaning?", "selection": "Green"},
    ).json()
    assert msg["refs"] == [2] and "999" not in msg["answer"]
    assert c.get(base + "/conversations").json() == [msg]
    assert secret not in c.get("/api/calls").text + c.get("/api/export").text


@pytest.mark.parametrize("status", [401, 429, 504])
def test_provider_failure(client, monkeypatch, status):
    p = config(client)

    def fail(url, **kwargs):
        if status == 504:
            raise httpx.ReadTimeout("secret-fixture")
        return httpx.Response(
            status, text="secret-fixture", request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", fail)
    r = client.post("/api/providers/" + p["id"] + "/test")
    assert (
        r.status_code == 502
        and "secret-fixture" not in r.text + client.get("/api/calls").text
    )


def test_search(client, monkeypatch):
    config(client)
    from backend import ai

    monkeypatch.setattr(
        ai,
        "generate",
        lambda *a: (
            '["climate","atmosphere"]' if a[-1] == "检索改写" else '[[0,"研究气候"]]'
        ),
    )

    def source(q):
        return [
            {
                "title": "A climate paper",
                "doi": "10.1000/demo",
                "pdf": "https://example.org/a.pdf",
            }
        ]

    def offline(q):
        raise httpx.ReadTimeout("offline")

    monkeypatch.setitem(sources.SOURCES, "OpenAlex", source)
    monkeypatch.setitem(sources.SOURCES, "Crossref", offline)
    r = client.post(
        "/api/search",
        json={"q": "气候", "ai": True, "sources": ["OpenAlex", "Crossref"]},
    ).json()
    assert (
        len(r["items"]) == 1
        and r["items"][0]["reason"] == "研究气候"
        and "Crossref" in r["warnings"]
    )
    ordinary = client.post(
        "/api/search", json={"q": "climate", "sources": ["OpenAlex"]}
    ).json()
    assert "reason" not in ordinary["items"][0]
    for _ in range(2):
        assert client.post(
            "/api/papers/import", json={"paper": ordinary["items"][0]}
        ).is_success
    assert len(client.get("/api/papers").json()) == 1


def test_download_retry(client, monkeypatch):
    def fail(url):
        raise ValueError("bad pdf")

    monkeypatch.setattr(documents, "remote", fail)
    monkeypatch.setattr(documents, "enqueue", documents.download)
    p = client.post(
        "/api/papers/import", json={"link": "https://example.org/test.pdf"}
    ).json()
    base = "/api/papers/" + p["id"]
    client.post(base + "/download")
    assert client.get(base).json()["status"] == "failed"
    monkeypatch.setattr(documents, "remote", lambda url: pdf())
    client.post(base + "/download")
    assert client.get(base).json()["status"] == "ready"


def test_backup(client, tmp_path):
    data = pdf()
    base = upload(client, data)
    config(client)
    path = tmp_path / "backup.zip"
    archive.backup(path)
    with pytest.raises(ValueError):
        archive.restore(path)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for f in (Path(tmp.name) / "pdf").glob("*.pdf"):
        f.unlink()
    archive.restore(path)
    assert client.get(base + "/document").content == data
    assert client.get("/api/providers").json()[0]["masked"]


def test_article_metadata(client, monkeypatch):
    page = b'<meta name="citation_author" content="Q Li"><meta name="citation_title" content="Example"><meta name="citation_pdf_url" content="/article.pdf">'
    monkeypatch.setattr(documents, "remote", lambda url, preview: (url, page))
    work = client.post(
        "/api/papers/import", json={"link": "https://example.org/article"}
    ).json()
    assert (
        work["title"] == "Example"
        and work["authors"] == ["Q Li"]
        and work["pdf"] == "https://example.org/article.pdf"
    )


def test_local_protection(client):
    with pytest.raises(ValueError):
        documents.remote("http://127.0.0.1/private.pdf")
    assert (
        client.post(
            "/api/providers", json={}, headers={"Origin": "https://evil.example"}
        ).status_code
        == 403
    )
    assert (
        client.get("/api/export", headers={"Host": "other.example"}).status_code == 400
    )
    assert (
        client.post("/api/papers/import", json={"link": "http://"}).status_code == 422
    )


def test_provider_models(client, monkeypatch):
    from backend import ai

    c = client

    def create(name):
        resp = c.post(
            "/api/providers",
            json={
                "name": name,
                "base": "https://demo.example/v1",
                "kind": "openai",
                "key": "secret-" + name,
            },
        )
        row = resp.json()
        assert not row["models"] and not row["active"] and "secret-" not in resp.text
        return "/api/providers/" + row["id"]

    a, b = create("alpha"), create("beta")
    assert c.post(a + "/activate").status_code == 422
    assert c.post(a + "/models", json={"model": "x"}).json()["active"]
    assert not c.post(b + "/models", json={"model": "x"}).json()["active"]
    assert c.post(a + "/models", json={"model": " x "}).status_code == 409
    assert c.post(a + "/models", json={"model": "y"}).json()["models"] == [
        {"model": "x"},
        {"model": "y"},
    ]
    calls = []

    def run(target, *args):
        calls.append(
            (target.options["model"], cipher().decrypt(target.secret.encode()).decode())
        )

    monkeypatch.setattr(ai, "generate", run)
    assert c.post(a + "/test", json={"model": "y"}).is_success
    assert c.post(b + "/test", json={"model": "x"}).is_success
    assert calls == [("y", "secret-alpha"), ("x", "secret-beta")]
    assert c.get("/api/providers").json()[0]["model"] == "x"
    assert c.post(b + "/activate", json={"model": "y"}).status_code == 422
    assert c.post(a + "/activate", json={"model": "y"}).json()["model"] == "y"
    assert (
        c.post(a + "/models", json={"previous": "y", "model": "renamed"}).json()[
            "model"
        ]
        == "renamed"
    )
    assert c.post(b + "/activate", json={"model": "x"}).is_success
    active = [p["name"] for p in c.get("/api/providers").json() if p["active"]]
    assert active == ["beta"]
    assert not c.post(b + "/models/remove", json={"model": "x"}).json()["active"]
    assert c.delete(b).is_success
    assert len(c.get("/api/providers").json()) == 1


def test_legacy_provider(client):
    from backend import ai

    with DB.begin() as db:
        old = Provider(
            options={
                "kind": "openai",
                "base": "https://example.org/v1",
                "model": "v1",
                "context": 8192,
                "temperature": 0.7,
                "timeout": 44,
            },
            active=True,
            secret=cipher().encrypt(b"old-key").decode(),
        )
        db.add(old)
    row = client.get("/api/providers").json()[0]
    assert row["name"] == "example.org" and row["models"] == [{"model": "v1"}]
    url = "/api/providers/" + row["id"]
    assert client.post(
        url + "/models", json={"previous": "v1", "model": "updated"}
    ).is_success
    assert client.post(url + "/models", json={"model": "v2"}).is_success
    with DB() as db:
        target = ai.current(db)
        assert (
            target.options["model"] == "updated" and target.options["context"] == 8192
        )
        assert cipher().decrypt(target.secret.encode()) == b"old-key"


@pytest.mark.parametrize("kind", ["openai", "anthropic", "google"])
def test_catalog(client, monkeypatch, kind):
    row = config(client, kind)

    def get(url, headers, **kw):
        assert url == "https://mock.example/v1/models"
        assert any("secret-fixture" in v for v in headers.values())
        data = {"data": [{"id": "test"}]}
        if kind == "google":
            data = {
                "models": [
                    {
                        "name": "models/test",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/embed",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            }
        return httpx.Response(200, json=data, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    assert client.get("/api/providers/" + row["id"] + "/catalog").json() == ["test"]


def test_recommendations(client, monkeypatch, tmp_path):
    from datetime import date, timedelta

    from backend import ai

    url = "/api/recommendations"
    profile = {"profile": "研一，研究绿地降温", "days": 7}
    assert client.get(url).json() is None
    assert client.post(url, json=profile).status_code == 409
    config(client)
    assert client.post(url, json={"profile": "  "}).status_code == 422
    assert client.post(url, json={**profile, "days": 100}).status_code == 422
    today = date.today()
    calls = []

    def lookup(q, period):
        assert q == "urban green"
        assert period == (today - timedelta(days=6), today)
        calls.append(q)
        for i in (6, -1, 7, 0):
            yield {
                "title": f"Green {i}",
                "date": (today - timedelta(days=i)).isoformat(),
                "doi": f"10.1000/{i}",
            }
        yield {"title": "Unknown", "date": today.isoformat()[:7]}

    def offline(q, period):
        raise httpx.ReadTimeout("timeout")

    def generate(target, prompt, task):
        assert profile["profile"] in prompt
        if task == "精选检索":
            return '["urban green"]'
        assert (
            "Green -1" not in prompt
            and "Green 7" not in prompt
            and "Unknown" not in prompt
        )
        assert prompt.count("Green 6") == 1
        return '[[1,"可参考其方法"],[55,"虚构结果"],[0,"主题相关"],[1,"同一条"]]'

    monkeypatch.setattr(ai, "generate", generate)
    monkeypatch.setattr(
        sources, "SOURCES", {"OpenAlex": lookup, "Crossref": lookup, "PubMed": offline}
    )
    feed = client.post(url, json=profile).json()
    assert [v["title"] for v in feed["items"]] == ["Green 0", "Green 6"]
    assert feed["warnings"] == {"PubMed": "连接或解析失败"}
    assert all(v["reason"] and len(v["sources"]) == 2 for v in feed["items"])
    assert client.get(url).json() == feed and len(calls) == 2
    assert client.get("/api/papers").json() == []
    assert client.post(url, json=profile).is_success and len(calls) == 4
    saved = client.get(url).json()
    monkeypatch.setattr(sources, "SOURCES", {"OpenAlex": lambda q, period: []})
    assert client.post(url, json=profile).status_code == 404
    monkeypatch.setattr(sources, "SOURCES", {"Crossref": offline})
    assert client.post(url, json=profile).status_code == 502
    assert client.get(url).json() == saved
    path = tmp_path / "feed.zip"
    archive.backup(path)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    archive.restore(path)
    assert client.get(url).json() == saved


def test_delete_paper(client, monkeypatch):
    from hashlib import sha256

    data = pdf()
    base = upload(client, data)
    file = documents.store.PDF / (sha256(data).hexdigest() + ".pdf")
    other = client.post(
        "/api/papers/import",
        json={"link": "https://example.org/test.pdf", "favorite": True},
    ).json()
    url = "/api/papers/" + other["id"]
    client.post(base + "/notes", json={"notes": "paper annotation"})
    assert file.exists()
    with monkeypatch.context() as patch:

        def blocked(*args):
            raise PermissionError()

        patch.setattr(Path, "rename", blocked)
        assert client.delete(base).status_code == 409
    assert client.get(base).json()["notes"] == "paper annotation"
    assert client.delete(base).is_success
    assert not file.exists()
    assert client.get(base + "/document").status_code == 404
    assert client.get("/api/papers?q=annotation").json() == []
    assert client.delete(base).status_code == 404
    assert client.get("/api/export").json() == [other]
    monkeypatch.setattr(documents, "enqueue", lambda pid: None)
    client.post(url + "/download")
    assert client.delete(url).status_code == 409
    assert client.get(url).json()["status"] == "downloading"


def test_delete_metadata_or_missing_file(client):
    meta = client.post(
        "/api/papers/import", json={"paper": {"title": "No file"}}
    ).json()
    assert client.delete("/api/papers/" + meta["id"]).is_success
    data = pdf()
    base = upload(client, data)
    from hashlib import sha256

    (documents.store.PDF / (sha256(data).hexdigest() + ".pdf")).unlink()
    assert client.delete(base).is_success
    assert client.get("/api/papers").json() == []


def test_pubmed_dates():
    for content in (
        "<ArticleDate><Year>2026</Year><Month>02</Month><Day>01</Day></ArticleDate>",
        "<Journal><JournalIssue><PubDate><Year>2026</Year><Month>Feb</Month><Day>1</Day></PubDate></JournalIssue></Journal>",
    ):
        assert (
            sources.pubmed_date(
                sources.ET.fromstring("<Article>" + content + "</Article>")
            )
            == "2026-02-01"
        )
