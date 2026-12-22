"""Extract recent digest editions from a public Gemini shared conversation URL or HTML."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any

from core.schema import (
    DEFAULT_PUBLICATION,
    DEFAULT_READER_LENS,
    DEFAULT_SUBTITLE,
    build_bundle,
)
from ingest.markdown_adapter import parse_markdown_edition

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch_share_html(url: str, timeout: int = 30) -> str:
    """Fetch public Gemini share HTML, preferring curl (HTTP/2) for streamed SSR payloads."""
    if shutil.which("curl"):
        res = subprocess.run(
            ["curl", "-sSL", "--max-time", str(timeout), "-A", DEFAULT_UA, url],
            capture_output=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout.decode("utf-8", errors="replace")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def extract_turns_from_html(html_text: str) -> tuple[str, list[dict[str, Any]]]:
    scripts = list(re.finditer(r"<script[^>]*>(.*?)</script>", html_text, re.S))
    chunks: list[str] = []
    for m in scripts:
        body = m.group(1)
        if '"sharedConversation:' in body and '"chunk"' in body:
            try:
                obj = json.loads(body)
            except json.JSONDecodeError:
                continue
            for ev in obj.get("events", []):
                if ev.get("kind") == "chunk" and isinstance(ev.get("chunk"), str):
                    chunks.append(ev["chunk"])

    if not chunks:
        raise RuntimeError(
            "Could not locate sharedConversation payload in HTML. "
            "Ensure the input is a public Gemini share URL or saved share page."
        )

    data = json.loads("".join(chunks))
    conv = data[0]["data"]["viewer"]["rpcs"]["getSharedConversation"]["sharedConversation"]
    title = (conv.get("landingPageMetadata") or {}).get("title") or "Daily Digest"
    turns = ((conv.get("content") or {}).get("conversation") or {}).get("turns") or []
    return title, turns


def _turn_markdown(turn: dict[str, Any]) -> str:
    resp = turn.get("response") or {}
    for mr in resp.get("modelResponses") or []:
        tr = mr.get("textResponse") or {}
        if isinstance(tr.get("text"), str) and tr["text"].strip():
            return tr["text"]
    spr = resp.get("selectedParsedResponse") or {}
    parts = [
        c["text"]
        for c in spr.get("constrainedChildren") or []
        if isinstance(c, dict) and isinstance(c.get("text"), str)
    ]
    return "\n\n".join(parts)


def _is_digest_turn(md: str) -> bool:
    return bool(re.search(r"(?m)^#{1,3}\s+1\.\s+", md)) and (
        "TL;DR" in md or "Why It Matters" in md or "The Brief" in md
    )


def ingest_gemini_share(
    source: str,
    *,
    count: int = 5,
    publication: str = DEFAULT_PUBLICATION,
    subtitle: str = DEFAULT_SUBTITLE,
    reader_lens: str = DEFAULT_READER_LENS,
) -> dict[str, Any]:
    """Fetch and convert the latest `count` editions from a Gemini share URL or HTML file."""
    if source.startswith(("http://", "https://")):
        html_text = fetch_share_html(source)
        source_url = source
    else:
        html_text = Path(source).read_text(encoding="utf-8", errors="replace")
        source_url = ""

    title, turns = extract_turns_from_html(html_text)
    editions: list[dict[str, Any]] = []

    for idx in range(len(turns) - 1, -1, -1):
        md = _turn_markdown(turns[idx])
        if not _is_digest_turn(md):
            continue
        editions.append(
            parse_markdown_edition(
                md,
                issue_number=idx,
                timestamp_iso=turns[idx].get("timestamp"),
                edition_title=title,
            )
        )
        if len(editions) >= count:
            break

    if not editions:
        raise RuntimeError("No structured digest turns found in shared conversation.")

    return build_bundle(
        editions,
        publication=publication,
        subtitle=subtitle,
        reader_lens=reader_lens,
        source_kind="gemini-share",
        source_title=title,
        source_url=source_url,
        total_turns_in_archive=len(turns),
    )
