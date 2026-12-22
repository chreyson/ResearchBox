import os
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from dotenv import load_dotenv
from sqlalchemy import JSON, URL, Float, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, sessionmaker
from sqlalchemy.orm import mapped_column as col

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
HOME = Path(os.getenv("DATA_DIR") or ROOT / "data").resolve()
LOCATION = (
    HOME / ".location" if os.getenv("DATA_DIR") else ROOT / ".researchbox-location"
)
DATA = HOME
if LOCATION.exists() and not os.getenv("DATABASE_URL"):
    DATA = Path(LOCATION.read_text(encoding="utf8")).resolve()
    if not (DATA / "library.db").is_file() or (
        not os.getenv("MASTER_KEY") and not (DATA / "master.key").is_file()
    ):
        raise RuntimeError(f"存储位置不可用，请重新连接磁盘并检查 {DATA}")
PDF = DATA / "pdf"
PDF.mkdir(parents=True, exist_ok=True)
engine = create_engine(
    os.getenv("DATABASE_URL")
    or URL.create("sqlite", database=str(DATA / "library.db")),
    pool_pre_ping=True,
)
DB = sessionmaker(engine, expire_on_commit=False)


def cipher():
    key = os.getenv("MASTER_KEY")
    if not key:
        path = DATA / "master.key"
        if not path.exists():
            try:
                with path.open("xb") as f:
                    f.write(Fernet.generate_key())
                path.chmod(0o600)
            except FileExistsError:
                pass
        key = path.read_bytes()
    return Fernet(key)


class Base(DeclarativeBase):
    pass


def identity():
    return uuid4().hex


class Paper(Base):
    __tablename__ = "papers"
    id: Mapped[str] = col(primary_key=True, default=identity)
    info: Mapped[dict] = col(JSON)
    digest: Mapped[str | None] = col(unique=True)
    status: Mapped[str] = col(default="metadata")
    error: Mapped[str] = col(default="")
    updated: Mapped[float] = col(Float, default=time.time, onupdate=time.time)
    queued: Mapped[bool] = col(default=True)
    favorite: Mapped[bool] = col(default=False)
    stage: Mapped[str] = col(default="inbox", server_default="inbox")
    page: Mapped[int] = col(default=1)
    count: Mapped[int] = col(default=0)
    notes: Mapped[str] = col(Text, default="")
    marks: Mapped[list] = col(JSON, default=list)
    history: Mapped[list] = col(JSON, default=list)
    skim: Mapped[dict | None] = col(JSON, default=None)
    chunks: Mapped[list] = col(JSON, default=list, deferred=True)
    index_text: Mapped[str] = col(Text, default="", deferred=True)

    def view(self, detail=False):
        out = dict(
            self.info,
            id=self.id,
            status=self.status,
            error="" if self.error == "没有文本层，扫描件暂不支持 AI 阅读。" else self.error,
            updated=self.updated,
            queued=self.queued,
            favorite=self.favorite,
            stage=self.stage or "inbox",
            page=self.page,
            count=self.count,
            has_notes=bool(self.notes or self.marks),
        )
        if detail:
            out.update(notes=self.notes, marks=self.marks, history=self.history)
            out["skim"] = self.skim
        return out


class OcrPage(Base):
    """Coordinates are only fetched when a scanned page enters the viewport."""

    __tablename__ = "ocr_pages"
    paper_id: Mapped[str] = col(primary_key=True)
    page: Mapped[int] = col(primary_key=True)
    boxes: Mapped[list] = col(JSON, deferred=True)
    empty: Mapped[bool] = col(default=False)


class Provider(Base):
    __tablename__ = "providers"
    id: Mapped[str] = col(primary_key=True, default=identity)
    options: Mapped[dict] = col(JSON)
    secret: Mapped[str] = col(default="")
    active: Mapped[bool] = col(default=False)

    @property
    def profile(self):
        # Read old single-model records and archives without changing their IDs or keys.
        o = self.options
        if "models" in o:
            return {"thinking": "medium", **o}
        return {
            "name": urlsplit(o["base"]).hostname or o["kind"],
            "kind": o["kind"],
            "base": o["base"],
            "model": o["model"],
            "thinking": o.get("thinking", "medium"),
            "models": [
                {key: o[key] for key in ("model", "temperature", "context", "timeout")}
            ],
        }

    def view(self):
        profile = self.profile
        return dict(
            profile,
            models=[{"model": m["model"]} for m in profile["models"]],
            id=self.id,
            active=self.active,
            masked="••••••••" if self.secret else "",
        )


class Recommendations(Base):
    __tablename__ = "recommendations"
    id: Mapped[int] = col(primary_key=True)
    feed: Mapped[dict] = col(JSON)


class SavedSearch(Base):
    __tablename__ = "saved_searches"
    id: Mapped[int] = col(primary_key=True, autoincrement=True)
    created: Mapped[float] = col(Float, default=time.time)
    name: Mapped[str] = col(Text)
    query: Mapped[str] = col(Text)
    options: Mapped[dict] = col(JSON)

    def view(self):
        return {
            "id": self.id,
            "created": self.created,
            "name": self.name,
            "query": self.query,
            **(self.options or {}),
        }


class Watch(Base):
    __tablename__ = "watches"
    id: Mapped[int] = col(primary_key=True, autoincrement=True)
    kind: Mapped[str] = col(Text)
    value: Mapped[str] = col(Text)
    created: Mapped[float] = col(Float, default=time.time)

    def view(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "value": self.value,
            "created": self.created,
        }


class Digest(Base):
    __tablename__ = "digests"
    id: Mapped[int] = col(primary_key=True)
    feed: Mapped[dict] = col(JSON)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[int] = col(primary_key=True)
    created: Mapped[float] = col(Float, default=time.time)
    info: Mapped[dict] = col(JSON)


def setup():
    cipher()
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        columns = {column["name"] for column in inspect(engine).get_columns("papers")}
        if "stage" not in columns:
            c.execute(text("ALTER TABLE papers ADD COLUMN stage VARCHAR DEFAULT 'inbox'"))
            c.execute(text("UPDATE papers SET stage = 'inbox' WHERE stage IS NULL"))
        if "skim" not in columns:
            c.execute(text("ALTER TABLE papers ADD COLUMN skim JSON"))
        if engine.dialect.name == "postgresql":
            c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            c.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS paper_search ON papers USING gin(to_tsvector('simple',index_text))"
                )
            )
        else:
            c.execute(text("PRAGMA journal_mode=WAL"))
