"""Shared library of the public articles behind stories (stdlib only).

An article is stored under a hash of its address, with nothing about who read it. A reader can only search the
articles that their own past stories link to.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import re
from typing import Any

from .urls import article_key

COLLECTION = "articles"
# Firestore refuses a document over 1 MiB.
MAX_TEXT_BYTES = 900_000
# Keeps a search of a long history to a few seconds. The newest stories come first.
MAX_SEARCHED = 400
_READ_BATCH = 50
PASSAGE_WORDS = 80


def _path(url: str) -> str:
    return f"{COLLECTION}/{hashlib.sha256(article_key(url).encode('utf-8')).hexdigest()}"


class ArticleLibrary:
    def __init__(self, db: Any) -> None:
        self.db = db

    def save(self, articles: list[dict[str, Any]]) -> int:
        """Save each public article that was read in full, replacing an older copy. Never saves a paid one."""
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        docs = [
            (
                _path(a["url"]),
                {
                    "url": article_key(a["url"]),
                    "title": a["title"],
                    "text": a["text"].encode("utf-8")[:MAX_TEXT_BYTES].decode("utf-8", "ignore"),
                    "fetched_at": now,
                },
            )
            for a in articles
            if a.get("status") == "read"
        ]
        if docs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(docs))) as pool:
                list(pool.map(lambda doc: self.db.set_doc(*doc), docs))
        return len(docs)

    def load(self, urls: list[str]) -> dict[str, dict[str, Any]]:
        """Return the saved articles for up to MAX_SEARCHED of `urls`, keyed by `article_key`."""
        paths = list(dict.fromkeys(_path(u) for u in urls))[:MAX_SEARCHED]
        batches = [paths[i : i + _READ_BATCH] for i in range(0, len(paths), _READ_BATCH)]
        if not batches:
            return {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(batches)) as pool:
            return {doc["url"]: doc for found in pool.map(self.db.batch_get_docs, batches) for doc in found.values()}


def find_passage(article: dict[str, Any], terms: list[str]) -> str:
    """Return the part of an article that best matches `terms`, or "" when the article lacks one of them."""
    text = str(article.get("text") or "")
    patterns = [re.compile(r"(?<![a-z0-9])" + re.escape(t[:-1] if len(t) > 4 and t.endswith("s") else t), re.I) for t in terms]
    title = str(article.get("title") or "")
    if not patterns or not all(p.search(text) or p.search(title) for p in patterns):
        return ""
    best = max(text.split("\n\n"), key=lambda part: sum(1 for p in patterns if p.search(part)))
    words = best.split()
    if len(words) <= PASSAGE_WORDS:
        return " ".join(words)
    first = min(m.start() for m in (p.search(best) for p in patterns) if m) if any(p.search(best) for p in patterns) else 0
    start = min(max(0, len(best[:first].split()) - PASSAGE_WORDS // 4), len(words) - PASSAGE_WORDS)
    cut = " ".join(words[start : start + PASSAGE_WORDS])
    return ("… " if start else "") + cut + (" …" if start + PASSAGE_WORDS < len(words) else "")
