"""Shared library of the public articles behind stories (stdlib only).

An article is stored under a hash of its address, with nothing about who read it. A reader can only search the
articles that their own past stories link to.
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import re
import time
from typing import Any

from .urls import article_key

COLLECTION = "articles"
# Firestore refuses a document over 1 MiB.
MAX_TEXT_BYTES = 900_000
SEARCH_SECONDS = 4.0
# All searches share these threads, so the server never holds more than 20 articles for them at once.
_READ_BATCH = 5
_search_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="library-search")
PASSAGE_WORDS = 80


def _path(url: str) -> str:
    return f"{COLLECTION}/{hashlib.sha256(article_key(url).encode('utf-8')).hexdigest()}"


class ArticleLibrary:
    def __init__(self, db: Any) -> None:
        self.db = db

    def save(self, articles: list[dict[str, Any]]) -> int:
        """Save each public article that was read in full, replacing an older copy, and return how many.

        Never saves a paid article, or a page that could be personal (see `article._is_public_copy`). When a saved
        article is no longer public, keeps its text but hides it from search, until it is read as public again.
        """
        public = [a for a in articles if a["status"] == "read" and a.get("public")]
        closed = [a for a in articles if a["status"] in ("read", "paid", "disallowed") and a not in public]
        if public or closed:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(self._write, public))
                list(pool.map(self._hide, closed))
        return len(public)

    def saved_at(self, urls: list[str]) -> dict[str, str]:
        """Return when each of `urls` was last saved, without its text. Leaves out hidden and missing articles."""
        paths = {url: _path(url) for url in urls}
        docs = self.db.batch_get_docs(list(paths.values()), fields=["fetched_at", "hidden"])
        return {
            url: docs[path]["fetched_at"] for url, path in paths.items() if path in docs and not docs[path].get("hidden")
        }

    def _write(self, article: dict[str, Any]) -> None:
        self.db.set_doc(
            _path(article["url"]),
            {
                "url": article_key(article["url"]),
                "title": article["title"],
                "text": article["text"].encode("utf-8")[:MAX_TEXT_BYTES].decode("utf-8", "ignore"),
                "fetched_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            },
        )

    def _hide(self, article: dict[str, Any]) -> None:
        path = _path(article["url"])
        saved = self.db.get_doc(path)
        if saved and not saved.get("hidden"):
            self.db.set_doc(path, {**saved, "hidden": True})

    def search(self, urls: list[str], terms: list[str], *, seconds: float = SEARCH_SECONDS) -> tuple[dict[str, str], bool]:
        """Return the matching passage of each saved article, by `article_key`, and whether there was time for all.

        Articles are read in the order of `urls`. Only the passages are kept, so a long history doesn't fill memory.
        """
        paths = list(dict.fromkeys(_path(u) for u in urls)) if terms else []
        deadline = time.monotonic() + seconds

        def search_batch(batch: list[str]) -> dict[str, str] | None:
            if time.monotonic() >= deadline:
                return None
            docs = self.db.batch_get_docs(batch).values()
            return {doc["url"]: passage for doc in docs if not doc.get("hidden") and (passage := find_passage(doc, terms))}

        batches = [paths[i : i + _READ_BATCH] for i in range(0, len(paths), _READ_BATCH)]
        results = list(_search_pool.map(search_batch, batches))
        found = {url: passage for result in results if result for url, passage in result.items()}
        return found, all(result is not None for result in results)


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
