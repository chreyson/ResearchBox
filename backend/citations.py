"""Citation formatting helpers for library exports.

The metadata in ResearchBox is intentionally provider-neutral.  These helpers
keep citation formatting deterministic and avoid asking a model to invent
bibliographic fields.
"""

import re
import unicodedata
from collections.abc import Iterable


def _clean(value) -> str:
    return " ".join(str(value or "").replace("\n", " ").split()).strip()


def _authors(info: dict) -> list[str]:
    values = info.get("authors") or []
    if isinstance(values, str):
        values = [values]
    return [_clean(value) for value in values if _clean(value)]


def _year(info: dict) -> str:
    value = info.get("year") or info.get("date") or ""
    match = re.search(r"\d{4}", str(value))
    return match.group(0) if match else ""


def _slug(value: str) -> str:
    value = unicodedata.normalize("NFKD", _clean(value)).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", value.lower())
    return "".join(words[:3]) or "paper"


def citation_key(info: dict, index: int = 0) -> str:
    authors = _authors(info)
    first = _slug(authors[0].split()[-1] if authors else "")
    year = _year(info) or "n.d."
    title = _slug(info.get("title", ""))
    key = f"{first}{year}{title[:24]}" if first else f"paper{year}{title[:24]}"
    return re.sub(r"[^A-Za-z0-9._-]", "", key) or f"paper{index + 1}"


def _escape_bib(value: str) -> str:
    return _clean(value).replace("\\", r"\\").replace("{", r"\\{").replace("}", r"\\}")


def as_bibtex(info: dict, index: int = 0) -> str:
    fields: list[tuple[str, str]] = []
    title = _clean(info.get("title"))
    authors = _authors(info)
    year = _year(info)
    venue = _clean(info.get("venue"))
    doi = _clean(info.get("doi"))
    url = _clean(info.get("url"))
    arxiv = _clean(info.get("arxiv"))
    if title:
        fields.append(("title", title))
    if authors:
        fields.append(("author", " and ".join(authors)))
    if year:
        fields.append(("year", year))
    if venue:
        fields.append(("journal", venue))
    if doi:
        fields.append(("doi", doi.removeprefix("https://doi.org/")))
    if arxiv and not doi:
        fields.append(("eprint", arxiv.removeprefix("arXiv:")))
        fields.append(("archivePrefix", "arXiv"))
    if url:
        fields.append(("url", url))
    body = ",\n".join(f"  {key} = {{{_escape_bib(value)}}}" for key, value in fields)
    return f"@article{{{citation_key(info, index)},\n{body}\n}}"


def _ris_author(author: str) -> str:
    parts = author.split()
    if len(parts) < 2:
        return author
    return f"{parts[-1]}, {' '.join(parts[:-1])}"


def as_ris(info: dict) -> str:
    authors = _authors(info)
    lines = ["TY  - JOUR", f"TI  - {_clean(info.get('title'))}"]
    for author in authors:
        lines.append(f"AU  - {_ris_author(author)}")
    year = _year(info)
    if year:
        lines.append(f"PY  - {year}")
    venue = _clean(info.get("venue"))
    if venue:
        lines.append(f"JO  - {venue}")
    doi = _clean(info.get("doi"))
    if doi:
        lines.append(f"DO  - {doi.removeprefix('https://doi.org/')}")
    url = _clean(info.get("url"))
    if url:
        lines.append(f"UR  - {url}")
    abstract = _clean(info.get("abstract"))
    if abstract:
        lines.append(f"AB  - {abstract}")
    lines.append("ER  -")
    return "\n".join(lines)


def as_json(info: dict) -> dict:
    return {
        "title": _clean(info.get("title")),
        "authors": _authors(info),
        "year": _year(info) or None,
        "venue": _clean(info.get("venue")),
        "doi": _clean(info.get("doi")),
        "arxiv": _clean(info.get("arxiv")),
        "pmid": _clean(info.get("pmid")),
        "url": _clean(info.get("url")),
        "abstract": _clean(info.get("abstract")),
    }


def render(items: Iterable[dict], fmt: str) -> str | list[dict]:
    rows = list(items)
    if fmt == "json":
        return [as_json(item) for item in rows]
    if fmt == "ris":
        return "\n\n".join(as_ris(item) for item in rows) + ("\n" if rows else "")
    return "\n\n".join(as_bibtex(item, index) for index, item in enumerate(rows)) + ("\n" if rows else "")
