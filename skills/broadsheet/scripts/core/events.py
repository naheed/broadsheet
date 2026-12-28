"""Find articles from different feeds that report the same event, so they can be read together."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from core.metrics import STOPWORDS

# Titles this alike are the same article, published twice.
SAME_TITLE = 0.7
# Two reports of one event share at least this many title words, names and figures, and this share of the shorter list.
MIN_SHARED = 3
MIN_SHARE = 0.25
# A name in more than this share of the articles says nothing about one event.
COMMON_SHARE = 0.15
MAX_GROUP = 8
# Past this, comparing every pair takes too long for one request.
MAX_COMPARED = 400

_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+|\d[\d,.]*\d|\d")


def _title_words(title: str) -> frozenset[str]:
    return frozenset(w.lower() for w in _WORD.findall(title) if w.lower() not in STOPWORDS)


def _stem(word: str) -> str:
    """Drop a possessive or plural ending, so "Trump's" and "warns" match "Trump" and "warn"."""
    word = re.sub(r"['’]s$", "", word.lower())
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def _key_words(text: str, *, every_word: bool) -> set[str]:
    """Return the names, the short names in capitals, and the figures of two or more digits. With `every_word`, also each word of four letters or more, and a name needs four too."""
    found = set()
    for word in _WORD.findall(text):
        if word[0].isdigit():
            digits = re.sub(r"\D", "", word)
            if len(digits) >= 2:
                found.add(digits)
        elif word.isupper() and len(word) >= 2:
            # A short name in capitals, such as IBM or EU.
            found.add(word.lower())
        elif word.lower() not in STOPWORDS and (len(word) >= 4 if every_word else word[0].isupper() and len(word) >= 3):
            found.add(_stem(word))
    return found


def group_events(items: list[dict[str, Any]]) -> list[list[int]]:
    """Return groups of positions in `items` that report one event from two or more feeds, largest first.

    Each item has `title`, `summary` and `feed`. This is a hint for ordering, so it prefers a missed
    match to a wrong one. The assistant still decides what to merge.
    """
    items = items[:MAX_COMPARED]
    titles = [_title_words(str(it.get("title") or "")) for it in items]
    # A headline is short, so each of its words counts. A summary's first word is capitalized, so it is skipped.
    keys = [
        _key_words(str(it.get("title") or ""), every_word=True)
        | _key_words(" ".join(str(it.get("summary") or "")[:400].split()[1:]), every_word=False)
        for it in items
    ]
    seen_in = Counter(k for ks in keys for k in ks)
    limit = max(3, int(len(items) * COMMON_SHARE))
    keys = [{k for k in ks if seen_in[k] <= limit} for ks in keys]

    parent = list(range(len(items)))
    size = [1] * len(items)

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            if items[a].get("feed") == items[b].get("feed"):
                continue
            shared = keys[a] & keys[b]
            alike = len(shared) >= MIN_SHARED and len(shared) >= MIN_SHARE * min(len(keys[a]), len(keys[b]))
            # Short titles, such as "Weekly links 12", are alike without being the same article.
            if not alike and min(len(titles[a]), len(titles[b])) >= 5:
                alike = len(titles[a] & titles[b]) / len(titles[a] | titles[b]) >= SAME_TITLE
            ra, rb = root(a), root(b)
            if alike and ra != rb and size[ra] + size[rb] <= MAX_GROUP:
                parent[rb] = ra
                size[ra] += size[rb]

    groups: dict[int, list[int]] = {}
    for i in range(len(items)):
        groups.setdefault(root(i), []).append(i)
    found = [g for g in groups.values() if len({items[i].get("feed") for i in g}) >= 2]
    return sorted(found, key=lambda g: (-len({items[i].get("feed") for i in g}), g[0]))
