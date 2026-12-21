import calendar
import html
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date as Date
from threading import Lock
from urllib.parse import quote, unquote, urlsplit
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)


class Work(BaseModel):
    title: str = Field(min_length=1, max_length=1500)
    authors: list[str] = []
    year: int | None = None
    date: str = ""
    abstract: str = ""
    doi: str = ""
    pmid: str = ""
    arxiv: str = ""
    venue: str = ""
    citations: int | None = None
    sources: list[str] = []
    ids: dict[str, str] = {}
    url: str = ""
    pdf: str = ""

    @field_validator("url", "pdf")
    @classmethod
    def link(cls, v):
        if not v:
            return ""
        u = urlsplit(v)
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or u.username
            or "\\" in v
        ):
            raise ValueError("需要 HTTP(S) 链接")
        return v


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(s or ""))).split())


def norm(s):
    return re.sub(r"[\W_]+", "", s.casefold())


def doi(s):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s.strip().lower())


def ax(s):
    return re.sub(
        r"v\d+$",
        "",
        s.lower().removesuffix(".pdf").split("/abs/")[-1].split("/pdf/")[-1],
    )


def keys(p):
    result = set()
    for k in ("doi", "arxiv", "pmid"):
        if p.get(k):
            value = {"doi": doi, "arxiv": ax, "pmid": str}[k](p[k])
            result.add((k, value))
            if value.startswith("10.48550/arxiv."):
                result.add(("arxiv", ax(value[15:])))
    for k, v in p.get("ids", {}).items():
        if v:
            result.add((k, v))
    title = norm(p["title"])
    if p.get("authors") and title:
        first = p["authors"][0].split()
        if first:
            result.add(("title", title, norm(first[-1])))
    if p.get("url"):
        result.add(("url", p["url"].rstrip("/").lower()))
    return result


def combine(a, b):
    out = {**a}
    for k, v in b.items():
        if v and not out.get(k):
            out[k] = v
    out["sources"] = list(dict.fromkeys(a["sources"] + b["sources"]))
    out["ids"] = {**a["ids"], **b["ids"]}
    out["abstract"] = max(a["abstract"], b["abstract"], key=len)
    out["citations"] = max(
        (v for v in [a["citations"], b["citations"]] if v is not None), default=None
    )
    return out


def merge(items):
    groups = []
    for item in items:
        ks = keys(item)
        hit = [g for g in groups if ks & g[0]]
        if not hit:
            groups.append([ks, item.copy()])
            continue
        dest = hit[0]
        dest[0].update(ks)
        dest[1] = combine(dest[1], item)
        for other in hit[1:]:
            dest[0].update(other[0])
            dest[1] = combine(dest[1], other[1])
            groups.remove(other)
    return [g[1] for g in groups]


def get(url, params=None, headers=None):
    r = httpx.get(
        url,
        params=params,
        headers={"User-Agent": "ResearchBox/1.0", **(headers or {})},
        timeout=8,
        follow_redirects=True,
    )
    r.raise_for_status()
    return r


def crossref(q, period=None):
    base = "https://api.crossref.org/works"
    if q.startswith("10."):
        rows = [get(base + "/" + quote(q, safe="/")).json()["message"]]
    else:
        params = {"query.bibliographic": q, "rows": 12}
        if period:
            start, end = period
            params["filter"] = (
                f"from-online-pub-date:{start},until-online-pub-date:{end}"
            )
        rows = get(base, params).json()["message"]["items"]
    for x in rows:
        if not x.get("title"):
            continue
        publication = x.get("published-online") if period else None
        dates = (publication or x.get("published", {})).get("date-parts", [[]])[0]
        yield {
            "title": clean(x["title"][0]),
            "authors": [
                clean(a.get("given", "") + " " + a.get("family", a.get("name", "")))
                for a in x.get("author", [])
            ],
            "year": dates[0] if dates else None,
            "date": "-".join(str(v).zfill(2) for v in dates if v),
            "doi": doi(x["DOI"]),
            "abstract": clean(x.get("abstract")),
            "citations": x.get("is-referenced-by-count"),
            "venue": next(iter(x.get("container-title", [])), ""),
            "url": x["URL"],
        }


def openalex(q, period=None):
    params = {"per_page": 12}
    if os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = os.environ["OPENALEX_API_KEY"]
    if q.startswith("10."):
        params["filter"] = "doi:" + q
    elif re.fullmatch(r"W\d+", q):
        params["filter"] = "openalex:" + q
    else:
        params["search"] = q
    if period:
        start, end = period
        params["filter"] = ",".join(
            filter(
                None,
                [
                    params.get("filter"),
                    f"from_publication_date:{start},to_publication_date:{end}",
                ],
            )
        )
    for x in get("https://api.openalex.org/works", params).json()["results"]:
        loc = x.get("primary_location") or {}
        inv = x.get("abstract_inverted_index") or {}
        abstract = " ".join(
            w for i, w in sorted((i, w) for w, idx in inv.items() for i in idx)
        )
        pdf = next(
            (
                v["pdf_url"]
                for v in x["locations"]
                if v.get("pdf_url") and v.get("is_oa")
            ),
            "",
        )
        yield {
            "title": x.get("title"),
            "authors": [a["author"]["display_name"] or "" for a in x["authorships"]],
            "date": x["publication_date"] or "",
            "year": x["publication_year"],
            "doi": doi(x.get("doi") or ""),
            "pmid": (x["ids"].get("pmid") or "").rstrip("/").split("/")[-1],
            "venue": (loc.get("source") or {}).get("display_name") or "",
            "citations": x["cited_by_count"],
            "abstract": abstract,
            "url": loc.get("landing_page_url") or x["id"],
            "pdf": pdf,
            "ids": {"OpenAlex": x["id"].split("/")[-1]},
        }


def semantic(q, period=None):
    base = "https://api.semanticscholar.org/graph/v1/paper/"
    headers = {"x-api-key": os.environ["S2_API_KEY"]} if os.getenv("S2_API_KEY") else {}
    fields = "title,authors,abstract,year,venue,citationCount,externalIds,openAccessPdf,url,publicationDate"
    if re.fullmatch(r"[a-f0-9]{40}", q) or q.startswith("10."):
        rows = [
            get(
                base + ("DOI:" if q.startswith("10.") else "") + q,
                {"fields": fields},
                headers,
            ).json()
        ]
    else:
        params = {"query": q, "limit": 12, "fields": fields}
        if period:
            params["publicationDateOrYear"] = f"{period[0]}:{period[1]}"
        rows = get(base + "search", params, headers).json().get("data", [])
    for x in rows:
        ids = x.get("externalIds") or {}
        yield {
            "title": x["title"],
            "authors": [a["name"] for a in x["authors"]],
            "year": x["year"],
            "abstract": x.get("abstract") or "",
            "date": x.get("publicationDate") or "",
            "venue": x.get("venue") or "",
            "citations": x.get("citationCount"),
            "url": x["url"],
            "pdf": (x.get("openAccessPdf") or {}).get("url") or "",
            "doi": doi(ids.get("DOI", "")),
            "pmid": ids.get("PubMed", ""),
            "arxiv": ids.get("ArXiv", ""),
            "ids": {"Semantic Scholar": x["paperId"]},
        }


def content(el, path):
    node = el.find(path)
    return clean("".join(node.itertext())) if node is not None else ""


def arxiv(q, period=None):
    params = (
        {"id_list": q[6:]}
        if q.startswith("arXiv:")
        else {"search_query": "all:" + q, "max_results": 12}
    )
    if period and "search_query" in params:
        start, end = period
        terms = " AND ".join("all:" + word for word in re.findall(r"[\w-]+", q))
        params.update(
            search_query=f"({terms}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]",
            sortBy="submittedDate",
            sortOrder="descending",
        )
    feed = ET.fromstring(get("https://export.arxiv.org/api/query", params).content)
    for x in feed.findall("{*}entry"):
        url = content(x, "{*}id").replace("http:", "https:")
        date = content(x, "{*}published")[:10]
        if "/abs/" not in url:
            continue
        key = url.split("/abs/")[-1]
        yield {
            "title": content(x, "{*}title"),
            "authors": [content(a, "{*}name") for a in x.findall("{*}author")],
            "year": int(date[:4]),
            "date": date,
            "abstract": content(x, "{*}summary"),
            "url": url,
            "arxiv": key,
            "venue": "arXiv",
            "doi": doi(content(x, "{*}doi")),
            "pdf": "https://arxiv.org/pdf/" + key,
        }


def pubmed_date(article):
    for path in ("ArticleDate", "Journal/JournalIssue/PubDate"):
        year, month, day = (
            content(article, f"{path}/{part}") for part in ["Year", "Month", "Day"]
        )
        if month in calendar.month_abbr:
            month = calendar.month_abbr[:].index(month)
        try:
            return Date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            continue
    return ""


def pubmed(q, period=None):
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    if q.startswith("PMID:"):
        ids = [q[5:]]
    else:
        ids = get(
            base + "esearch.fcgi",
            {
                "db": "pubmed",
                "term": q,
                "retmax": 12,
                "sort": "pub date" if period else "relevance",
                **(
                    {
                        "datetype": "pdat",
                        "mindate": period[0].strftime("%Y/%m/%d"),
                        "maxdate": period[1].strftime("%Y/%m/%d"),
                    }
                    if period
                    else {}
                ),
                "retmode": "json",
            },
        ).json()["esearchresult"]["idlist"]
    if not ids:
        return
    root = ET.fromstring(
        get(
            base + "efetch.fcgi",
            {"db": "pubmed", "id": ",".join(ids), "retmode": "xml"},
        ).content
    )
    for x in root.findall("PubmedArticle"):
        a = x.find("MedlineCitation/Article")
        key = content(x, "MedlineCitation/PMID")
        if a is None:
            continue
        authors = [
            clean(content(v, "ForeName") + " " + content(v, "LastName"))
            or content(v, "CollectiveName")
            for v in a.findall("AuthorList/Author")
        ]
        published = pubmed_date(a)
        year = (
            published[:4]
            or content(a, "Journal/JournalIssue/PubDate/Year")
            or content(a, "ArticleDate/Year")
        )
        yield {
            "title": content(a, "ArticleTitle"),
            "authors": authors,
            "pmid": key,
            "date": published,
            "year": int(year) if year else None,
            "abstract": " ".join(
                "".join(y.itertext()) for y in a.findall("Abstract/AbstractText")
            ),
            "doi": doi(content(x, ".//ArticleId[@IdType='doi']")),
            "venue": content(a, "Journal/Title"),
            "url": f"https://pubmed.ncbi.nlm.nih.gov/{key}/",
        }


SOURCES = {
    "OpenAlex": openalex,
    "Crossref": crossref,
    "arXiv": arxiv,
    "PubMed": pubmed,
    "Semantic Scholar": semantic,
}
pool = ThreadPoolExecutor(max_workers=10)
cache = {}
locks = {s: Lock() for s in SOURCES}
last = {}


def fetch(source, q, period=None):
    with locks[source]:
        k = (source, q)
        now = time.monotonic()
        if not period and k in cache and now - cache[k][0] < 900:
            return cache[k][1]
        delay = {"arXiv": 3.1, "PubMed": 0.8, "Semantic Scholar": 1.1}.get(source, 0.15)
        time.sleep(max(0, delay + last.get(source, 0) - now))
        last[source] = time.monotonic()
        items = []
        rows = SOURCES[source](q, period) if period else SOURCES[source](q)
        for raw in rows:
            if not raw.get("title"):
                continue
            try:
                work = Work(**raw, sources=[source])
                if period:
                    published = Date.fromisoformat(work.date)
                    if not period[0] <= published <= period[1]:
                        continue
                    work.date = published.isoformat()
                    work.year = published.year
                items.append(work.model_dump())
            except ValueError:
                continue
        if period:
            return items
        if len(cache) >= 128:
            cache.pop(next(iter(cache)), None)
        cache[k] = (time.monotonic(), items)
        return items


def identifier(query):
    q = unquote(query.strip()).rstrip("/")
    m = re.search(r"10\.\d{4,9}/[^\s?#]+", q, re.IGNORECASE)
    if m:
        return m[0].lower(), ["Crossref", "OpenAlex", "Semantic Scholar"]
    m = re.fullmatch(
        r"(?:(?:https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/)|arxiv:\s*)?((?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?)(?:\.pdf)?",
        q,
        re.IGNORECASE,
    )
    if m:
        return "arXiv:" + m[1], ["arXiv"]
    m = re.fullmatch(
        r"(?:PMID:\s*|https?://pubmed.ncbi.nlm.nih.gov/)(\d+)", q, re.IGNORECASE
    )
    if m:
        return "PMID:" + m[1], ["PubMed"]
    for pat, src in [(r"W\d+", "OpenAlex"), (r"[0-9a-f]{40}", "Semantic Scholar")]:
        if re.fullmatch(pat, q.split("/")[-1]):
            return q.split("/")[-1], [src]
    return query, []


def search(queries, sources, period=None):
    jobs = {}
    for term in queries:
        q, specific = identifier(term)
        for s in dict.fromkeys(specific or sources or SOURCES):
            if s in SOURCES:
                jobs[pool.submit(fetch, s, q, period)] = s
    done, _ = wait(jobs, timeout=15)
    results = []
    warnings = {}
    for job, s in jobs.items():
        if job not in done:
            warnings[s] = "超时"
            job.cancel()
            continue
        try:
            results += job.result()
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            warnings[s] = "请求限流" if code == 429 else f"HTTP {code}"
        except (
            httpx.HTTPError,
            ParseError,
            DefusedXmlException,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
        ) as exc:
            logger.warning("Source %s unavailable (%s)", s, type(exc).__name__)
            warnings[s] = "连接或解析失败"
    words = set(re.findall(r"\w{2,}", " ".join(queries).lower()))

    def rank(p):
        title = p["title"].lower()
        abstract = p["abstract"].lower()
        return (
            sum(4 * (w in title) + (w in abstract) for w in words)
            + 0.5 * len(p["sources"])
            + 1.25 * bool(p["pdf"])
            + 5 * any(title == q.casefold() for q in queries)
            + min(0.5, (p["citations"] or 0) / 10000)
            + (p["year"] or 0) / 100000
            + (
                3
                * (Date.fromisoformat(p["date"]) - period[0]).days
                / max(1, (period[1] - period[0]).days)
                if period
                else 0
            )
        )

    return sorted(merge(results), key=rank, reverse=True), warnings
