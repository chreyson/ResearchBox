"""Local-only Tesseract OCR for the single ResearchBox app process."""

import json
import logging
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import load_only

from . import store
from .documents import page_chunks
from .store import DB, OcrPage, Paper

logger = logging.getLogger(__name__)
LANGUAGES = ("eng", "chi_sim")
MODEL_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"
WORKER = Path(__file__).with_name("ocr_worker.py")
# One CPU-bound task at a time, independent of PDF downloads.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr")
_lock = threading.RLock()


@dataclass
class Job:
    pages: list[int]
    install: bool
    state: str = "queued"
    done: int = 0
    current: int = 0
    stop: threading.Event = field(default_factory=threading.Event)


_jobs: dict[str, Job] = {}
_errors: dict[str, str] = {}


def model_dir():
    # Shared application resources stay available when the library moves.
    return Path(os.getenv("TESSDATA_PREFIX") or store.HOME / "tessdata").resolve()


def installed():
    return [
        lang for lang in LANGUAGES if (model_dir() / f"{lang}.traineddata").is_file()
    ]


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-I", str(WORKER), *map(str, args)],
        check=True,
        timeout=120,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env={**os.environ, "OMP_THREAD_LIMIT": "2"},
    ).stdout


def install_models(stop):
    """Only fetch fixed public files on explicit request. Validate before publishing."""
    folder = model_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temporary:
        for lang in LANGUAGES:
            if stop.is_set() or lang in installed():
                continue
            name = lang + ".traineddata"
            path = Path(temporary) / name
            with httpx.stream("GET", MODEL_URL + name, timeout=30) as response:
                response.raise_for_status()
                with path.open("xb") as out:
                    for block in response.iter_bytes(chunk_size=65536):
                        if stop.is_set():
                            return
                        if out.tell() + len(block) > 16 * 1024 * 1024:
                            raise ValueError("Unexpected language file size")
                        out.write(block)
            if path.stat().st_size < 100_000:
                raise ValueError("Incomplete language file")
            invoke("--check", temporary, lang)
            path.replace(folder / name)


def recognize(path, number, languages):
    return json.loads(invoke(path, number, model_dir(), "+".join(languages)))


def pending(paper, cached):
    existing = {chunk["page"] for chunk in paper.chunks}
    return [
        n for n in range(1, paper.count + 1) if n not in existing and n not in cached
    ]


def status(db, paper):
    with _lock:
        job = _jobs.get(paper.id)
        error = _errors.get(paper.id, "")
        progress = {
            "state": ("stopping" if job.stop.is_set() else job.state)
            if job
            else "idle",
            "done": job.done if job else 0,
            "total": len(job.pages) if job else 0,
            "page": job.current if job else 0,
        }
    cached = dict(
        db.query(OcrPage.page, OcrPage.empty).filter_by(paper_id=paper.id).all()
    )
    return {
        **progress,
        "recognized": sorted(n for n, empty in cached.items() if not empty),
        "empty": sorted(n for n, empty in cached.items() if empty),
        "pending": len(job.pages) - progress["done"]
        if job
        else len(pending(paper, cached)),
        "languages": installed(),
        "engine": find_spec("pymupdf") is not None,
        "error": error,
    }


def start(db, paper, *, install=False, retry_empty=False):
    with _lock:
        if not paper.digest:
            raise HTTPException(422, "请先导入 PDF")
        if paper.id in _jobs:
            return status(db, paper)
        cached = dict(
            db.query(OcrPage.page, OcrPage.empty).filter_by(paper_id=paper.id).all()
        )
        pages = pending(paper, {} if retry_empty else cached)
        if not pages:
            return status(db, paper)
        if find_spec("pymupdf") is None:
            raise HTTPException(
                422, "缺少本地 OCR 引擎，请更新项目依赖后重启 ResearchBox"
            )
        if not install and not installed():
            raise HTTPException(422, "请先下载或离线安装 Tesseract 语言包")
        job = Job(pages, install)
        _jobs[paper.id] = job
        _errors.pop(paper.id, None)
        try:
            _pool.submit(run, paper.id, paper.digest, job)
        except RuntimeError:
            _jobs.pop(paper.id, None)
            raise HTTPException(503, "OCR 队列暂不可用，请稍后重试")
        return status(db, paper)


def cancel(pid):
    with _lock:
        job = _jobs.get(pid)
        if job:
            job.stop.set()
            if job.state == "queued":
                _jobs.pop(pid)


def shutdown():
    with _lock:
        for pid in list(_jobs):
            cancel(pid)


def busy(pid=None):
    with _lock:
        return bool(_jobs) if pid is None else pid in _jobs


def forget(pid):
    with _lock:
        _errors.pop(pid, None)


def save(pid, digest, number, boxes):
    """Commit text, library index and coordinates together; never overwrite native text."""
    body = "".join(box[4] for box in boxes)
    chunks = page_chunks(number, body)
    with DB.begin() as db:
        paper = (
            db.query(Paper)
            .options(load_only(Paper.id, Paper.chunks))
            .filter_by(id=pid, digest=digest)
            .first()
        )
        if not paper:
            return False
        if any(c["page"] == number for c in paper.chunks):
            return True
        db.merge(OcrPage(paper_id=pid, page=number, boxes=boxes, empty=not chunks))
        if chunks:
            paper.chunks = sorted(
                paper.chunks + chunks, key=lambda c: (c["page"], c["offset"])
            )
            paper.index_text = "\n".join(c["text"] for c in paper.chunks)
            paper.error = ""
            paper.skim = None
    return True


def run(pid, digest, job):
    error = ""
    try:
        with _lock:
            if job.stop.is_set():
                return
            job.state = "installing" if job.install else "running"
        if job.install:
            install_models(job.stop)
        languages = installed()
        if job.stop.is_set():
            return
        if not languages:
            raise ValueError("No language data")
        path = store.PDF / (digest + ".pdf")
        failed = []
        for number in job.pages:
            if job.stop.is_set():
                break
            with _lock:
                job.state, job.current = "running", number
            try:
                boxes = recognize(path, number, languages)
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                logger.warning("OCR page %d failed (%s)", number, type(exc).__name__)
                failed.append(number)
                error = (
                    "第 "
                    + "、".join(map(str, failed[:5]))
                    + " 页识别失败，请检查 PDF 和语言包后重试。"
                )
                if len(failed) >= 3:
                    break
            else:
                if not save(pid, digest, number, boxes):
                    break
            with _lock:
                job.done += 1
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        httpx.HTTPError,
        SQLAlchemyError,
    ) as exc:
        logger.warning("OCR %s failed (%s)", job.state, type(exc).__name__)
        if job.state == "installing":
            error = "语言包下载或校验失败，请重试，或将官方语言包放到数据目录的 tessdata 文件夹。"
        else:
            error = "本地 OCR 中断，请检查文件和可用空间后重试。"
    finally:
        with _lock:
            if _jobs.get(pid) is job:
                if error:
                    _errors[pid] = error
                _jobs.pop(pid)
