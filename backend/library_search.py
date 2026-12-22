"""Fast, provider-independent ranking for the local paper library.

SQLite installations need useful full-text search without requiring a separate
search service.  This is a weighted BM25-style ranker over the already stored
metadata and extracted text.  PostgreSQL still benefits from its native index
for candidate filtering, while the final ranking and snippets remain the same.
"""

import re

from sqlalchemy.orm import undefer

from .store import Paper


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._:/-]{1,}|[\u4e00-\u9fff]", re.IGNORECASE)


def tokens(value: str) -> list[str]:
    raw = [item.lower() for item in TOKEN_RE.findall(value or "")]
    result: list[str] = []
    for item in raw:
        if item not in result:
            result.append(item)
    # Keep the full phrase as an exact-match feature for Chinese and identifiers.
    phrase = " ".join((value or "").lower().split())
    if phrase and phrase not in result:
        result.append(phrase)
    return result[:32]


def _field_text(paper: Paper) -> dict[str, str]:
    info = paper.info or {}
    return {
        "标题": str(info.get("title") or ""),
        "作者": " ".join(str(item) for item in info.get("authors") or []),
        "摘要": str(info.get("abstract") or ""),
        "期刊": str(info.get("venue") or ""),
        "正文": str(paper.index_text or ""),
        "笔记": str(paper.notes or ""),
        "标注": " ".join(str(item.get("text") or "") + " " + str(item.get("comment") or "") for item in paper.marks or []),
        "标识符": " ".join(str(info.get(key) or "") for key in ("doi", "arxiv", "pmid", "url")),
    }


def _snippet(value: str, terms: list[str]) -> str:
    compact = " ".join(value.split())
    if not compact:
        return ""
    lower = compact.lower()
    positions = [lower.find(term) for term in terms if len(term) > 1 and lower.find(term) >= 0]
    start = max(0, (min(positions) if positions else 0) - 70)
    end = min(len(compact), start + 220)
    prefix = "…" if start else ""
    suffix = "…" if end < len(compact) else ""
    return prefix + compact[start:end] + suffix


def rank(query: str, papers: list[Paper]) -> list[dict]:
    terms = tokens(query)
    if not terms:
        return [paper.view() for paper in papers]
    ranked: list[tuple[float, Paper, set[str], str]] = []
    weights = {"标题": 12.0, "作者": 7.0, "摘要": 4.0, "期刊": 3.0, "正文": 1.7, "笔记": 3.5, "标注": 2.5, "标识符": 10.0}
    phrase = " ".join(query.lower().split())
    for paper in papers:
        fields = _field_text(paper)
        score = 0.0
        matched: set[str] = set()
        best_text = ""
        exact_text = ""
        for name, value in fields.items():
            lowered = value.lower()
            if phrase and len(phrase) > 1 and phrase in lowered:
                score += weights[name] * 2.5
                matched.add(name)
                if not exact_text:
                    exact_text = value
            field_hits = 0
            for term in terms:
                if len(term) < 2:
                    continue
                count = lowered.count(term)
                if count:
                    field_hits += min(count, 4)
            if field_hits:
                score += weights[name] * (1 + min(field_hits, 5) * 0.18)
                matched.add(name)
                if not best_text:
                    best_text = value
        if score <= 0:
            continue
        score += min(3.0, (paper.info.get("citations") or 0) / 10000)
        # A short token in the title shouldn't mask an exact phrase on a scanned page.
        snippet = _snippet(exact_text, [phrase]) if exact_text else _snippet(best_text, terms)
        ranked.append((score, paper, matched, snippet))
    ranked.sort(key=lambda row: (row[0], row[1].updated), reverse=True)
    result = []
    for score, paper, matched, snippet in ranked:
        item = paper.view()
        item["search"] = {
            "score": round(score, 3),
            "fields": sorted(matched),
            "snippet": snippet,
        }
        result.append(item)
    return result


def query_papers(db, query: str) -> list[dict]:
    papers = db.query(Paper).options(undefer(Paper.index_text)).order_by(Paper.updated.desc()).all()
    return rank(query, papers)
