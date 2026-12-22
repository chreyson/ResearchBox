import io
import os
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .test_app import pdf, upload

# Bind the temporary database before importing the backend.
pytest_plugins = ("tests.test_app",)

from backend import ai, archive, ocr, ocr_worker, store


def scan(mixed=True, pages=1):
    buf = io.BytesIO()
    canvas = Canvas(buf, pagesize=(600, 800))
    if mixed:
        canvas.drawString(45, 700, "Original native text")
        canvas.showPage()
    image = Image.new("L", (1500, 400), 255)
    ImageDraw.Draw(image).text(
        (50, 80), "Research evidence", font=ImageFont.load_default(size=115), fill=0
    )
    for _ in range(pages):
        canvas.drawImage(ImageReader(image), 0, 640, width=600, height=160)
        canvas.showPage()
    canvas.save()
    return buf.getvalue()


def bilingual_scan():
    """A native cover and a raster-only body, using MuPDF's portable CJK font."""
    with pymupdf.open() as doc, pymupdf.open() as draft:
        size = {"width": 510, "height": 310}
        doc.new_page(**size).insert_text((40, 50), "Original native text")
        page = draft.new_page(**size)
        lines = [
            "论文阅读与文献检索",
            "本研究采用实验方法分析数据。",
            "实验结果表明，模型准确率达到百分之九十。",
            "中文摘要与英文 Abstract 2026",
            "Research evidence and methods",
        ]
        for i, text in enumerate(lines):
            page.insert_text(
                (40, 50 + 44 * i),
                text,
                fontname="helv" if text.isascii() else "china-s",
                fontsize=16,
            )
        bitmap = page.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
        target = doc.new_page(**size)
        target.insert_image(target.rect, pixmap=bitmap, keep_proportion=False)
        return doc.tobytes(deflate=True)


def language_dir():
    return Path(
        os.getenv("TESSDATA_PREFIX") or store.ROOT / "data" / "tessdata"
    ).resolve()


def wait_ocr(client, base, timeout=10):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        status = client.get(base + "/ocr").json()
        if status["state"] == "idle":
            return status
        time.sleep(0.02)
    pytest.fail("OCR did not finish")


@pytest.fixture
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    monkeypatch.setattr(
        ocr.httpx, "stream", lambda *a, **kw: pytest.fail("unexpected download")
    )
    return tmp_path


def test_existing_document_needs_no_models_or_network(client, offline):
    base = upload(client, pdf())
    state = client.post(base + "/ocr", json={"install": True}).json()
    assert state["pending"] == 0 and state["state"] == "idle"
    base = upload(client, scan(False))
    assert client.get(base + "/ocr").json()["pending"] == 1
    assert client.post(base + "/ocr", json={}).status_code == 422
    assert client.get(base + "/ocr/1").status_code == 404


def test_mixed_paper_cache_and_search(client, offline, monkeypatch, tmp_path):
    (offline / "eng.traineddata").touch()
    data = scan()
    base = upload(client, data)
    pid = base.split("/")[-1]
    boxes = [[0.1, 0.2, 0.4, 0.03, "Research evidence"]]
    calls = []

    def read(path, n, languages):
        assert path.read_bytes() == data
        calls.append((n, languages))
        return boxes

    monkeypatch.setattr(ocr, "recognize", read)
    assert client.get(base + "/ocr").json()["pending"] == 1
    client.post(base + "/notes", json={"notes": "My notes"})
    client.post(base + "/ocr", json={}).raise_for_status()
    status = wait_ocr(client, base)
    assert not status["error"] and status["recognized"] == [2]
    assert client.get(base + "/ocr/2").json() == boxes
    assert client.get(base + "/document").content == data
    assert client.get(base).json()["notes"] == "My notes"
    assert [v.strip() for v in client.get(base + "/text").json()] == [
        "Original native text",
        "Research evidence",
    ]
    assert client.get("/api/papers?q=evidence").json()[0]["id"] == pid
    with store.DB() as db:
        from types import SimpleNamespace

        prompt, picks = ai.prepare_reading(
            SimpleNamespace(options={"context": 8000}),
            db.get(store.Paper, pid),
            ai.Question(question="evidence?", page=2),
        )
        assert "[p.2] Research evidence" in prompt
        assert any(n == 2 for n, _, _ in picks)
    assert client.post(base + "/ocr", json={}).json()["pending"] == 0
    assert calls == [(2, ["eng"])]
    backup = tmp_path / "copy.zip"
    archive.backup(backup)
    assert client.delete(base).is_success
    assert client.get(base + "/ocr/2").status_code == 404
    archive.restore(backup)
    assert client.get(base + "/ocr/2").json() == boxes


def test_stop_and_resume(client, offline, monkeypatch, tmp_path):
    (offline / "chi_sim.traineddata").touch()
    base = upload(client, scan(False, 2))
    started, release = threading.Event(), threading.Event()
    calls = []

    def read(path, n, languages):
        calls.append(n)
        started.set()
        assert release.wait(5)
        return [[0, 0, 0.5, 0.1, "中文论文"]]

    monkeypatch.setattr(ocr, "recognize", read)
    client.post(base + "/ocr", json={}).raise_for_status()
    try:
        assert started.wait(3)
        assert client.post(base + "/ocr", json={}).json()["state"] == "running"
        assert client.delete(base).status_code == 409
        assert (
            client.post(
                "/api/storage", json={"path": str(tmp_path / "move")}
            ).status_code
            == 409
        )
        assert client.delete(base + "/ocr").json()["state"] == "stopping"
    finally:
        release.set()
    state = wait_ocr(client, base)
    assert state["pending"] == 1 and state["recognized"] == [1]
    client.post(base + "/ocr", json={}).raise_for_status()
    assert wait_ocr(client, base)["recognized"] == [1, 2]
    assert calls == [1, 2]


def test_failure_and_empty_pages(client, offline, monkeypatch):
    (offline / "eng.traineddata").touch()
    base = upload(client, scan(False, 2))

    def read(path, n, languages):
        if n == 1:
            raise subprocess.TimeoutExpired("ocr", 120)
        return []

    monkeypatch.setattr(ocr, "recognize", read)
    client.post(base + "/ocr", json={}).raise_for_status()
    state = wait_ocr(client, base)
    assert state["pending"] == 1 and state["empty"] == [2]
    assert "第 1 页" in state["error"]
    monkeypatch.setattr(ocr, "recognize", lambda *args: [[0, 0, 0.1, 0.1, "sample"]])
    client.post(base + "/ocr", json={}).raise_for_status()
    assert wait_ocr(client, base)["recognized"] == [1]
    client.post(base + "/ocr", json={"retry_empty": True}).raise_for_status()
    state = wait_ocr(client, base)
    assert state["recognized"] == [1, 2] and not state["empty"] and not state["error"]


def test_explicit_install_validates_and_reuses_files(client, offline, monkeypatch):
    base = upload(client, scan(False))
    urls = []
    checks = []

    @contextmanager
    def download(method, url, **kwargs):
        assert method == "GET" and set(kwargs) == {"timeout"}
        urls.append(url)
        yield httpx.Response(
            200, request=httpx.Request(method, url), content=b"a" * 120000
        )

    monkeypatch.setattr(ocr.httpx, "stream", download)
    monkeypatch.setattr(
        ocr, "invoke", lambda command, folder, lang: checks.append((command, lang))
    )
    monkeypatch.setattr(ocr, "recognize", lambda *args: [])
    client.post(base + "/ocr", json={"install": True}).raise_for_status()
    result = wait_ocr(client, base)
    assert result["languages"] == ["eng", "chi_sim"] and not result["error"]
    ocr.install_models(threading.Event())
    assert checks == [("--check", "eng"), ("--check", "chi_sim")]
    assert urls == [ocr.MODEL_URL + lang + ".traineddata" for lang in ocr.LANGUAGES]


def test_invalid_model_never_published(client, offline, monkeypatch):
    @contextmanager
    def download(method, url, **kwargs):
        yield httpx.Response(
            200, request=httpx.Request(method, url), content=b"bad" * 50000
        )

    monkeypatch.setattr(ocr.httpx, "stream", download)
    base = upload(client, scan(False))
    client.post(base + "/ocr", json={"install": True}).raise_for_status()
    state = wait_ocr(client, base)
    assert state["error"] and state["pending"] == 1
    assert not list(offline.glob("*.traineddata"))


def test_local_render_and_coordinates():
    with pymupdf.open(stream=scan(False), filetype="pdf") as doc:
        page = doc[0]
        assert not page.get_text()
        pix = ocr_worker.render(page)
        assert pix.width == 2500 and pix.n == 3
        assert min(pix.samples) < 50
        page.set_rotation(90)
        assert ocr_worker.render(page).height == 2500
    with pymupdf.open(stream=pdf(), filetype="pdf") as doc:
        boxes = ocr_worker.words(doc[0])
        assert "Page one." in "".join(box[-1] for box in boxes)
        assert all(0 <= v <= 1 for b in boxes for v in b[:4])


def test_tesseract_real_english_scan(client, monkeypatch):
    path = language_dir()
    if not (path / "eng.traineddata").is_file():
        pytest.skip(
            "Supply an offline eng.traineddata to run the real OCR integration test"
        )
    monkeypatch.setenv("TESSDATA_PREFIX", str(path))
    base = upload(client, scan(False))
    client.post(base + "/ocr", json={}).raise_for_status()
    status = wait_ocr(client, base, timeout=125)
    assert not status["error"], status
    assert "research evidence" in client.get(base + "/text").json()[0].lower()
    assert client.get(base + "/ocr/1").json()


def test_tesseract_bilingual_with_unicode_path(client, monkeypatch, tmp_path):
    source = language_dir()
    folder = tmp_path / "中英文语言包"
    folder.mkdir()
    for lang in ocr.LANGUAGES:
        model = source / (lang + ".traineddata")
        if not model.is_file():
            pytest.skip("Supply both Tesseract language files for the bilingual test")
        shutil.copyfile(model, folder / model.name)
        ocr.invoke("--check", folder, lang)
    monkeypatch.setenv("TESSDATA_PREFIX", str(folder))
    monkeypatch.setattr(
        ocr.httpx, "stream", lambda *a, **kw: pytest.fail("unexpected download")
    )
    data = bilingual_scan()
    base = upload(client, data)
    initial = client.get(base + "/text").json()
    assert initial[0].strip() == "Original native text" and initial[1] == ""
    client.post(base + "/ocr", json={}).raise_for_status()
    status = wait_ocr(client, base, timeout=125)
    assert not status["error"] and status["recognized"] == [2], status
    cover, text = client.get(base + "/text").json()
    assert cover == initial[0]
    assert "论文阅读与文献检索" in text
    assert "本研究采用实验方法分析数据" in text
    assert "Research evidence and methods" in text
    assert "Abstract 2026" in text
    boxes = client.get(base + "/ocr/2").json()
    x, y, w, h, title = boxes[0]
    assert title.strip() == "论文阅读与文献检索"
    assert 0.07 < x < 0.10 and 0.10 < y < 0.14 and 0.24 < w < 0.32 and 0.03 < h < 0.09
    assert (
        client.get("/api/papers", params={"q": "论文阅读"}).json()[0]["id"]
        == base.split("/")[-1]
    )
    assert client.get(base + "/document").content == data
    assert client.post(base + "/ocr", json={}).json()["state"] == "idle"
