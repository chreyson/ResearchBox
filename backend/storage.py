"""Exclusive, copy-first relocation for the local single-process SQLite app."""

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from . import ocr, store

router = APIRouter(prefix="/storage")


class MigrationGate:
    """Count entire write requests, including streamed responses, on the ASGI loop."""

    def __init__(self, app):
        self.app = app
        self.writers = 0
        self.moving = False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        move = scope["path"].rstrip("/") == "/api/storage" and scope["method"] == "POST"
        if self.moving or (move and self.writers):
            return await JSONResponse(
                {"detail": "正在处理其他任务，请等待完成后重试"}, 409
            )(scope, receive, send)
        self.writers += 1
        if move:
            self.moving = True
        try:
            await self.app(scope, receive, send)
        finally:
            self.writers -= 1
            if move:
                self.moving = False


def available(request):
    return bool(
        request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and not os.getenv("DATABASE_URL")
        and not os.getenv("REDIS_URL")
        and not Path("/.dockerenv").exists()
    )


def check_local(request):
    if not available(request) or not request.headers.get("content-type", "").startswith(
        "application/json"
    ):
        raise HTTPException(403, "仅本机单进程 SQLite 模式支持更改目录")


@router.get("", include_in_schema=False)
@router.get("/")
def location(request: Request):
    return {"path": str(store.DATA), "editable": available(request)}


@router.post("/browse")
def browse(request: Request):
    check_local(request)
    # Run Tk on a separate process's main thread, never on an ASGI worker thread.
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                "backend.pick_folder",
                str(store.DATA.parent),
            ],
            timeout=300,
            check=True,
            capture_output=True,
            encoding="utf8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return {"path": result.stdout.strip()}
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(
            422, "无法打开系统文件夹选择器，请直接输入本机绝对路径"
        ) from exc


class Destination(BaseModel):
    path: str = Field(min_length=1, max_length=1024)


def relocate(target):
    if ocr.busy():
        raise HTTPException(409, "请先停止本地 OCR 或等待识别完成")
    with store.DB() as db:
        if db.query(store.Paper).filter_by(status="downloading").first():
            raise HTTPException(409, "请等待 PDF 下载完成")
        digests = [d for (d,) in db.query(store.Paper.digest) if d]
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise HTTPException(409, "请选择空文件夹，以免覆盖已有内容")
    created = []
    pdf = target / "pdf"
    database = target / "library.db"
    marker = store.LOCATION.with_name(store.identity() + ".tmp")
    engine = None
    pdf.mkdir(mode=0o700)
    try:
        database.touch(mode=0o600, exist_ok=False)
        created.append(database)
        with (
            closing(sqlite3.connect(store.DATA / "library.db")) as source,
            closing(sqlite3.connect(database)) as dest,
        ):
            source.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("数据库校验失败")
        if not os.getenv("MASTER_KEY"):
            key = target / "master.key"
            key.touch(mode=0o600, exist_ok=False)
            created.append(key)
            shutil.copyfile(store.DATA / "master.key", key)
            if key.read_bytes() != (store.DATA / "master.key").read_bytes():
                raise ValueError("密钥校验失败")
        for digest in digests:
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("文献文件名无效")
            name = digest + ".pdf"
            path = pdf / name
            with path.open("xb") as out:
                created.append(path)
                with (store.PDF / name).open("rb") as src:
                    shutil.copyfileobj(src, out)
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError("PDF 校验失败")
        engine = create_engine(
            URL.create("sqlite", database=str(database)), pool_pre_ping=True
        )
        with engine.connect() as conn:
            conn.execute(text("PRAGMA journal_mode=WAL"))
        marker.write_text(str(target), encoding="utf8")
        marker.replace(store.LOCATION)
    except Exception:
        if engine is not None:
            engine.dispose()
        marker.unlink(missing_ok=True)
        for f in created:
            f.unlink(missing_ok=True)
        if not any(pdf.iterdir()):
            pdf.rmdir()
        raise
    old = store.engine
    store.DATA, store.PDF, store.engine = target, pdf, engine
    store.DB.configure(bind=engine)
    old.dispose()


@router.post("", include_in_schema=False)
@router.post("/")
def change_location(req: Destination, request: Request):
    check_local(request)
    try:
        raw = req.path.strip()
        path = Path(raw)
        if (
            not path.is_absolute()
            or raw.startswith(("\\\\", "//"))
            or any(ord(c) < 32 for c in raw)
        ):
            raise HTTPException(422, "请输入本机文件夹的绝对路径")
        path = path.resolve()
        if any(
            path.is_relative_to(folder)
            for folder in (store.DATA, store.HOME, store.ROOT / "web")
        ):
            raise HTTPException(422, "请选择当前数据目录和前端目录以外的新位置")
        relocate(path)
    except (OSError, ValueError, sqlite3.Error, SQLAlchemyError) as exc:
        raise HTTPException(
            422,
            "复制或校验失败，已保留原位置。请检查目录权限、可用空间和原文件完整性。",
        ) from exc
    return location(request)
