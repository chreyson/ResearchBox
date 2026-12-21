import logging
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from ipaddress import ip_address
from urllib.parse import urljoin, urlsplit

import httpx
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from .sources import Work
from . import store
from .store import DB, Paper, identity

logger = logging.getLogger(__name__)
MAX_FILE = 50 * 1024 * 1024
executor = ThreadPoolExecutor(max_workers=2)


def remote(url, *, preview=False):
    for _ in range(6):
        u = urlsplit(url)
        if (
            u.scheme not in ("https", "http")
            or not u.hostname
            or u.port not in (None, 443, 80)
            or u.username
            or "\\" in url
        ):
            raise ValueError("无效的 PDF 链接")
        # Pin the resolved address for this hop. Retain the original SNI and Host.
        ips = [
            ip_address(v[4][0])
            for v in socket.getaddrinfo(
                u.hostname, u.port or 443, type=socket.SOCK_STREAM
            )
        ]
        if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
            raise ValueError("仅支持公网 PDF")
        addr = min(ips, key=lambda v: v.version)
        target = httpx.URL(url).copy_with(host=str(addr))
        with (
            httpx.Client(trust_env=False, timeout=18) as client,
            client.stream(
                "GET",
                target,
                headers={"Host": u.netloc, "User-Agent": "ResearchBox/1.0"},
                extensions={"sni_hostname": u.hostname},
            ) as r,
        ):
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            r.raise_for_status()
            if preview:
                if "application/pdf" in r.headers.get("content-type", ""):
                    return url, b"%PDF-"
                buf = BytesIO()
                for block in r.iter_bytes(chunk_size=16384):
                    buf.write(block)
                    if b"</head>" in block.lower() or buf.tell() >= 384 * 1024:
                        break
                return url, buf.getvalue()
            buf = BytesIO()
            for block in r.iter_bytes(chunk_size=65536):
                if buf.tell() + len(block) > MAX_FILE:
                    raise ValueError("PDF 超过 50 MB")
                buf.write(block)
            return buf.getvalue()
    raise ValueError("重定向次数过多")


class CitationTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        values = dict(attrs)
        key = (values.get("name") or values.get("property") or "").lower()
        value = (values.get("content") or "").strip()
        if value:
            self.values.setdefault(key, []).append(value)

    def first(self, *names):
        return next((self.values[k][0] for k in names if k in self.values), "")


def from_link(url):
    u = urlsplit(url)
    fallback = Work(
        title=(u.path.split("/")[-1] or u.hostname or url)[:1500],
        url=url,
        sources=["链接"],
    )
    if u.path.lower().endswith(".pdf"):
        fallback.pdf = url
        return fallback.model_dump()
    try:
        final, data = remote(url, preview=True)
        if data.startswith(b"%PDF-"):
            fallback.pdf = url
            return fallback.model_dump()
        tags = CitationTags()
        tags.feed(data.decode("utf-8", "replace"))
        pdf = tags.first("citation_pdf_url")
        year = re.search(
            r"\d{4}",
            tags.first("citation_publication_date", "citation_date", "dc.date"),
        )
        return Work(
            title=tags.first("citation_title", "og:title", "dc.title")
            or fallback.title,
            authors=tags.values.get("citation_author", []),
            year=int(year[0]) if year else None,
            abstract=tags.first("citation_abstract", "description", "og:description"),
            venue=tags.first("citation_journal_title", "citation_conference_title"),
            doi=tags.first("citation_doi"),
            pdf=urljoin(final, pdf) if pdf else "",
            url=url,
            sources=["链接"],
        ).model_dump()
    except (httpx.HTTPError, OSError, ValueError):
        return fallback.model_dump()


def extract(data):
    if not data.startswith(b"%PDF-"):
        raise ValueError("文件不是 PDF，请检查链接或上传本地 PDF")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError()
        count = len(reader.pages)
        if count < 1 or count > 1200:
            raise ValueError()
        chunks = []
        for n, page in enumerate(reader.pages, 1):
            try:
                body = (page.extract_text() or "").replace("\x00", "")
            except (
                PyPdfError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
                OverflowError,
            ) as exc:
                logger.warning(
                    "Text unavailable on page %d (%s)", n, type(exc).__name__
                )
                continue
            for part in re.finditer(r"[^\n](?:(?!\n\s*\n).){0,1199}", body, re.DOTALL):
                if part[0].strip():
                    chunks.append({"page": n, "offset": part.start(), "text": part[0]})
        meta = reader.metadata
        return count, chunks, (meta.title if meta else "") or ""
    except Exception as e:
        raise ValueError(
            "无法解析 PDF，请检查密码、文件完整性和页数（上限 1200 页）"
        ) from e


def attach(data, name, pid=None):
    digest = sha256(data).hexdigest()
    with DB() as db:
        found = db.query(Paper).filter_by(digest=digest).first()
        if found:
            if pid and found.id != pid:
                raise ValueError("相同 PDF 已在文献库中：" + found.info["title"][:100])
            return found.view(True)
    count, chunks, title = extract(data)
    dest = store.PDF / (digest + ".pdf")
    tmp = store.PDF / (identity() + ".tmp")
    with DB() as db:
        p = db.get(Paper, pid) if pid else None
        if pid and not p:
            raise ValueError("文献不存在")
        if p and p.digest:
            raise ValueError("已存在全文")
        if not p:
            title = title.strip() if isinstance(title, str) else ""
            if not title or title.lower() in ("untitled", "anonymous"):
                title = name
            p = Paper(
                info=Work(
                    title=title[:1500] or "本地文献", sources=["本地上传"]
                ).model_dump()
            )
            db.add(p)
        p.digest, p.count, p.chunks = digest, count, chunks
        p.index_text = "\n".join(c["text"] for c in chunks)
        p.status, p.error = (
            "ready",
            "" if chunks else "没有文本层，扫描件暂不支持 AI 阅读。",
        )
        try:
            db.flush()
            tmp.write_bytes(data)
            tmp.replace(dest)
            db.commit()
        except IntegrityError as e:
            raise ValueError("重复的 PDF") from e
        finally:
            tmp.unlink(missing_ok=True)
        return p.view(True)


def download(pid):
    with DB() as db:
        p = db.get(Paper, pid)
        if not p or p.digest:
            return
        url = p.info["pdf"]
    error = "下载失败，请检查网络或直接上传 PDF"
    for i in range(2):
        try:
            data = remote(url)
            attach(data, "论文", pid)
            return
        except ValueError as e:
            error = str(e)
            break
        except httpx.HTTPStatusError as e:
            error = f"下载失败（HTTP {e.response.status_code}），请前往原文或上传 PDF"
            if e.response.status_code < 500:
                break
        except (httpx.HTTPError, OSError, SQLAlchemyError) as exc:
            logger.warning("PDF download failed (%s)", type(exc).__name__)
        if not i:
            time.sleep(1)
    with DB.begin() as db:
        p = db.get(Paper, pid)
        if p and not p.digest:
            p.status, p.error = "failed", error


def enqueue(pid):
    if os.getenv("REDIS_URL"):
        from redis import Redis
        from rq import Queue

        Queue(
            connection=Redis.from_url(os.environ["REDIS_URL"], socket_connect_timeout=3)
        ).enqueue(download, pid, job_timeout=300)
    else:
        executor.submit(download, pid)
