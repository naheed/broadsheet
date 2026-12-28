"""What an assistant sent for an issue, unchanged, beside what Broadsheet showed (stdlib only).

Each kept tool call is one record under `users/{uid}/issue_originals`. It holds the email passages that the
assistant sent, so it is never logged, sent to a model, or used for anything shared between readers.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from typing import Any

from .history import parse_day

COLLECTION = "issue_originals"
KEEP_DAYS = 90
# The calls that carry an issue's content. The reader's other calls only repeat a story that is already kept.
KEPT_TOOLS = frozenset(
    {
        "broadsheet_build",
        "broadsheet_ingest_markdown",
        "broadsheet_ingest_rss",
        "broadsheet_render",
        "broadsheet_commit_issue",
    }
)
# Marks when a reader last cleared their originals, so a save that is still running can't bring one back.
CLEARED_ID = "cleared"
CLEARED_HOURS = 1
MAX_DOCS_PER_READER = 500
MAX_REMOVED_PER_SAVE = 20
# At most 4 bytes a character, so a part stays under Firestore's limit of 1 MiB for a document.
PART_CHARS = 200_000
CONTENT_FIELDS = ("received", "fetched", "presented")
DETAIL_FIELDS = (
    "id",
    "tool",
    "app",
    "server_version",
    "received_at",
    "expires_at",
    "issue_id",
    "headlines",
    "editor_status",
    "warnings",
    "error",
)


def to_json(value: Any) -> str:
    """Return `value` as JSON text that can be stored, even when it holds half of a character pair."""
    text = json.dumps(value, ensure_ascii=False)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return json.dumps(value)
    return text


def headlines_of(bundle: Any) -> list[str]:
    editions = bundle.get("editions") if isinstance(bundle, dict) else None
    stories = [st for ed in editions or [] if isinstance(ed, dict) for st in ed.get("stories") or []]
    return [str(st.get("headline") or "")[:200] for st in stories if isinstance(st, dict)][:50]


def _iso(when: dt.datetime) -> str:
    return when.isoformat().replace("+00:00", "Z")


class OriginalStore:
    """The kept calls of each reader. Callers check the reader ID first."""

    def __init__(self, db: Any, timestamp_type: type[str]) -> None:
        self.db = db
        self._timestamp = timestamp_type

    def save(self, uid: str, content: dict[str, str], details: dict[str, Any], *, now: dt.datetime) -> bool:
        """Keep one call, and return True when it is the reader's first. `content` holds JSON texts by field name."""
        base = f"users/{uid}/{COLLECTION}"
        cleared = self.db.get_doc(f"{base}/{CLEARED_ID}")
        expires = _iso(now + dt.timedelta(days=KEEP_DAYS))
        record_id = f"{now:%Y%m%dT%H%M%S%f}-{secrets.token_hex(3)}"
        text = json.dumps(content, ensure_ascii=False)
        parts = [text[i : i + PART_CHARS] for i in range(0, len(text), PART_CHARS)]
        # The first part goes last, so a record that can be found is always complete.
        for number in range(len(parts), 0, -1):
            doc = {"uid": uid, "content": parts[number - 1], "expires_at": expires, "ttl_at": self._timestamp(expires)}
            if number == 1:
                doc.update(details, id=record_id, received_at=_iso(now), parts=len(parts))
            self.db.set_doc(f"{base}/{record_id if number == 1 else f'{record_id}.{number}'}", doc)
        if self.db.get_doc(f"{base}/{CLEARED_ID}") != cleared:
            for number in range(1, len(parts) + 1):
                self.db.delete_doc(f"{base}/{record_id if number == 1 else f'{record_id}.{number}'}")
            return False
        return self._tidy(base, record_id, now=now)

    def mark_cleared(self, uid: str, *, now: dt.datetime) -> None:
        """Make saves that are still running undo themselves. Call it before `clear`."""
        expires = _iso(now + dt.timedelta(hours=CLEARED_HOURS))
        marker = {"uid": uid, "mark": secrets.token_hex(8), "expires_at": expires, "ttl_at": self._timestamp(expires)}
        self.db.set_doc(f"users/{uid}/{COLLECTION}/{CLEARED_ID}", marker)

    def clear(self, uid: str) -> int:
        """Delete every record of this reader, and return how many documents that was."""
        base = f"users/{uid}/{COLLECTION}"
        ids = [doc_id for doc_id, _ in self.db.list_docs(base, page_size=300, fields=["uid"]) if doc_id != CLEARED_ID]
        return sum(1 for doc_id in ids if self.db.delete_doc(f"{base}/{doc_id}"))

    def _tidy(self, base: str, record_id: str, *, now: dt.datetime) -> bool:
        """Remove expired records and the oldest ones past the limit. The database also removes expired ones itself."""
        docs = self.db.list_docs(base, page_size=300, fields=["expires_at"])
        others = [(doc_id, doc) for doc_id, doc in docs if doc_id.split(".")[0] not in (record_id, CLEARED_ID)]
        expired = [doc_id for doc_id, doc in others if str(doc.get("expires_at") or "") <= _iso(now)]
        current = [doc_id for doc_id, _ in others if doc_id not in set(expired)]
        over = max(0, len(docs) - len(expired) - MAX_DOCS_PER_READER)
        # IDs start with the time, so the oldest come first.
        for doc_id in (expired + sorted(current)[:over])[:MAX_REMOVED_PER_SAVE]:
            self.db.delete_doc(f"{base}/{doc_id}")
        return not others

    def list(
        self, uid: str, *, now: dt.datetime, limit: int = 10, date_from: str = "", date_to: str = ""
    ) -> list[dict[str, Any]]:
        """Return the details of the newest records, without their content."""
        first, last = parse_day(date_from, field="date_from"), parse_day(date_to, field="date_to")
        found = [
            {k: doc[k] for k in DETAIL_FIELDS if doc.get(k)}
            for _, doc in self.db.list_docs(f"users/{uid}/{COLLECTION}", page_size=300, fields=list(DETAIL_FIELDS))
            if doc.get("tool") and str(doc.get("expires_at") or "") > _iso(now)
        ]
        found = [
            d for d in found if (not first or d["received_at"][:10] >= first) and (not last or d["received_at"][:10] <= last)
        ]
        return sorted(found, key=lambda d: d["id"], reverse=True)[:limit]

    def get(self, uid: str, record_id: str, *, now: dt.datetime) -> dict[str, Any]:
        """Return one record with its content."""
        path = f"users/{uid}/{COLLECTION}/{record_id}"
        doc = self.db.get_doc(path)
        if not doc or not doc.get("tool") or str(doc.get("expires_at") or "") <= _iso(now):
            raise ValueError("No original has this ID. List them with kind='originals'.")
        text = str(doc["content"])
        for number in range(2, int(doc.get("parts") or 1) + 1):
            part = self.db.get_doc(f"{path}.{number}")
            if not part:
                raise ValueError("This original is incomplete, because part of it has expired.")
            text += str(part["content"])
        content = json.loads(text)
        return {
            **{k: doc[k] for k in DETAIL_FIELDS if doc.get(k)},
            **{k: json.loads(content[k]) for k in CONTENT_FIELDS if content.get(k)},
        }
