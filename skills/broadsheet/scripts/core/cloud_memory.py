"""Zero-dependency Firestore REST API v1 client and user-partitioned cloud reading memory.

Designed for Cloud Run (`--no-build --base-image=python313`) with ZERO external packages
and ZERO `sqlite3` imports. Authenticates via Google Cloud Metadata Server short-lived
tokens in production, and includes an exact `InMemoryFirestoreClient` for hermetic tests.

Strict privacy invariant:
  - Partitioned strictly under `users/{uid}/...` with path-traversal rejection.
  - Stores only profile preferences, `last_seen_at`, one-way SHA-256 hashes of digested
    external source IDs, canonical public URL hashes, concise verified summaries, saved
    dispatches, Story Arc milestones, story history (delivered stories in full for 90 days,
    then one short line each), and what assistants sent for each issue (`core/originals.py`,
    90 days).
  - Supports 1-click full user data deletion (`delete_all_user_data`).
"""

from __future__ import annotations

import datetime as dt
import functools
import hashlib
import html as html_lib
import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable

from .clean import clean_bundle_text, clean_story_text
from .history import (
    HISTORY_KINDS,
    expires_at,
    is_expired,
    parse_day,
    query_terms,
    search_root,
    recent_headlines,
    search_stories,
    short_line,
    stories_from_bundle,
    story_from_snapshot,
)
from .library import ArticleLibrary
from .originals import COLLECTION as ORIGINALS, OriginalStore
from .profile import (
    DEFAULT_PROFILE,
    compute_catchup_window,
    validate_priority_sources,
)
from .repeats import story_read_keys
from .sanitize import is_safe_http_url
from .schema import normalize_access, slugify_arc_id
from .urls import article_hash, is_unstorable_url, publisher_from_url, unwrap_url

SEEN_TTL_DAYS = 180
MAX_RSS_FEEDS = 100
MAX_PRIORITY_SOURCES = 30
MAX_WRITE_ATTEMPTS = 8
MAX_READ_MARKS_PER_CALL = 40
# Read marks are kept as one-way hashes beside the digested message IDs, under their own kind.
READ_KIND = "read"
# Sources that each keep their own place, because a reader's apps don't all have the same ones.
TRACKED_SOURCES = ("gmail", "outlook", "feeds")
_SOURCE_NAMES = {"rss": "feeds", "atom": "feeds", "feed": "feeds"}
_UID_RE = re.compile(r"^[A-Za-z0-9_-]{4,128}$")
_DOC_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_TAG_RE = re.compile(r"<[^>]+>")
_INJECTION_RE = re.compile(
    r"(?i)(?:ignore\s+(?:all\s+|previous\s+)?instructions|"
    r"reveal\s+(?:the\s+)?system\s+prompt|"
    r"system\s*:\s*(?:dump|override|exfiltrate|ignore)|"
    r"assistant\s*:\s*ignore|"
    r"<\s*/?\s*system\s*>)"
)
_VALID_ARC_STATUSES = ("active", "dormant", "resolved", "archived")
_VALID_MILESTONE_KINDS = ("origin", "update", "reversal", "resolution")


def _utc_now(timestamp_iso: str | None = None) -> dt.datetime:
    if timestamp_iso:
        try:
            parsed = dt.datetime.fromisoformat(str(timestamp_iso).strip().replace("Z", "+00:00"))
            return parsed.replace(tzinfo=dt.timezone.utc) if parsed.tzinfo is None else parsed.astimezone(dt.timezone.utc)
        except ValueError:
            pass
    return dt.datetime.now(dt.timezone.utc)


def _utc_iso(timestamp_iso: str | None = None) -> str:
    return _utc_now(timestamp_iso).isoformat().replace("+00:00", "Z")


def _expires_iso(timestamp_iso: str | None = None, *, days: int = SEEN_TTL_DAYS) -> str:
    return (_utc_now(timestamp_iso) + dt.timedelta(days=days)).isoformat().replace("+00:00", "Z")


def _parse_utc_dt(timestamp_iso: str | None) -> dt.datetime | None:
    s = str(timestamp_iso or "").strip()
    if not s:
        return None
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=dt.timezone.utc) if parsed.tzinfo is None else parsed.astimezone(dt.timezone.utc)
    except ValueError:
        return None


def _ts_cmp(a: str, b: str) -> int:
    """Compare two ISO-8601 timestamps chronologically (handles mixed fractional-second precision)."""
    da = _parse_utc_dt(a)
    db = _parse_utc_dt(b)
    if da is not None and db is not None:
        if da < db:
            return -1
        if da > db:
            return 1
        return 0
    if da is not None:
        return 1
    if db is not None:
        return -1
    sa, sb = str(a or ""), str(b or "")
    return -1 if sa < sb else (1 if sa > sb else 0)


def _ts_max(a: str, b: str) -> str:
    if not a:
        return b
    if not b:
        return a
    return a if _ts_cmp(a, b) >= 0 else b


def _ts_min(a: str, b: str) -> str:
    if not a:
        return b
    if not b:
        return a
    return a if _ts_cmp(a, b) <= 0 else b


def _retry_conflicts(method: Callable[..., Any]) -> Callable[..., Any]:
    """Run a read-then-write method again when another app changed the document in between."""

    @functools.wraps(method)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        for attempt in range(MAX_WRITE_ATTEMPTS):
            try:
                return method(*args, **kwargs)
            except (PreconditionFailedError, DocumentAlreadyExistsError):
                if attempt == MAX_WRITE_ATTEMPTS - 1:
                    raise
                time.sleep(random.uniform(0.02, 0.05 * (attempt + 1)))

    return wrapper


def tracked_sources(names: Any) -> set[str]:
    """Return the sources in `names` that keep their own place. Other names are ignored."""
    found = (str(n or "").strip().lower() for n in (names or []))
    return {_SOURCE_NAMES.get(n, n) for n in found} & set(TRACKED_SOURCES)


def _source_checks(doc: dict[str, Any] | None) -> dict[str, str]:
    """Return when each source was last checked, for a stored profile document."""
    doc = doc or {}
    if isinstance(doc.get("source_checks"), dict):
        return {k: str(v) for k, v in doc["source_checks"].items() if k in TRACKED_SOURCES and v}
    # Profiles saved before sources were tracked have one time for everything.
    last = str(doc.get("last_seen_at") or "")
    return {k: last for k in TRACKED_SOURCES} if last else {}


def _gmail_choice(doc: dict[str, Any] | None) -> bool | None:
    """Return the reader's answer on whether a catch-up may search their connected Gmail, or None if they haven't said.

    Past Gmail checks don't count as an answer, because profiles from before sources were tracked have one time for
    every source.
    """
    choice = (doc or {}).get("use_gmail")
    return choice if isinstance(choice, bool) else None


def _feed_id(url: str) -> str:
    return hashlib.sha256(str(url).encode("utf-8")).hexdigest()[:32]


def _feed_key(url: str) -> str:
    parts = urllib.parse.urlsplit(unwrap_url(str(url or "")))
    return parts._replace(scheme=parts.scheme.lower(), netloc=parts.netloc.lower()).geturl().rstrip("/")


def _article_keys(source_id: Any) -> list[str]:
    """Return the read-mark keys of an article link, or none for a message ID."""
    sid = str(source_id or "").strip()
    return story_read_keys({"links": [{"url": sid}]}) if "://" in sid else []


def _share_issues(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Return `new`, held by every issue that has the story. One that never had an issue ID keeps none."""
    merged = {k: v for k, v in new.items() if k != "issues"}
    if old.get("issues") and new.get("issues"):
        merged["issues"] = list(dict.fromkeys([*old["issues"], *new["issues"]]))
    return merged


def _is_current(doc: dict[str, Any] | None, now_iso: str) -> bool:
    """Return True for a stored document that hasn't expired. Firestore can take a while to remove one."""
    return bool(doc) and (not doc.get("expires_at") or str(doc["expires_at"]) > now_iso)


def _strip_html(raw: str) -> str:
    text = _TAG_RE.sub(" ", str(raw or ""))
    return " ".join(html_lib.unescape(text).split()).strip()


def _truncate_words(text: str, max_words: int = 30) -> str:
    words = str(text or "").split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]) + "..."


def _format_short_date(raw_date: str) -> str:
    s = str(raw_date or "").strip()
    if len(s) >= 10:
        try:
            d = dt.date.fromisoformat(s[:10])
            return f"{d.strftime('%b')} {d.day}"
        except ValueError:
            pass
    return s[:20]


def _build_arc_label(milestones: list[dict[str, Any]]) -> str:
    n = len(milestones)
    if n <= 0:
        return ""
    count_str = "1 update" if n == 1 else f"{n} updates"
    parsed: list[dt.date] = []
    for m in milestones:
        ev = str(m.get("event_date") or m.get("date") or "").strip()
        if len(ev) >= 10:
            try:
                parsed.append(dt.date.fromisoformat(ev[:10]))
            except ValueError:
                pass
    if not parsed:
        dates = [str(m.get("date") or "").strip() for m in milestones if str(m.get("date") or "").strip()]
        if not dates:
            return count_str
        if len(dates) == 1 or dates[0] == dates[-1]:
            return f"{count_str} · {dates[0]}"
        return f"{count_str} · {dates[0]}–{dates[-1]}"
    first, last = parsed[0], parsed[-1]
    if first == last:
        return f"{count_str} · {first.strftime('%b')} {first.day}"
    if first.year == last.year and first.month == last.month:
        return f"{count_str} · {first.strftime('%b')} {first.day}–{last.day}"
    return f"{count_str} · {first.strftime('%b')} {first.day}–{last.strftime('%b')} {last.day}"


def canonical_url_hash(url: str) -> str:
    cleaned = unwrap_url(str(url or ""))
    if not is_safe_http_url(cleaned) or is_unstorable_url(cleaned):
        return ""
    return article_hash(cleaned)


def canonical_source_hash(source_id: str, source_kind: str = "gmail") -> str:
    sid = str(source_id or "").strip()
    if not sid:
        return ""
    kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
    return hashlib.sha256(f"{kind}:{sid}".encode("utf-8")).hexdigest()[:16]


def validate_uid(uid: str) -> str:
    val = str(uid or "").strip()
    if not _UID_RE.fullmatch(val):
        raise ValueError("Invalid user identifier.")
    return val


def _validate_doc_id(doc_id: str) -> str:
    val = str(doc_id or "").strip()
    if not _DOC_ID_RE.fullmatch(val) or val in (".", ".."):
        raise ValueError(f"Invalid document identifier: {doc_id!r}")
    return val


# ---------------------------------------------------------------------------
# Firestore REST v1 typed-value codec
# ---------------------------------------------------------------------------

MAX_STORY_ARCS_PER_USER = 200
MAX_SAVED_DISPATCHES_PER_USER = 500
MAX_IMPORT_ITEMS_PER_CALL = 200
# Story history is grouped into documents. Past this size a new one starts, well under Firestore's 1 MiB limit.
MAX_HISTORY_DOC_BYTES = 400_000
HISTORY_FULL = "delivered_stories"  # one document per issue day, expires on `ttl_at`
HISTORY_LINES = "story_history"  # one document per month, kept until the reader deletes it
LIBRARY_TOTALS = "library_totals"  # one document per day, with numbers only
_HEX16_RE = re.compile(r"^[a-f0-9]{16}$")


class FirestoreTimestamp(str):
    """ISO-8601 UTC string serialized as a Firestore native `timestampValue` (for TTL policies)."""


def to_firestore_value(val: Any) -> dict[str, Any]:
    if val is None:
        return {"nullValue": None}
    if isinstance(val, bool):
        return {"booleanValue": val}
    if isinstance(val, int):
        return {"integerValue": str(val)}
    if isinstance(val, float):
        return {"doubleValue": val}
    if isinstance(val, FirestoreTimestamp):
        return {"timestampValue": str(val)}
    if isinstance(val, str):
        return {"stringValue": val}
    if isinstance(val, (list, tuple)):
        return {"arrayValue": {"values": [to_firestore_value(v) for v in val]}}
    if isinstance(val, dict):
        return {"mapValue": {"fields": {str(k): to_firestore_value(v) for k, v in val.items()}}}
    return {"stringValue": str(val)}


def from_firestore_value(raw: dict[str, Any]) -> Any:
    if not isinstance(raw, dict):
        return None
    if "nullValue" in raw:
        return None
    if "booleanValue" in raw:
        return bool(raw["booleanValue"])
    if "integerValue" in raw:
        return int(raw["integerValue"])
    if "doubleValue" in raw:
        return float(raw["doubleValue"])
    if "stringValue" in raw:
        return str(raw["stringValue"])
    if "timestampValue" in raw:
        return FirestoreTimestamp(str(raw["timestampValue"]))
    if "arrayValue" in raw:
        return [from_firestore_value(v) for v in (raw["arrayValue"].get("values") or [])]
    if "mapValue" in raw:
        return {k: from_firestore_value(v) for k, v in (raw["mapValue"].get("fields") or {}).items()}
    return None


def to_firestore_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {"fields": {str(k): to_firestore_value(v) for k, v in data.items()}}


def from_firestore_doc(doc: dict[str, Any]) -> dict[str, Any]:
    fields = doc.get("fields") if isinstance(doc, dict) else {}
    return {k: from_firestore_value(v) for k, v in (fields or {}).items()}


class FirestoreError(RuntimeError):
    """Raised on Firestore REST API errors."""

    def __init__(self, message: str, *, status: int = 500) -> None:
        super().__init__(message)
        self.status = status


class DocumentAlreadyExistsError(FirestoreError):
    """Raised when `create_doc` encounters an existing document (HTTP 409/400)."""


class PreconditionFailedError(FirestoreError):
    """Raised when an atomic conditional update (`currentDocument.updateTime`) fails."""


class MetadataTokenProvider:
    """Fetches and caches short-lived GCP access tokens from the Cloud Run Metadata Server."""

    METADATA_URL = (
        "http://metadata.google.internal/computeMetadata/v1/"
        "instance/service-accounts/default/token"
    )

    def __init__(self, *, static_token: str | None = None) -> None:
        self._static_token = static_token
        self._lock = threading.Lock()
        self._token = ""
        self._expires_at = 0.0

    def get_token(self) -> str:
        if self._static_token:
            return self._static_token
        now = time.monotonic()
        with self._lock:
            if self._token and now < self._expires_at - 60.0:
                return self._token
            req = urllib.request.Request(
                self.METADATA_URL,
                headers={"Metadata-Flavor": "Google"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=5.0) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                raise FirestoreError(f"Failed to obtain GCP metadata token: {exc}", status=503) from exc
            tok = str(payload.get("access_token") or "")
            ttl = float(payload.get("expires_in") or 300.0)
            if not tok:
                raise FirestoreError("Empty access_token from GCP metadata server", status=503)
            self._token = tok
            self._expires_at = now + max(60.0, ttl)
            return self._token


class RestFirestoreClient:
    """Minimal zero-dependency Firestore REST API v1 client."""

    def __init__(
        self,
        project_id: str,
        database_id: str = "broadsheet-db",
        *,
        token_provider: MetadataTokenProvider | None = None,
        timeout: float = 8.0,
    ) -> None:
        self.project_id = project_id.strip()
        self.database_id = database_id.strip()
        self.base_doc_prefix = f"projects/{self.project_id}/databases/{self.database_id}/documents"
        self.base_url = f"https://firestore.googleapis.com/v1/{self.base_doc_prefix}"
        self.token_provider = token_provider or MetadataTokenProvider()
        self.timeout = timeout

    def _request(
        self,
        method: str,
        url: str,
        *,
        body: dict[str, Any] | None = None,
    ) -> Any:
        token = self.token_provider.get_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "X-Goog-User-Project": self.project_id,
        }
        data_bytes = None
        if body is not None:
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
            if exc.code == 404:
                return None
            if "ALREADY_EXISTS" in err_body:
                raise DocumentAlreadyExistsError(f"Firestore document already exists: {err_body}", status=409) from exc
            if "FAILED_PRECONDITION" in err_body or exc.code in (409, 412):
                raise PreconditionFailedError(f"Firestore precondition failed: {err_body}", status=exc.code) from exc
            raise FirestoreError(f"Firestore HTTP {exc.code}: {err_body}", status=exc.code) from exc
        except Exception as exc:
            raise FirestoreError(f"Firestore request failed: {exc}", status=503) from exc

    @staticmethod
    def _encode_path(path: str) -> str:
        clean = path.strip("/")
        return "/".join(urllib.parse.quote(seg, safe="") for seg in clean.split("/") if seg)

    def get_doc(self, path: str) -> dict[str, Any] | None:
        doc, _ = self.get_doc_with_meta(path)
        return doc

    def get_doc_with_meta(self, path: str) -> tuple[dict[str, Any] | None, str]:
        url = f"{self.base_url}/{self._encode_path(path)}"
        res = self._request("GET", url)
        if res is None:
            return None, ""
        return from_firestore_doc(res), str(res.get("updateTime") or "")

    def set_doc(self, path: str, data: dict[str, Any]) -> None:
        url = f"{self.base_url}/{self._encode_path(path)}"
        self._request("PATCH", url, body=to_firestore_fields(data))

    def create_doc(self, path: str, data: dict[str, Any]) -> None:
        url = f"{self.base_url}/{self._encode_path(path)}?currentDocument.exists=false"
        self._request("PATCH", url, body=to_firestore_fields(data))

    def update_doc_if_unmodified(self, path: str, data: dict[str, Any], *, update_time: str) -> None:
        """Atomically overwrite a document only if its server updateTime still matches `update_time`."""
        ts = str(update_time or "").strip()
        if not ts:
            raise PreconditionFailedError("Missing update_time precondition.", status=400)
        enc_ts = urllib.parse.quote(ts, safe="")
        url = f"{self.base_url}/{self._encode_path(path)}?currentDocument.updateTime={enc_ts}"
        res = self._request("PATCH", url, body=to_firestore_fields(data))
        if res is None:
            raise PreconditionFailedError(f"Firestore document no longer exists: {path}", status=404)

    def delete_doc(self, path: str) -> bool:
        url = f"{self.base_url}/{self._encode_path(path)}"
        res = self._request("DELETE", url)
        return res is not None

    def list_docs(
        self, collection_path: str, *, page_size: int = 200, fields: list[str] | None = None
    ) -> list[tuple[str, dict[str, Any]]]:
        """Return every document in a collection. `fields` leaves out the other fields, such as a long text."""
        out: list[tuple[str, dict[str, Any]]] = []
        page_token = ""
        enc = self._encode_path(collection_path)
        while True:
            qs = f"pageSize={max(1, min(300, page_size))}"
            for field in fields or []:
                qs += f"&mask.fieldPaths={urllib.parse.quote(field, safe='')}"
            if page_token:
                qs += f"&pageToken={urllib.parse.quote(page_token, safe='')}"
            res = self._request("GET", f"{self.base_url}/{enc}?{qs}")
            if not res or not isinstance(res, dict):
                break
            for doc in res.get("documents") or []:
                name = str(doc.get("name") or "")
                doc_id = name.rsplit("/", 1)[-1] if "/" in name else name
                out.append((doc_id, from_firestore_doc(doc)))
            page_token = str(res.get("nextPageToken") or "")
            if not page_token:
                break
        return out

    def add_to_doc(self, path: str, amounts: dict[str, int]) -> None:
        """Add to the numbers in a document in one step, creating it if needed, so that no count is lost."""
        clean = path.strip("/")
        write = {
            "update": {
                "name": f"{self.base_doc_prefix}/{clean}",
                **to_firestore_fields({"id": clean.rsplit("/", 1)[-1]}),
            },
            # Without the mask, the write would replace the whole document.
            "updateMask": {"fieldPaths": ["id"]},
            "updateTransforms": [{"fieldPath": k, "increment": to_firestore_value(v)} for k, v in amounts.items()],
        }
        self._request("POST", f"{self.base_url}:commit", body={"writes": [write]})

    def batch_get_docs(self, paths: list[str], *, fields: list[str] | None = None) -> dict[str, dict[str, Any]]:
        """Return the documents that exist, by path. `fields` leaves out the other fields, such as a long text."""
        if not paths:
            return {}
        body: dict[str, Any] = {"documents": [f"{self.base_doc_prefix}/{p.strip('/')}" for p in paths]}
        if fields:
            body["mask"] = {"fieldPaths": fields}
        res = self._request("POST", f"{self.base_url}:batchGet", body=body)
        found: dict[str, dict[str, Any]] = {}
        if isinstance(res, list):
            for entry in res:
                doc = entry.get("found") if isinstance(entry, dict) else None
                if isinstance(doc, dict) and doc.get("name"):
                    full = str(doc["name"])
                    prefix = self.base_doc_prefix + "/"
                    rel = full[len(prefix):] if full.startswith(prefix) else full
                    found[rel] = from_firestore_doc(doc)
        return found


class InMemoryFirestoreClient:
    """Thread-safe in-memory Firestore client matching `RestFirestoreClient` for hermetic tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._docs: dict[str, dict[str, Any]] = {}
        self._versions: dict[str, int] = {}
        self._seq = 0

    @staticmethod
    def _norm(path: str) -> str:
        return "/".join(seg for seg in str(path or "").strip("/").split("/") if seg)

    @staticmethod
    def _clone(data: dict[str, Any]) -> dict[str, Any]:
        return from_firestore_doc(to_firestore_fields(data))

    def get_doc(self, path: str) -> dict[str, Any] | None:
        doc, _ = self.get_doc_with_meta(path)
        return doc

    def get_doc_with_meta(self, path: str) -> tuple[dict[str, Any] | None, str]:
        key = self._norm(path)
        with self._lock:
            val = self._docs.get(key)
            if val is None:
                return None, ""
            return self._clone(val), f"v{self._versions.get(key, 0)}"

    def set_doc(self, path: str, data: dict[str, Any]) -> None:
        key = self._norm(path)
        with self._lock:
            self._seq += 1
            self._docs[key] = self._clone(data)
            self._versions[key] = self._seq

    def create_doc(self, path: str, data: dict[str, Any]) -> None:
        key = self._norm(path)
        with self._lock:
            if key in self._docs:
                raise DocumentAlreadyExistsError(f"Document already exists: {key}", status=409)
            self._seq += 1
            self._docs[key] = self._clone(data)
            self._versions[key] = self._seq

    def update_doc_if_unmodified(self, path: str, data: dict[str, Any], *, update_time: str) -> None:
        key = self._norm(path)
        with self._lock:
            if key not in self._docs or f"v{self._versions.get(key, 0)}" != str(update_time or ""):
                raise PreconditionFailedError(f"Precondition failed for document: {key}", status=400)
            self._seq += 1
            self._docs[key] = self._clone(data)
            self._versions[key] = self._seq

    def delete_doc(self, path: str) -> bool:
        key = self._norm(path)
        with self._lock:
            self._versions.pop(key, None)
            return self._docs.pop(key, None) is not None

    def list_docs(
        self, collection_path: str, *, page_size: int = 200, fields: list[str] | None = None
    ) -> list[tuple[str, dict[str, Any]]]:
        prefix = self._norm(collection_path) + "/"
        depth = prefix.count("/")
        with self._lock:
            out: list[tuple[str, dict[str, Any]]] = []
            for k, v in sorted(self._docs.items()):
                if k.startswith(prefix) and k.count("/") == depth:
                    doc_id = k.rsplit("/", 1)[-1]
                    doc = self._clone(v)
                    out.append((doc_id, {f: x for f, x in doc.items() if f in fields} if fields else doc))
            return out

    def add_to_doc(self, path: str, amounts: dict[str, int]) -> None:
        key = self._norm(path)
        with self._lock:
            self._seq += 1
            doc = self._docs.setdefault(key, {"id": key.rsplit("/", 1)[-1]})
            for field, amount in amounts.items():
                doc[field] = doc.get(field, 0) + amount
            self._versions[key] = self._seq

    def batch_get_docs(self, paths: list[str], *, fields: list[str] | None = None) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        with self._lock:
            for p in paths:
                k = self._norm(p)
                if k in self._docs:
                    doc = self._clone(self._docs[k])
                    out[k] = {f: v for f, v in doc.items() if f in fields} if fields else doc
        return out


# ---------------------------------------------------------------------------
# User-partitioned Cloud Memory Store (domain parity with local memory.db)
# ---------------------------------------------------------------------------

# What a reader has read or been shown, besides story history.
READING_COLLECTIONS = ("digested_sources", "seen_urls", "story_arcs", "feeds_behind")
# A feed that failed keeps its place this long. After that it starts from the feeds' common place.
FEED_BEHIND_DAYS = 30
FEED_SETTLE_WINDOW = dt.timedelta(hours=6)


class FirestoreMemoryStore:
    """Strictly user-partitioned cloud reading memory backed by Firestore."""

    ALLOWED_PROFILE_FIELDS = frozenset(
        {
            "publication",
            "subtitle",
            "reader_lens",
            "theme",
            "gmail_query",
            "use_gmail",
            "priority_sources",
            "rss_feeds",
            "gemini_share_url",
            "issue_count",
            "story_history",
        }
    )
    # These change one entry, so an app can't drop what another app added.
    LIST_CHANGE_FIELDS = frozenset(
        {"add_rss_feeds", "remove_rss_feeds", "add_priority_sources", "remove_priority_sources"}
    )

    def __init__(self, db: RestFirestoreClient | InMemoryFirestoreClient) -> None:
        self.db = db
        self.library = ArticleLibrary(db)
        self.originals = OriginalStore(db, FirestoreTimestamp)

    def _write_if_unchanged(self, path: str, data: dict[str, Any], *, version: str) -> None:
        """Save a document only if it is still the one read as `version` (empty if it didn't exist)."""
        if version:
            self.db.update_doc_if_unmodified(path, data, update_time=version)
        else:
            self.db.create_doc(path, data)

    @staticmethod
    def _clean_sources(links: list[dict[str, Any]] | None) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        seen: set[str] = set()
        for item in links or []:
            if not isinstance(item, dict):
                continue
            url = unwrap_url(str(item.get("url") or ""))
            if not is_safe_http_url(url) or is_unstorable_url(url) or url in seen:
                continue
            seen.add(url)
            domain = publisher_from_url(url)
            label = _strip_html(str(item.get("label") or domain))[:140] or domain
            role = _strip_html(str(item.get("role") or ""))[:24]
            source = {"label": label, "url": url, "domain": domain, "role": role}
            if access := normalize_access(item.get("access")):
                source["access"] = access
            out.append(source)
            if len(out) >= 12:
                break
        return out

    @staticmethod
    def _is_prompt_injection(*texts: str) -> bool:
        return any(_INJECTION_RE.search(str(t or "")) for t in texts)

    # --- Profile & Catch-Up Window ---

    def get_profile(self, uid: str) -> tuple[dict[str, Any], bool]:
        u = validate_uid(uid)
        stored = self.db.get_doc(f"users/{u}")
        profile, configured = self._profile_from_doc(stored)
        return {**profile, "use_gmail": _gmail_choice(stored)}, configured

    @staticmethod
    def _profile_from_doc(doc: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
        merged = dict(DEFAULT_PROFILE)
        if not doc:
            return merged, False
        for key in DEFAULT_PROFILE:
            if key in doc and doc[key] is not None:
                merged[key] = doc[key]
        return merged, True

    @staticmethod
    def _apply_list_changes(base: dict[str, Any], updates: dict[str, Any]) -> None:
        """Add or remove single feeds and priority sources in `base`."""
        for field, limit in (("rss_feeds", MAX_RSS_FEEDS), ("priority_sources", MAX_PRIORITY_SOURCES)):
            add, remove = updates.get(f"add_{field}"), updates.get(f"remove_{field}")
            if add is None and remove is None:
                continue
            if updates.get(field) is not None:
                raise ValueError(f"Use '{field}' to replace the list, or add and remove entries, but not both.")
            for name, val in ((f"add_{field}", add), (f"remove_{field}", remove)):
                if val is not None and not isinstance(val, list):
                    raise ValueError(f"'{name}' must be a list.")
            if field == "rss_feeds":
                key: Callable[[str], str] = _feed_key
                added = [unwrap_url(str(x)) for x in add or []]
                bad = [x for x in added if not is_safe_http_url(x)]
                if bad:
                    raise ValueError(f"Not a public feed URL: {bad[0][:200]}")
            else:
                key = str.casefold
                added = validate_priority_sources([str(x) for x in add or []])
            dropped = {key(" ".join(str(x).split())) for x in remove or []}
            merged = {key(str(x)): str(x) for x in base.get(field) or []}
            for item in added:
                merged.setdefault(key(item), item)
            result = [item for k, item in merged.items() if k not in dropped]
            if added and len(result) > limit:
                raise ValueError(f"'{field}' can hold at most {limit} entries. Remove some first.")
            base[field] = result

    @_retry_conflicts
    def update_profile(
        self,
        uid: str,
        updates: dict[str, Any],
        *,
        reset: bool = False,
        timestamp_iso: str | None = None,
    ) -> dict[str, Any]:
        u = validate_uid(uid)
        if not isinstance(updates, dict):
            raise ValueError("'updates' must be an object.")
        unknown = set(updates.keys()) - self.ALLOWED_PROFILE_FIELDS - self.LIST_CHANGE_FIELDS
        if unknown:
            raise ValueError(f"Unsupported profile key(s): {', '.join(sorted(unknown))}")

        stored, version = self.db.get_doc_with_meta(f"users/{u}")
        existing_doc = stored or {}
        existing, existed = self._profile_from_doc(stored)
        base = dict(DEFAULT_PROFILE) if (reset or not existed) else dict(existing)
        # Resetting other preferences must not quietly turn story history back on.
        base["story_history"] = existing.get("story_history") is not False
        base["use_gmail"] = _gmail_choice(stored)
        now = _utc_iso(timestamp_iso)

        self._apply_list_changes(base, updates)
        for key, val in updates.items():
            if val is None or key in self.LIST_CHANGE_FIELDS:
                continue
            if key == "priority_sources":
                if not isinstance(val, list):
                    raise ValueError("'priority_sources' must be a list of publication names.")
                base[key] = validate_priority_sources([str(x) for x in val])
            elif key == "rss_feeds":
                if not isinstance(val, list):
                    raise ValueError("'rss_feeds' must be a list of URLs.")
                cleaned_feeds = [unwrap_url(str(x)) for x in val if is_safe_http_url(unwrap_url(str(x)))]
                if len(cleaned_feeds) > MAX_RSS_FEEDS:
                    raise ValueError(f"'rss_feeds' can hold at most {MAX_RSS_FEEDS} entries.")
                base[key] = cleaned_feeds
            elif key == "theme":
                t = str(val).strip().lower()
                if t not in ("brief", "editorial", "in-depth"):
                    raise ValueError(f"Unsupported theme '{t}'. Expected brief, editorial, or in-depth.")
                base[key] = t
            elif key == "issue_count":
                base[key] = max(1, min(20, int(val)))
            elif key in ("story_history", "use_gmail"):
                if not isinstance(val, bool):
                    raise ValueError(f"'{key}' must be true or false.")
                base[key] = val
            else:
                text = _strip_html(str(val))[:240]
                if self._is_prompt_injection(text):
                    raise ValueError(f"Profile field '{key}' rejected by write firewall.")
                base[key] = text

        doc_payload = {
            "uid": u,
            "publication": str(base.get("publication") or DEFAULT_PROFILE["publication"])[:120],
            "subtitle": str(base.get("subtitle") or DEFAULT_PROFILE["subtitle"])[:240],
            "reader_lens": str(base.get("reader_lens") or DEFAULT_PROFILE["reader_lens"])[:120],
            "theme": str(base.get("theme") or "editorial"),
            "gmail_query": str(base.get("gmail_query") or DEFAULT_PROFILE["gmail_query"])[:300],
            "priority_sources": list(base.get("priority_sources") or []),
            "rss_feeds": list(base.get("rss_feeds") or []),
            "gemini_share_url": str(base.get("gemini_share_url") or "")[:300],
            "issue_count": int(base.get("issue_count") or 5),
            "story_history": base["story_history"],
            "use_gmail": base["use_gmail"],
            "last_seen_at": "" if reset else str(base.get("last_seen_at") or ""),
            "source_checks": {} if reset else _source_checks(stored),
            "created_at": str(existing_doc.get("created_at") or now),
            "updated_at": now,
        }
        self._write_if_unchanged(f"users/{u}", doc_payload, version=version)
        if not doc_payload["story_history"]:
            self.delete_story_history(u)
        return doc_payload

    @_retry_conflicts
    def _record_visit(
        self,
        uid: str,
        timestamp_iso: str,
        *,
        checks: dict[str, str] | None = None,
        visited: bool = True,
    ) -> dict[str, str]:
        """Move the last visit and the sources in `checks` forward. Other sources keep their place."""
        u = validate_uid(uid)
        stored, version = self.db.get_doc_with_meta(f"users/{u}")
        existing_doc = stored or {}
        prof, _ = self._profile_from_doc(stored)
        now = _utc_iso(timestamp_iso)
        merged = _source_checks(stored)
        for name, when in (checks or {}).items():
            merged[name] = _ts_max(merged.get(name, ""), when)
        last_seen = str(prof.get("last_seen_at") or "")
        doc_payload = {
            "uid": u,
            "publication": str(prof.get("publication") or DEFAULT_PROFILE["publication"])[:120],
            "subtitle": str(prof.get("subtitle") or DEFAULT_PROFILE["subtitle"])[:240],
            "reader_lens": str(prof.get("reader_lens") or DEFAULT_PROFILE["reader_lens"])[:120],
            "theme": str(prof.get("theme") or "editorial"),
            "gmail_query": str(prof.get("gmail_query") or DEFAULT_PROFILE["gmail_query"])[:300],
            "priority_sources": list(prof.get("priority_sources") or []),
            "rss_feeds": list(prof.get("rss_feeds") or []),
            "gemini_share_url": str(prof.get("gemini_share_url") or "")[:300],
            "issue_count": int(prof.get("issue_count") or 5),
            "story_history": prof.get("story_history") is not False,
            "use_gmail": _gmail_choice(stored),
            "last_seen_at": _ts_max(last_seen, now) if visited else last_seen,
            "source_checks": merged,
            "created_at": str(existing_doc.get("created_at") or now),
            "updated_at": now,
        }
        self._write_if_unchanged(f"users/{u}", doc_payload, version=version)
        return merged

    def get_hot_roster(self, uid: str, *, max_arcs: int = 15) -> list[dict[str, Any]]:
        u = validate_uid(uid)
        docs = self.db.list_docs(f"users/{u}/story_arcs", page_size=200)
        active = [
            d for _id, d in docs if str(d.get("status") or "active").lower() == "active"
        ]
        active.sort(key=lambda d: (str(d.get("created_at") or ""), str(d.get("arc_id") or "")))
        return [
            {
                "arc_id": str(d.get("arc_id") or ""),
                "title": str(d.get("title") or ""),
                "entities": list(d.get("entities") or [])[:3],
                "last_date": str(d.get("last_milestone_at") or "")[:10],
                "state": _truncate_words(str(d.get("current_state") or ""), 12),
            }
            for d in active[:max_arcs]
        ]

    @staticmethod
    def _source_windows(
        profile: dict[str, Any], checks: dict[str, str], *, now: dt.datetime | None = None
    ) -> dict[str, dict[str, Any]]:
        """Return the window since each source was last checked. Outlook appears once it has been used."""
        out: dict[str, dict[str, Any]] = {}
        for name in TRACKED_SOURCES:
            if name == "outlook" and name not in checks:
                continue
            window = compute_catchup_window({**profile, "last_seen_at": checks.get(name, "")}, now=now)
            out[name] = {
                "last_checked_at": window["last_seen_at"],
                "since_hours": window["since_hours"],
                "days": window["days"],
                "issue_style": window["issue_style"],
            }
            if name == "gmail":
                out[name]["gmail_query"] = window["gmail_query"]
        return out

    def window_days(self, uid: str, sources: Any = None) -> int:
        """Return how far back the next issue may go, for `sources` or for every source used so far."""
        profile, checks = self._profile_and_checks(uid)
        windows = self._source_windows(profile, checks)
        names = tracked_sources(sources) or set(checks)
        return max([compute_catchup_window(profile)["days"], *(windows[n]["days"] for n in names if n in windows)])

    def _profile_and_checks(self, uid: str) -> tuple[dict[str, Any], dict[str, str]]:
        stored = self.db.get_doc(f"users/{validate_uid(uid)}")
        return self._profile_from_doc(stored)[0], _source_checks(stored)

    def get_catchup_state(self, uid: str, *, now: dt.datetime | None = None) -> dict[str, Any]:
        u = validate_uid(uid)
        stored = self.db.get_doc(f"users/{u}")
        profile, configured = self._profile_from_doc(stored)
        window = compute_catchup_window(profile, now=now)
        source_windows = self._source_windows(profile, _source_checks(stored), now=now)
        hot_roster = self.get_hot_roster(u)
        return {
            **window,
            # Old and new apps both read this one, so it must follow Gmail's own place.
            "gmail_query": source_windows["gmail"]["gmail_query"],
            "source_windows": source_windows,
            "use_gmail": _gmail_choice(stored),
            "profile_configured": configured,
            "publication": profile.get("publication") or DEFAULT_PROFILE["publication"],
            "reader_lens": profile.get("reader_lens") or DEFAULT_PROFILE["reader_lens"],
            "theme": profile.get("theme") or "editorial",
            "priority_sources": list(profile.get("priority_sources") or []),
            "rss_feeds": list(profile.get("rss_feeds") or []),
            "active_arcs": [a["title"] for a in hot_roster],
            "hot_roster": hot_roster,
            "recent_headlines": self.get_recent_headlines(u, profile),
        }

    # --- Feeds that failed keep their own place ---

    def feeds_behind(self, uid: str, *, now: dt.datetime | None = None) -> dict[str, dt.datetime]:
        """Return the feeds that failed, each with the time from which its articles are still owed."""
        u = validate_uid(uid)
        oldest = (now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(days=FEED_BEHIND_DAYS)
        out: dict[str, dt.datetime] = {}
        for _, doc in self.db.list_docs(f"users/{u}/feeds_behind", page_size=200):
            since = _parse_utc_dt(str(doc.get("since") or ""))
            if doc.get("url") and since:
                out[str(doc["url"])] = max(since, oldest)
        return out

    def record_feed_results(
        self, uid: str, *, failed: list[str], opened: list[str], since: dt.datetime, timestamp_iso: str | None = None
    ) -> None:
        """Note the feeds that failed in a request that looked back to `since`, and the ones that opened again."""
        u = validate_uid(uid)
        now = _utc_iso(timestamp_iso)
        known = {str(d.get("url")): d for _, d in self.db.list_docs(f"users/{u}/feeds_behind", page_size=200)}
        for url in failed:
            doc = known.get(url) or {"uid": u, "url": url, "since": _utc_iso(since.isoformat())}
            self.db.set_doc(f"users/{u}/feeds_behind/{_feed_id(url)}", {**doc, "failed_at": now, "opened_at": ""})
        for url in opened:
            if url in known and not known[url].get("opened_at"):
                self.db.set_doc(f"users/{u}/feeds_behind/{_feed_id(url)}", {**known[url], "opened_at": now})
        # A feed that opened in an earlier request, and wasn't in this one, isn't part of the issue being made.
        for url, doc in known.items():
            if doc.get("opened_at") and url not in failed and url not in opened:
                self.db.set_doc(f"users/{u}/feeds_behind/{_feed_id(url)}", {**doc, "opened_at": ""})

    def _settle_feeds(self, u: str, ts: str) -> None:
        """Forget the feeds that opened again in the last request, once the issue made from it is saved."""
        saved = _utc_now(ts)
        for doc_id, doc in self.db.list_docs(f"users/{u}/feeds_behind", page_size=200):
            opened = _parse_utc_dt(str(doc.get("opened_at") or ""))
            # An issue is saved soon after its feeds are read. An older request was abandoned.
            if opened and dt.timedelta(0) <= saved - opened <= FEED_SETTLE_WINDOW:
                self.db.delete_doc(f"users/{u}/feeds_behind/{doc_id}")

    # --- Strictly Read-Only Gmail Digested Source Hashing ---

    def filter_digested(
        self,
        uid: str,
        source_ids: list[str],
        *,
        source_kind: str = "gmail",
    ) -> dict[str, Any]:
        u = validate_uid(uid)
        kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
        deduped: list[tuple[str, list[str]]] = []
        seen: set[str] = set()
        for raw_id in source_ids or []:
            sid = str(raw_id or "").strip()
            if not sid or sid in seen:
                continue
            seen.add(sid)
            sh = canonical_source_hash(sid, source_kind=kind)
            if sh:
                # An article can come back until the reader marks it read, even if an issue covered it.
                deduped.append((sid, self._read_paths(u, _article_keys(sid)) or [f"users/{u}/digested_sources/{sh}"]))

        if not deduped:
            return {"source_kind": kind, "total": 0, "new": [], "already_digested": []}

        existing = self.db.batch_get_docs([p for _, paths in deduped for p in paths])
        now_iso = _utc_iso()
        new_ids: list[str] = []
        already: list[str] = []
        for sid, paths in deduped:
            if any(_is_current(existing.get(p), now_iso) for p in paths):
                already.append(sid)
            else:
                new_ids.append(sid)
        return {
            "source_kind": kind,
            "total": len(new_ids) + len(already),
            "new": new_ids,
            "already_digested": already,
        }

    # --- Read Marks ---

    @staticmethod
    def _read_paths(u: str, keys: list[str]) -> list[str]:
        return [f"users/{u}/digested_sources/{canonical_source_hash(k, source_kind=READ_KIND)}" for k in keys]

    def mark_read(
        self,
        uid: str,
        stories: list[dict[str, Any]],
        *,
        read: bool = True,
        timestamp_iso: str | None = None,
    ) -> dict[str, Any]:
        """Mark stories read in every app, or undo that. Only hashes of their links or headlines are kept."""
        u = validate_uid(uid)
        if not stories or len(stories) > MAX_READ_MARKS_PER_CALL:
            raise ValueError(f"Send 1 to {MAX_READ_MARKS_PER_CALL} stories.")
        keys: list[str] = []
        for story in stories:
            found = story_read_keys(story)
            if not found:
                raise ValueError("Each story needs a headline or an article link.")
            keys += found
        keys = list(dict.fromkeys(keys))
        if read:
            self.mark_digested(u, keys, source_kind=READ_KIND, timestamp_iso=timestamp_iso)
        else:
            for path in self._read_paths(u, keys):
                self.db.delete_doc(path)
        return {"read": read, "stories": len(stories)}

    def read_flags(self, uid: str, stories: list[dict[str, Any]]) -> list[bool]:
        """Say which stories the reader marked read. A story with a new article link isn't one of them."""
        u = validate_uid(uid)
        paths = [self._read_paths(u, story_read_keys(st)) for st in stories]
        wanted = list(dict.fromkeys(p for group in paths for p in group))
        now = _utc_iso()
        marked: set[str] = set()
        for start in range(0, len(wanted), 200):
            docs = self.db.batch_get_docs(wanted[start : start + 200])
            marked |= {p for p, doc in docs.items() if _is_current(doc, now)}
        return [bool(group) and all(p in marked for p in group) for group in paths]

    def unread_urls(self, uid: str, urls: list[str]) -> set[str]:
        """Return the article links that the reader hasn't marked read."""
        flags = self.read_flags(uid, [{"links": [{"url": url}]} for url in urls])
        return {url for url, is_read in zip(urls, flags) if not is_read}

    def mark_digested(
        self,
        uid: str,
        source_ids: list[str],
        *,
        source_kind: str = "gmail",
        timestamp_iso: str | None = None,
        advance_window: bool = False,
    ) -> dict[str, Any]:
        u = validate_uid(uid)
        kind = re.sub(r"[^a-z0-9_-]+", "", str(source_kind or "gmail").lower()) or "gmail"
        ts = _utc_iso(timestamp_iso)
        exp = _expires_iso(ts, days=SEEN_TTL_DAYS)
        added = 0
        seen_hashes: set[str] = set()
        for raw_id in source_ids or []:
            sh = canonical_source_hash(str(raw_id or ""), source_kind=kind)
            if not sh or sh in seen_hashes or _article_keys(raw_id):
                continue
            seen_hashes.add(sh)
            self.db.set_doc(
                f"users/{u}/digested_sources/{sh}",
                {
                    "uid": u,
                    "source_hash": sh,
                    "source_kind": kind[:24],
                    "digested_at": ts,
                    "expires_at": exp,
                    "ttl_at": FirestoreTimestamp(exp),
                },
            )
            added += 1
        if advance_window:
            self._record_visit(u, ts, checks=dict.fromkeys(tracked_sources([kind]) if added else [], ts))
        return {
            "source_kind": kind,
            "digested_sources_added": added,
            "last_seen_at": ts if advance_window else "",
        }

    # --- Story Arcs & Issue Commit ---

    @_retry_conflicts
    def upsert_arc_milestone(
        self,
        uid: str,
        title: str,
        *,
        arc_id: str | None = None,
        milestone_headline: str = "",
        delta: str = "",
        sources: list[dict[str, Any]] | None = None,
        rubric: str = "",
        date_iso: str = "",
        kind: str = "update",
        entities: list[str] | None = None,
        aliases: list[str] | None = None,
        status: str = "active",
        open_questions: str = "",
        supersedes_milestone_id: int | None = None,
        timestamp_iso: str | None = None,
        saved_issue_id: str = "",
        replaces: str = "",
    ) -> dict[str, Any]:
        """Add a step to a Story Arc. A step belongs to the issues listed in its `issues`, or to the reader if it has none."""
        u = validate_uid(uid)
        clean_title = _strip_html(title)[:140]
        if not clean_title:
            raise ValueError("Story Arc title cannot be empty.")
        clean_hl = _strip_html(milestone_headline)[:200]
        clean_delta = _strip_html(delta)[:600]
        clean_q = _strip_html(open_questions)[:300]
        if self._is_prompt_injection(clean_title, clean_hl, clean_delta, clean_q):
            raise ValueError("Story Arc update rejected by write firewall.")

        aid = _validate_doc_id(str(arc_id or "").strip() or slugify_arc_id(clean_title) or f"arc-{uuid.uuid4().hex[:8]}")
        now = _utc_iso(timestamp_iso or (f"{date_iso[:10]}T12:00:00Z" if len(date_iso) >= 10 else None))
        ev_date = (date_iso[:10] if len(date_iso) >= 10 else now[:10])
        norm_status = str(status or "active").lower()
        if norm_status not in _VALID_ARC_STATUSES:
            norm_status = "active"
        norm_kind = str(kind or "update").lower()
        if norm_kind not in _VALID_MILESTONE_KINDS:
            norm_kind = "update"

        path = f"users/{u}/story_arcs/{aid}"
        stored, version = self.db.get_doc_with_meta(path)
        existing = stored or {}
        if not existing:
            all_arcs = self.db.list_docs(f"users/{u}/story_arcs", page_size=250)
            if len(all_arcs) >= MAX_STORY_ARCS_PER_USER:
                # Prune oldest non-active arc to stay within soft storage cap
                evictable = [
                    (doc_id, d)
                    for doc_id, d in all_arcs
                    if str(d.get("status") or "active").lower() != "active"
                ]
                evictable.sort(key=lambda pair: str(pair[1].get("updated_at") or ""))
                if evictable:
                    self.db.delete_doc(f"users/{u}/story_arcs/{evictable[0][0]}")
                else:
                    raise ValueError(
                        f"Story Arc limit reached ({MAX_STORY_ARCS_PER_USER} active arcs). "
                        "Archive or delete old arcs before creating new ones."
                    )
        milestones: list[dict[str, Any]] = list(existing.get("milestones") or [])

        ex_aliases = list(existing.get("aliases") or [])
        ex_entities = list(existing.get("entities") or [])
        merged_aliases = list(dict.fromkeys(ex_aliases + [_strip_html(a)[:120] for a in (aliases or []) if str(a).strip()]))[:25]
        merged_entities = list(dict.fromkeys(ex_entities + [_strip_html(e)[:60] for e in (entities or []) if str(e).strip()]))[:40]
        clean_srcs = self._clean_sources(sources)

        corrected = False
        if clean_hl:
            same = next(
                (
                    m
                    for m in milestones
                    if str(m.get("event_date") or "") == ev_date
                    and str(m.get("headline") or "").lower() == clean_hl.lower()
                ),
                None,
            )
            dup = same is not None
            if same is not None:
                if replaces and same.get("issues") == [replaces]:
                    same.update({"delta": clean_delta or clean_hl, "sources": clean_srcs})
                    corrected = same is milestones[-1]
                if not saved_issue_id:
                    same.pop("issues", None)
                elif same.get("issues"):
                    same["issues"] = list(dict.fromkeys([*same["issues"], saved_issue_id]))
            else:
                next_id = max((int(m.get("milestone_id") or 0) for m in milestones), default=0) + 1
                ms_kind = "origin" if not milestones and norm_kind == "update" else norm_kind
                milestones.append(
                    {
                        "milestone_id": next_id,
                        "event_date": ev_date,
                        "date": ev_date,
                        "kind": ms_kind,
                        "headline": clean_hl,
                        "delta": clean_delta or clean_hl,
                        "sources": clean_srcs,
                        "supersedes_milestone_id": int(supersedes_milestone_id) if supersedes_milestone_id is not None else None,
                        **({"issues": [saved_issue_id]} if saved_issue_id else {}),
                    }
                )
                milestones.sort(key=lambda m: (str(m.get("event_date") or ""), int(m.get("milestone_id") or 0)))

        # Bound milestones per arc document to protect Firestore 1 MiB doc limit
        if len(milestones) > 100:
            milestones = milestones[-100:]

        existing_last = str(existing.get("last_milestone_at") or existing.get("updated_at") or "")
        existing_updated = str(existing.get("updated_at") or "")
        existing_created = str(existing.get("created_at") or "")
        incoming_is_newer = (not existing) or (not existing_last) or (_ts_cmp(now, existing_last) >= 0)

        if incoming_is_newer:
            eff_updated = _ts_max(existing_updated, now)
            eff_last = _ts_max(existing_last, now)
            eff_status = norm_status
            eff_open_q = clean_q or str(existing.get("open_questions") or "")
            eff_rubric = _strip_html(rubric).upper()[:60] or str(existing.get("rubric") or "")
            if clean_hl and (corrected or not dup):
                current_state = _truncate_words(clean_delta or clean_hl, 30)
            elif not existing.get("current_state") and (clean_delta or clean_hl):
                current_state = _truncate_words(clean_delta or clean_hl, 30)
            else:
                current_state = str(existing.get("current_state") or "")
        else:
            eff_updated = existing_updated or now
            eff_last = existing_last or now
            eff_status = str(existing.get("status") or norm_status)
            eff_open_q = str(existing.get("open_questions") or "") or clean_q
            eff_rubric = str(existing.get("rubric") or "") or _strip_html(rubric).upper()[:60]
            current_state = str(existing.get("current_state") or "") or (
                _truncate_words(clean_delta or clean_hl, 30) if (clean_delta or clean_hl) else ""
            )

        eff_created = _ts_min(existing_created, now)

        doc_payload = {
            "uid": u,
            "arc_id": aid,
            "title": str(existing.get("title") or clean_title),
            "aliases": merged_aliases,
            "rubric": eff_rubric,
            "entities": merged_entities,
            "status": eff_status,
            "created_at": eff_created,
            "updated_at": eff_updated,
            "last_milestone_at": eff_last,
            "open_questions": eff_open_q,
            "current_state": current_state,
            "milestones": milestones,
        }
        self._write_if_unchanged(path, doc_payload, version=version)
        return doc_payload

    def commit_issue(
        self,
        uid: str,
        bundle: dict[str, Any] | None = None,
        *,
        source_ids: list[str] | None = None,
        source_kind: str = "gmail",
        advance_window: bool = True,
        sources_checked: list[str] | None = None,
        replaces: str = "",
        timestamp_iso: str | None = None,
    ) -> dict[str, Any]:
        """Record a delivered issue or a quiet check-in.

        Only the sources in `sources_checked` move forward. Without it, they are worked out from the
        source IDs and the bundle, and a source that can't be confirmed keeps its place.

        `replaces` is the `saved_issue_id` of an issue to correct. Without it, the new stories are added,
        because the reader can get an issue from two apps on the same day.
        """
        u = validate_uid(uid)
        ts = _utc_iso(timestamp_iso)
        bundle, warnings = clean_bundle_text(bundle)
        saved_issue_id = f"issue-{uuid.uuid4().hex[:16]}" if bundle else ""
        replaces = str(replaces or "").strip()
        if replaces and not bundle:
            raise ValueError("Provide the corrected 'bundle' when replacing a saved issue.")
        # Read the old links now, because saving a story again overwrites them.
        old_links = self._issue_links(u, replaces) if replaces else None
        if replaces and old_links is None:
            warnings.append(f"No saved issue has the ID {replaces[:40]!r}, so this one was added as a new issue.")
            replaces = ""
        # The reader's place was set by the first save. Moving it again could skip news from in between.
        advance_window = advance_window and not replaces
        if sources_checked is not None:
            checked = tracked_sources(sources_checked)
        else:
            checked = tracked_sources([(bundle or {}).get("source_kind")])
            # `source_kind` defaults to gmail, so an app that sends feed links as IDs must not count as Gmail.
            if any(str(x or "").strip() and "://" not in str(x) for x in source_ids or []):
                checked |= tracked_sources([source_kind])
        exp = _expires_iso(ts, days=SEEN_TTL_DAYS)
        urls_added = 0
        new_links: set[str] = set()
        arcs_updated: list[str] = []

        for ed in (bundle or {}).get("editions") or []:
            ed_date = str(ed.get("date_iso") or ts[:10])[:10]
            for st in ed.get("stories") or []:
                hl = _strip_html(str(st.get("headline") or ""))[:200]
                tldr = _strip_html(str(st.get("tldr_html") or st.get("tldr") or ""))[:600]
                rubric = _strip_html(str(st.get("rubric") or "")).upper()[:60]
                links = self._clean_sources(st.get("links") or [])
                for lk in links:
                    uh = canonical_url_hash(lk["url"])
                    if not uh:
                        continue
                    self.db.set_doc(
                        f"users/{u}/seen_urls/{uh}",
                        {
                            "uid": u,
                            "url_hash": uh,
                            "canonical_url": lk["url"],
                            "domain": lk["domain"],
                            "headline": hl,
                            "seen_at": ts,
                            "expires_at": exp,
                            "ttl_at": FirestoreTimestamp(exp),
                        },
                    )
                    urls_added += 1
                    new_links.add(uh)

                arc_title = _strip_html(str(st.get("arc") or ""))[:140]
                arc_id = str(st.get("arc_id") or "").strip() or (slugify_arc_id(arc_title) if arc_title else "")
                if arc_title or arc_id:
                    arc_doc = self.upsert_arc_milestone(
                        u,
                        arc_title or arc_id.replace("-", " ").title(),
                        arc_id=arc_id or None,
                        milestone_headline=hl,
                        delta=_strip_html(str(st.get("delta") or "")) or _truncate_words(tldr or hl, 35),
                        sources=links,
                        rubric=rubric,
                        date_iso=ed_date,
                        timestamp_iso=ts,
                        saved_issue_id=saved_issue_id,
                        replaces=replaces,
                    )
                    if arc_doc["arc_id"] not in arcs_updated:
                        arcs_updated.append(arc_doc["arc_id"])

        stories_recorded = 0
        if bundle and self._history_on(u):
            stories = [{**s, "issues": [saved_issue_id]} for s in stories_from_bundle(bundle, delivered_at=ts)]
            stories_recorded = self._record_stories(u, stories, now=ts)
        # Remove the old issue last, so a failed save never loses it.
        stories_removed = self._remove_issue(u, replaces, (old_links or set()) - new_links, now=ts) if replaces else 0

        digested_added = 0
        if source_ids:
            dig_res = self.mark_digested(u, source_ids, source_kind=source_kind, timestamp_iso=ts, advance_window=False)
            digested_added = int(dig_res["digested_sources_added"])

        if advance_window:
            self._record_visit(u, ts, checks=dict.fromkeys(checked, ts))
            if "feeds" in checked:
                self._settle_feeds(u, ts)
        return {
            "last_seen_at": ts if advance_window else "",
            "sources_checked": sorted(checked) if advance_window else [],
            "urls_recorded": urls_added,
            "digested_sources_added": digested_added,
            "arcs_updated": arcs_updated,
            "stories_recorded": stories_recorded,
            "saved_issue_id": saved_issue_id,
            "stories_removed": stories_removed,
            "warnings": warnings,
        }

    def _issue_links(self, u: str, issue_id: str) -> set[str] | None:
        """Return the hashes of an issue's links, or None when no saved issue has this ID."""
        entries = [
            entry
            for collection, field in ((HISTORY_LINES, "stories"), (HISTORY_FULL, "stories"), ("story_arcs", "milestones"))
            for _, doc in self.db.list_docs(f"users/{u}/{collection}")
            for entry in doc.get(field) or []
            if issue_id in (entry.get("issues") or [])
        ]
        if not entries:
            return None
        return {canonical_url_hash(lk["url"]) for e in entries for lk in e.get("sources") or []} - {""}

    def _remove_issue(self, u: str, issue_id: str, links: set[str], *, now: str) -> int:
        """Remove the stories, links, and Story Arc steps that only this issue added."""
        removed: set[str] = set()
        for collection in (HISTORY_LINES, HISTORY_FULL):
            for doc_id, doc in self.db.list_docs(f"users/{u}/{collection}", page_size=20):
                if any(issue_id in (s.get("issues") or []) for s in doc.get("stories") or []):
                    gone = self._remove_issue_from(f"users/{u}/{collection}/{doc_id}", "stories", issue_id, now=now)
                    removed.update(str(story.get("id")) for story in gone)
        for doc_id, doc in self.db.list_docs(f"users/{u}/story_arcs"):
            if any(issue_id in (m.get("issues") or []) for m in doc.get("milestones") or []):
                self._remove_issue_from(f"users/{u}/story_arcs/{doc_id}", "milestones", issue_id, now=now)

        if links:
            links = links - {canonical_url_hash(lk["url"]) for s in self._load_history(u) for lk in s.get("sources") or []}
        for url_hash in links:
            self.db.delete_doc(f"users/{u}/seen_urls/{url_hash}")
        return len(removed)

    @_retry_conflicts
    def _remove_issue_from(self, path: str, field: str, issue_id: str, *, now: str) -> list[dict[str, Any]]:
        """Take one issue out of a stored document, and return the entries that no other issue holds."""
        doc, version = self.db.get_doc_with_meta(path)
        entries = list((doc or {}).get(field) or [])
        kept: list[dict[str, Any]] = []
        removed: list[dict[str, Any]] = []
        for entry in entries:
            issues = entry.get("issues") or []
            if issue_id not in issues:
                kept.append(entry)
            elif len(issues) > 1:
                kept.append({**entry, "issues": [i for i in issues if i != issue_id]})
            else:
                removed.append(entry)
        if doc is None or kept == entries:
            return removed
        if field == "milestones" and not kept:
            self.db.delete_doc(path)
            return removed
        updated = {**doc, field: kept, "updated_at": now}
        if field == "milestones" and kept[-1].get("milestone_id") != entries[-1].get("milestone_id"):
            last = kept[-1]
            updated["current_state"] = _truncate_words(str(last.get("delta") or last.get("headline") or ""), 30)
            updated["last_milestone_at"] = f"{str(last.get('event_date') or now)[:10]}T12:00:00Z"
        if doc.get("expires_at"):
            updated["ttl_at"] = FirestoreTimestamp(str(doc["expires_at"]))
        self.db.update_doc_if_unmodified(path, updated, update_time=version)
        return removed

    def project_arcs_for_render(self, uid: str, arc_refs: list[str] | set[str]) -> dict[str, dict[str, Any]]:
        """Project referenced Story Arcs into v1.1 reader timeline dicts (excluding superseded milestones)."""
        u = validate_uid(uid)
        refs = [str(r or "").strip() for r in (arc_refs or []) if str(r or "").strip()]
        if not refs:
            return {}
        all_arcs = self.db.list_docs(f"users/{u}/story_arcs", page_size=200)
        by_id: dict[str, dict[str, Any]] = {}
        by_low: dict[str, dict[str, Any]] = {}
        for doc_id, doc in all_arcs:
            aid = str(doc.get("arc_id") or doc_id)
            by_id[aid] = doc
            title_low = str(doc.get("title") or "").strip().lower()
            if title_low:
                by_low[title_low] = doc
            for al in doc.get("aliases") or []:
                al_low = str(al or "").strip().lower()
                if al_low:
                    by_low[al_low] = doc

        projected: dict[str, dict[str, Any]] = {}
        for ref in refs:
            doc = by_id.get(ref) or by_id.get(slugify_arc_id(ref)) or by_low.get(ref.lower())
            if not doc:
                continue
            aid = str(doc.get("arc_id") or "")
            if not aid or aid in projected:
                continue
            raw_ms = list(doc.get("milestones") or [])
            superseded = {
                int(m["supersedes_milestone_id"])
                for m in raw_ms
                if isinstance(m, dict) and m.get("supersedes_milestone_id") is not None
            }
            active_ms = [
                m for m in raw_ms
                if isinstance(m, dict) and int(m.get("milestone_id") or -1) not in superseded
            ]
            active_ms.sort(key=lambda m: (str(m.get("event_date") or ""), int(m.get("milestone_id") or 0)))
            out_ms: list[dict[str, str]] = []
            for m in active_ms:
                ev = str(m.get("event_date") or m.get("date") or "")[:10]
                txt = str(m.get("delta") or "").strip() or str(m.get("headline") or "").strip()
                if not txt:
                    continue
                out_ms.append({"date": _format_short_date(ev), "event_date": ev, "text": txt})
            if not out_ms:
                continue
            raw_q = str(doc.get("open_questions") or "").strip()
            top_q = ""
            for line in raw_q.splitlines():
                cleaned = line.strip().lstrip("-•* ").strip()
                if cleaned:
                    top_q = cleaned
                    break
            projected[aid] = {
                "arc_id": aid,
                "title": str(doc.get("title") or aid),
                "status": str(doc.get("status") or "active"),
                "label": _build_arc_label(out_ms),
                "milestones": out_ms,
                "question": top_q,
            }
        return projected

    def as_render_store(self, uid: str) -> "_UserRenderStoreAdapter":
        """Return a tiny adapter compatible with `render_bundle(..., memory_store=...)`."""
        return _UserRenderStoreAdapter(self, validate_uid(uid))

    # --- Story History ---

    def _search_articles(
        self, stories: list[dict[str, Any]], query: str, *, date_from: str = "", date_to: str = ""
    ) -> tuple[dict[str, str], bool]:
        """Search the saved articles that these stories link to, newest first. A search still works without them."""
        days = [(str(s.get("issue_date") or ""), s) for s in stories]
        in_range = [(d, s) for d, s in days if (not date_from or d >= date_from) and (not date_to or d <= date_to)]
        in_range.sort(key=lambda row: row[0], reverse=True)
        urls = [lk["url"] for _, s in in_range for lk in s.get("sources") or [] if lk.get("url")]
        try:
            return self.library.search(urls, query_terms(query, has_dates=bool(date_from or date_to)))
        except FirestoreError:
            return {}, False

    def library_use(self, articles: list[dict[str, Any]], *, uid: str = "", read_ms: int = 0) -> dict[str, int]:
        """Count how many of an issue's articles were already saved. Call it before saving them.

        The counts are only numbers. They never hold an address, a reader, or an issue.
        """
        now = _utc_now()
        public = {canonical_url_hash(a["url"]): a["url"] for a in articles if a["status"] == "read" and a.get("public")}
        saved = self.library.saved_at(list(public.values()))
        totals = {"issues": 1, "read_ms": read_ms, "articles": len(public), "already_saved": len(saved)}
        if uid:
            base = f"users/{validate_uid(uid)}/seen_urls"
            own = self.db.batch_get_docs([f"{base}/{h}" for h in public], fields=["seen_at"])
            others = [saved[url] for h, url in public.items() if url in saved and f"{base}/{h}" not in own]
            hour_ago = now - dt.timedelta(hours=1)
            totals["signed_in_articles"] = len(public)
            totals["from_others"] = len(others)
            # The same reader may be building an issue again before saving it, so these are counted apart too.
            totals["from_others_last_hour"] = sum(1 for at in others if (_parse_utc_dt(at) or now) > hour_ago)
        return totals

    def add_library_totals(self, counts: dict[str, int]) -> None:
        """Add one issue's counts to the day's totals for all readers."""
        self.db.add_to_doc(f"{LIBRARY_TOTALS}/{_utc_now().date().isoformat()}", counts)

    def _history_on(self, uid: str) -> bool:
        return self.get_profile(uid)[0].get("story_history") is not False

    def _merge_history(self, u: str, collection: str, key: str, items: list[dict[str, Any]], *, now: str) -> None:
        """Add `items` to the documents for one day or month, replacing stories already there by ID."""
        base = f"users/{u}/{collection}/{key}"
        full = collection == HISTORY_FULL
        for attempt in range(5):
            parts: list[tuple[str, list[dict[str, Any]], str]] = []
            while True:
                path = base if not parts else f"{base}.{len(parts) + 1}"
                doc, version = self.db.get_doc_with_meta(path)
                if doc is None:
                    break
                kept = [s for s in doc.get("stories") or [] if not (full and is_expired(s, now=now))]
                parts.append((path, kept, version))
            changed: set[int] = set()
            for item in items:
                spot = next(
                    ((p, i) for p, part in enumerate(parts) for i, s in enumerate(part[1]) if s.get("id") == item["id"]),
                    None,
                )
                if spot:
                    parts[spot[0]][1][spot[1]] = _share_issues(parts[spot[0]][1][spot[1]], item)
                    changed.add(spot[0])
                    continue
                size = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
                if not parts or size + len(json.dumps(parts[-1][1], ensure_ascii=False).encode("utf-8")) > MAX_HISTORY_DOC_BYTES:
                    parts.append((base if not parts else f"{base}.{len(parts) + 1}", [], ""))
                parts[-1][1].append(item)
                changed.add(len(parts) - 1)
            try:
                for idx in sorted(changed):
                    path, stories, version = parts[idx]
                    data: dict[str, Any] = {"uid": u, "period": key, "stories": stories, "updated_at": now}
                    if full:
                        last = max((expires_at(s) for s in stories), key=_utc_now)
                        data.update({"expires_at": last, "ttl_at": FirestoreTimestamp(last)})
                    if version:
                        self.db.update_doc_if_unmodified(path, data, update_time=version)
                    else:
                        self.db.create_doc(path, data)
                return
            except (PreconditionFailedError, DocumentAlreadyExistsError):
                # Another commit wrote the same document. Read it again and merge into that.
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _record_stories(self, u: str, stories: list[dict[str, Any]], *, now: str) -> int:
        """Write the short lines and the full stories together, so nothing has to run when a story expires."""
        months: dict[str, list[dict[str, Any]]] = {}
        days: dict[str, list[dict[str, Any]]] = {}
        for story in stories:
            months.setdefault(story["issue_date"][:7], []).append(short_line(story))
            if story["detail"] == "full" and not is_expired(story, now=now):
                days.setdefault(story["issue_date"], []).append(story)
        for month, items in months.items():
            self._merge_history(u, HISTORY_LINES, month, items, now=now)
        for day, items in days.items():
            self._merge_history(u, HISTORY_FULL, day, items, now=now)
        return len(stories)

    def _history_docs(self, u: str, collection: str) -> list[tuple[str, list[dict[str, Any]]]]:
        docs = self.db.list_docs(f"users/{u}/{collection}", page_size=20)
        return [(doc_id, list(d.get("stories") or [])) for doc_id, d in docs]

    def _load_history(self, u: str, *, month: str = "") -> list[dict[str, Any]]:
        """Return every delivered story once, in full while its full record lasts."""
        found: dict[str, dict[str, Any]] = {}
        for collection in (HISTORY_LINES, HISTORY_FULL):
            for doc_id, stories in self._history_docs(u, collection):
                if month and doc_id[:7] != month:
                    continue
                for s in stories:
                    # Firestore can take a while to remove an expired document.
                    if collection == HISTORY_LINES or not is_expired(s):
                        found[str(s.get("id") or "")] = s
        return list(found.values())

    def get_recent_headlines(self, uid: str, profile: dict[str, Any]) -> list[dict[str, Any]]:
        """Headlines from the week up to the reader's last visit, so the next issue can build on them."""
        u = validate_uid(uid)
        last = _parse_utc_dt(str(profile.get("last_seen_at") or ""))
        if last is None or profile.get("story_history") is False:
            return []
        first = (last.date() - dt.timedelta(days=7)).isoformat()
        end = (last.date() + dt.timedelta(days=1)).isoformat()
        # The short lines cover every delivered story, In Brief items included, and don't expire.
        stories: list[dict[str, Any]] = []
        for month in sorted({first[:7], end[:7]}):
            path, part = f"users/{u}/{HISTORY_LINES}/{month}", 1
            while (doc := self.db.get_doc(path if part == 1 else f"{path}.{part}")) is not None:
                stories.extend(s for s in doc.get("stories") or [] if first <= str(s.get("issue_date") or "") <= end)
                part += 1
        stories = sorted(stories, key=lambda s: str(s.get("issue_date") or ""), reverse=True)[:40]
        flags = self.read_flags(u, stories)
        return [{**line, "read": is_read} for line, is_read in zip(recent_headlines(stories), flags)]

    def keep_original(self, uid: str, content: dict[str, str], details: dict[str, Any]) -> bool:
        """Keep what an assistant sent, unless the reader turned story history off. True for the reader's first."""
        u = validate_uid(uid)
        return self._history_on(u) and self.originals.save(u, content, details, now=_utc_now())

    def stop_pending_originals(self, uid: str) -> None:
        self.originals.mark_cleared(validate_uid(uid), now=_utc_now())

    def list_originals(self, uid: str, *, limit: int = 10, date_from: str = "", date_to: str = "") -> list[dict[str, Any]]:
        cap = max(1, min(50, int(limit or 10)))
        return self.originals.list(validate_uid(uid), now=_utc_now(), limit=cap, date_from=date_from, date_to=date_to)

    def get_original(self, uid: str, original_id: str) -> dict[str, Any]:
        return self.originals.get(validate_uid(uid), _validate_doc_id(original_id), now=_utc_now())

    def delete_story_history(self, uid: str) -> dict[str, int]:
        """Delete the delivered stories, and the originals that they were made from."""
        u = validate_uid(uid)
        counts: dict[str, int] = {}
        for sub in (HISTORY_FULL, HISTORY_LINES):
            counts[sub] = sum(
                1
                for doc_id, _ in self.db.list_docs(f"users/{u}/{sub}", page_size=20)
                if self.db.delete_doc(f"users/{u}/{sub}/{doc_id}")
            )
        counts[ORIGINALS] = self.originals.clear(u)
        return counts

    # --- Saved Dispatches & Recall ---

    def save_dispatch(
        self,
        uid: str,
        story: dict[str, Any],
        *,
        issue_date: str = "",
        tags: list[str] | None = None,
        arc_title: str = "",
        timestamp_iso: str | None = None,
    ) -> dict[str, Any]:
        u = validate_uid(uid)
        story, _removed = clean_story_text(story)
        hl = _strip_html(str(story.get("headline") or ""))[:200]
        if not hl:
            raise ValueError("Cannot save a dispatch without a headline.")
        tldr = _strip_html(str(story.get("tldr_html") or story.get("tldr") or ""))[:600]
        why = _strip_html(str(story.get("why_html") or story.get("why") or ""))[:600]
        if self._is_prompt_injection(hl, tldr, why):
            raise ValueError("Dispatch rejected by write firewall.")

        now = _utc_iso(timestamp_iso)
        clean_date = (issue_date or now[:10])[:10]
        sid = f"saved-{hashlib.sha256(f'{clean_date}:{hl.lower()}'.encode('utf-8')).hexdigest()[:12]}"
        if self.db.get_doc(f"users/{u}/saved_dispatches/{sid}") is None:
            existing_saved = self.db.list_docs(f"users/{u}/saved_dispatches", page_size=300)
            if len(existing_saved) >= MAX_SAVED_DISPATCHES_PER_USER:
                raise ValueError(
                    f"Saved stories limit reached ({MAX_SAVED_DISPATCHES_PER_USER}). "
                    "Export or clear older saved stories before saving more."
                )
        rubric = _strip_html(str(story.get("rubric") or "")).upper()[:60]
        stats = [
            {"value": _strip_html(str(s.get("value") or ""))[:40], "label": _strip_html(str(s.get("label") or ""))[:80]}
            for s in (story.get("stats") or [])
            if isinstance(s, dict) and s.get("value")
        ][:5]
        sources = self._clean_sources(story.get("links") or story.get("sources") or [])
        clean_tags = sorted({_strip_html(str(t)).lower()[:32] for t in (tags or []) if str(t).strip()})[:12]
        eff_arc = _strip_html(arc_title or str(story.get("arc") or ""))[:140]
        arc_id = str(story.get("arc_id") or "").strip() or (slugify_arc_id(eff_arc) if eff_arc else "")

        if eff_arc:
            self.upsert_arc_milestone(
                u,
                eff_arc,
                arc_id=arc_id or None,
                milestone_headline=hl,
                delta=_truncate_words(tldr or hl, 35),
                sources=sources,
                rubric=rubric,
                date_iso=clean_date,
                timestamp_iso=now,
            )

        record = {
            "uid": u,
            "id": sid,
            "headline": hl,
            "rubric": rubric,
            "tldr": tldr,
            "why": why,
            "stats": stats,
            "sources": sources,
            "tags": clean_tags,
            "arc_id": arc_id,
            "issue_date": clean_date,
            "saved_at": now,
        }
        self.db.set_doc(f"users/{u}/saved_dispatches/{sid}", record)
        return record

    def remove_saved(self, uid: str, headline: str, *, issue_date: str = "") -> int:
        """Remove the saved stories with this headline, from one issue or from all of them. Return how many."""
        u = validate_uid(uid)
        story, _removed = clean_story_text({"headline": str(headline or "")})
        wanted = _strip_html(str(story.get("headline") or ""))[:200].casefold()
        if not wanted:
            raise ValueError("'headline' must be a non-empty string.")
        day = str(issue_date or "")[:10]
        removed = 0
        for sid, saved in self.db.list_docs(f"users/{u}/saved_dispatches"):
            same = str(saved.get("headline") or "").casefold() == wanted
            if same and (not day or saved.get("issue_date") == day):
                self.db.delete_doc(f"users/{u}/saved_dispatches/{sid}")
                removed += 1
        return removed

    def recall(
        self,
        uid: str,
        query: str = "",
        *,
        kind: str = "all",
        limit: int = 10,
        date_from: str = "",
        date_to: str = "",
    ) -> dict[str, Any]:
        u = validate_uid(uid)
        want = str(kind or "all").lower()
        if want not in HISTORY_KINDS:
            raise ValueError(f"'kind' must be one of: {', '.join(HISTORY_KINDS)}.")
        day_from = parse_day(date_from, field="date_from")
        day_to = parse_day(date_to, field="date_to")
        cap = max(1, min(50, int(limit or 10)))
        profile, _ = self.get_profile(u)
        tokens = [search_root(t) for t in re.findall(r"[a-z0-9.%$-]+", str(query or "").lower()) if len(t) >= 2]

        saved_docs = [d for _, d in self.db.list_docs(f"users/{u}/saved_dispatches")] if want in ("all", "saved") else []
        arc_docs = [d for _, d in self.db.list_docs(f"users/{u}/story_arcs")] if want in ("all", "arcs") else []

        if day_from or day_to:

            def _in_range(day: Any) -> bool:
                d = str(day or "")[:10]
                return bool(d) and (not day_from or d >= day_from) and (not day_to or d <= day_to)

            saved_docs = [d for d in saved_docs if _in_range(d.get("issue_date"))]
            arc_docs = [a for a in arc_docs if any(_in_range(m.get("event_date")) for m in a.get("milestones") or [])]
        delivered: list[dict[str, Any]] = []
        searched_all = True
        if want in ("all", "delivered"):
            history = self._load_history(u)
            passages, searched_all = self._search_articles(history, query, date_from=day_from, date_to=day_to)
            delivered = search_stories(
                history, query, date_from=day_from, date_to=day_to, limit=cap, passages=passages
            )

        if not tokens:
            saved_docs.sort(key=lambda d: str(d.get("saved_at") or ""), reverse=True)
            arc_docs.sort(key=lambda d: str(d.get("updated_at") or ""), reverse=True)
            return {
                "query": query,
                "last_seen_at": str(profile.get("last_seen_at") or ""),
                "saved_dispatches": saved_docs[:cap],
                "story_arcs": arc_docs[:cap],
                "delivered_stories": delivered,
                "searched_all_articles": searched_all,
            }

        def _score(blob: str, title: str) -> float:
            b_low = blob.lower()
            t_low = title.lower()
            sc = 0.0
            for tok in tokens:
                if tok in t_low:
                    sc += 3.0
                elif tok in b_low:
                    sc += 1.5
            return sc

        scored_saved: list[tuple[float, dict[str, Any]]] = []
        for s in saved_docs:
            blob = " ".join(
                [
                    str(s.get("headline") or ""),
                    str(s.get("tldr") or ""),
                    str(s.get("why") or ""),
                    " ".join(s.get("tags") or []),
                    " ".join(f"{x.get('value', '')} {x.get('label', '')}" for x in (s.get("stats") or [])),
                ]
            )
            sc = _score(blob, str(s.get("headline") or ""))
            if sc > 0:
                scored_saved.append((sc, s))

        scored_arcs: list[tuple[float, dict[str, Any]]] = []
        for a in arc_docs:
            ms_txt = " ".join(f"{m.get('headline', '')} {m.get('delta', '')}" for m in (a.get("milestones") or []))
            blob = " ".join(
                [
                    str(a.get("title") or ""),
                    " ".join(a.get("aliases") or []),
                    " ".join(a.get("entities") or []),
                    str(a.get("current_state") or ""),
                    ms_txt,
                ]
            )
            sc = _score(blob, str(a.get("title") or ""))
            if sc > 0:
                scored_arcs.append((sc, a))

        scored_saved.sort(key=lambda pair: (pair[0], str(pair[1].get("saved_at") or "")), reverse=True)
        scored_arcs.sort(key=lambda pair: (pair[0], str(pair[1].get("updated_at") or "")), reverse=True)
        return {
            "query": query,
            "last_seen_at": str(profile.get("last_seen_at") or ""),
            "saved_dispatches": [d for _, d in scored_saved[:cap]],
            "story_arcs": [d for _, d in scored_arcs[:cap]],
            "delivered_stories": delivered,
            # False when older articles were left out. A narrower date range reaches them.
            "searched_all_articles": searched_all,
        }

    def search(self, uid: str, query: str = "", *, kind: str = "all", **filters: Any) -> dict[str, Any]:
        """Search like `recall`, and add a `message` when nothing matches, with past stories to offer instead."""

        def any_found(result: dict[str, Any]) -> bool:
            return bool(result["saved_dispatches"] or result["story_arcs"] or result["delivered_stories"])

        found = self.recall(uid, query, kind=kind, **filters)
        if any_found(found):
            return found
        what, many = {"saved": ("saved story", "saved stories"), "arcs": ("Story Arc", "Story Arcs")}.get(
            str(kind or "all").lower(), ("", "")
        )
        past = self.recall(uid, query, kind="delivered", **filters)["delivered_stories"] if what else []
        # With words or dates, nothing found means nothing matched, not that the reader has none.
        asked = bool(re.search(r"[a-z0-9]{2}", str(query or "").lower()) or filters.get("date_from") or filters.get("date_to"))
        if past and not asked:
            message = (
                f"This reader has no {many} yet. Say so, then offer `delivered_stories`, "
                "which come from past issues that the reader didn't save."
            )
        elif past:
            message = (
                f"No {what} matches. Say so, then offer `delivered_stories`: "
                "they match, and they come from past issues that the reader didn't save."
            )
        elif not any_found(self.recall(uid, kind="all", limit=1)):
            message = "This reader has no saved stories or past issues yet. Say so, and offer to build an issue."
        else:
            message = "Nothing in the reader's saved stories or past issues matches. Say so, and don't answer from anything else."
        if not found.get("searched_all_articles", True):
            message += " Older articles weren't searched, so say that too, and offer to search a narrower date range."
        return {**found, "delivered_stories": past, "message": message}

    def export_snapshot(self, uid: str) -> dict[str, Any]:
        """Export user's cloud memory in portable v2.0 JSON format compatible with `cli.py memory-import`."""
        u = validate_uid(uid)
        stored = self.db.get_doc(f"users/{u}")
        profile, _ = self._profile_from_doc(stored)
        seen = [
            {k: v for k, v in d.items() if k != "ttl_at"}
            for _, d in self.db.list_docs(f"users/{u}/seen_urls")
        ]
        digested = [
            {k: v for k, v in d.items() if k != "ttl_at"}
            for _, d in self.db.list_docs(f"users/{u}/digested_sources")
        ]
        saved = [d for _, d in self.db.list_docs(f"users/{u}/saved_dispatches")]
        arcs = [d for _, d in self.db.list_docs(f"users/{u}/story_arcs")]
        return {
            "schema_version": "2.0",
            "last_seen_at": str(profile.get("last_seen_at") or ""),
            "source_checks": _source_checks(stored),
            "seen_urls": seen,
            "digested_sources": digested,
            "saved_dispatches": saved,
            "story_arcs": arcs,
            "history_months": sorted({doc_id[:7] for doc_id, _ in self._history_docs(u, HISTORY_LINES)}),
        }

    def export_history_month(self, uid: str, month: str) -> dict[str, Any]:
        """Export one month of story history as a snapshot. A longer history is too large for one call."""
        u = validate_uid(uid)
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", str(month or "")):
            raise ValueError("'history_month' must be a month like 2026-12.")
        stories = self._load_history(u, month=month)
        stories.sort(key=lambda s: (str(s.get("issue_date") or ""), str(s.get("id") or "")))
        return {"schema_version": "2.0", "history_month": month, "delivered_stories": stories}

    @_retry_conflicts
    def _import_story_arc(self, u: str, arc: dict[str, Any], *, now: str) -> bool:
        """Merge one exported Story Arc into `users/{u}/story_arcs`, preserving supersession & recency."""
        clean_title = _strip_html(str(arc.get("title") or ""))[:140]
        if not clean_title or self._is_prompt_injection(clean_title):
            return False

        clean_rubric = _strip_html(str(arc.get("rubric") or "")).upper()[:60]
        clean_q = _strip_html(str(arc.get("open_questions") or ""))[:300]
        clean_incoming_state = _strip_html(str(arc.get("current_state") or ""))[:300]
        if self._is_prompt_injection(clean_q, clean_incoming_state):
            return False

        norm_status = str(arc.get("status") or "active").lower()
        if norm_status not in _VALID_ARC_STATUSES:
            norm_status = "active"

        aid = _validate_doc_id(
            str(arc.get("arc_id") or "").strip()
            or slugify_arc_id(clean_title)
            or f"arc-{uuid.uuid4().hex[:8]}"
        )
        path = f"users/{u}/story_arcs/{aid}"
        stored, version = self.db.get_doc_with_meta(path)
        existing = stored or {}
        if not existing:
            all_arcs = self.db.list_docs(f"users/{u}/story_arcs", page_size=250)
            if len(all_arcs) >= MAX_STORY_ARCS_PER_USER:
                evictable = [
                    (doc_id, d)
                    for doc_id, d in all_arcs
                    if str(d.get("status") or "active").lower() != "active"
                ]
                evictable.sort(key=lambda pair: str(pair[1].get("updated_at") or ""))
                if evictable:
                    self.db.delete_doc(f"users/{u}/story_arcs/{evictable[0][0]}")
                else:
                    raise ValueError(
                        f"Story Arc limit reached ({MAX_STORY_ARCS_PER_USER} active arcs). "
                        "Archive or delete old arcs before creating new ones."
                    )

        milestones: list[dict[str, Any]] = list(existing.get("milestones") or [])
        existing_by_key: dict[tuple[str, str], int] = {}
        by_dest_id: dict[int, dict[str, Any]] = {}
        for m in milestones:
            if not isinstance(m, dict):
                continue
            mid = int(m.get("milestone_id") or 0)
            if mid > 0:
                by_dest_id[mid] = m
                key = (str(m.get("event_date") or m.get("date") or "")[:10], str(m.get("headline") or "").lower())
                existing_by_key.setdefault(key, mid)

        next_id = max(by_dest_id.keys(), default=0)
        raw_incoming = [m for m in (arc.get("milestones") or []) if isinstance(m, dict)]

        def _parse_int_id(val: Any) -> int | None:
            if val is None or isinstance(val, bool):
                return None
            try:
                parsed = int(val)
                return parsed if parsed > 0 else None
            except (TypeError, ValueError):
                return None

        raw_incoming.sort(
            key=lambda m: (
                str(m.get("event_date") or m.get("date") or "")[:10],
                _parse_int_id(m.get("milestone_id")) or 0,
            )
        )

        id_map: dict[int, int] = {}
        pending_supersessions: list[tuple[int, int]] = []
        max_incoming_ev_date = ""

        for m in raw_incoming:
            clean_hl = _strip_html(str(m.get("headline") or clean_title))[:200]
            clean_delta = _strip_html(str(m.get("delta") or clean_hl))[:600]
            if not clean_hl or self._is_prompt_injection(clean_hl, clean_delta):
                continue
            raw_date = str(m.get("event_date") or m.get("date") or "").strip()
            ev_date = raw_date[:10] if len(raw_date) >= 10 else now[:10]
            if ev_date > max_incoming_ev_date:
                max_incoming_ev_date = ev_date

            norm_kind = str(m.get("kind") or "update").lower()
            if norm_kind not in _VALID_MILESTONE_KINDS:
                norm_kind = "update"
            clean_srcs = self._clean_sources(m.get("sources") if isinstance(m.get("sources"), list) else None)
            orig_id = _parse_int_id(m.get("milestone_id"))
            orig_sup = _parse_int_id(m.get("supersedes_milestone_id"))

            key = (ev_date, clean_hl.lower())
            if key in existing_by_key:
                dest_id = existing_by_key[key]
                if orig_id is not None:
                    id_map[orig_id] = dest_id
                if orig_sup is not None and by_dest_id[dest_id].get("supersedes_milestone_id") is None:
                    pending_supersessions.append((dest_id, orig_sup))
            else:
                next_id += 1
                dest_id = next_id
                ms_kind = "origin" if not milestones and norm_kind == "update" else norm_kind
                new_m = {
                    "milestone_id": dest_id,
                    "event_date": ev_date,
                    "date": ev_date,
                    "kind": ms_kind,
                    "headline": clean_hl,
                    "delta": clean_delta or clean_hl,
                    "sources": clean_srcs,
                    "supersedes_milestone_id": None,
                }
                milestones.append(new_m)
                existing_by_key[key] = dest_id
                by_dest_id[dest_id] = new_m
                if orig_id is not None:
                    id_map[orig_id] = dest_id
                if orig_sup is not None:
                    pending_supersessions.append((dest_id, orig_sup))

        # Pass 2: restore remapped supersedes_milestone_id relationships
        for dest_id, orig_sup in pending_supersessions:
            mapped_sup = id_map.get(orig_sup)
            if mapped_sup is not None and mapped_sup != dest_id and dest_id in by_dest_id:
                by_dest_id[dest_id]["supersedes_milestone_id"] = mapped_sup

        milestones.sort(key=lambda m: (str(m.get("event_date") or ""), int(m.get("milestone_id") or 0)))
        if len(milestones) > 100:
            milestones = milestones[-100:]

        ex_aliases = list(existing.get("aliases") or [])
        ex_entities = list(existing.get("entities") or [])
        inc_aliases = [_strip_html(str(a))[:120] for a in (arc.get("aliases") or []) if str(a).strip()]
        inc_entities = [_strip_html(str(e))[:60] for e in (arc.get("entities") or []) if str(e).strip()]
        merged_aliases = list(dict.fromkeys(ex_aliases + inc_aliases))[:25]
        merged_entities = list(dict.fromkeys(ex_entities + inc_entities))[:40]

        raw_inc_last = str(arc.get("last_milestone_at") or arc.get("updated_at") or "").strip()
        if raw_inc_last:
            incoming_last = _utc_iso(raw_inc_last)
        elif max_incoming_ev_date:
            incoming_last = _utc_iso(f"{max_incoming_ev_date}T12:00:00Z")
        else:
            incoming_last = now
        raw_inc_updated = str(arc.get("updated_at") or "").strip()
        incoming_updated = _utc_iso(raw_inc_updated) if raw_inc_updated else incoming_last
        raw_inc_created = str(arc.get("created_at") or "").strip()
        incoming_created = _utc_iso(raw_inc_created) if raw_inc_created else incoming_last

        existing_last = str(existing.get("last_milestone_at") or existing.get("updated_at") or "")
        existing_updated = str(existing.get("updated_at") or "")
        existing_created = str(existing.get("created_at") or "")
        incoming_is_newer = (not existing) or (not existing_last) or (_ts_cmp(incoming_last, existing_last) >= 0)

        superseded_ids = {
            int(m["supersedes_milestone_id"])
            for m in milestones
            if isinstance(m, dict) and m.get("supersedes_milestone_id") is not None
        }
        active_ms = [m for m in milestones if int(m.get("milestone_id") or -1) not in superseded_ids]
        derived_latest_state = ""
        if active_ms:
            latest_m = active_ms[-1]
            derived_latest_state = _truncate_words(
                str(latest_m.get("delta") or latest_m.get("headline") or ""), 30
            )

        if incoming_is_newer:
            eff_updated = _ts_max(existing_updated, incoming_updated)
            eff_last = _ts_max(existing_last, incoming_last)
            eff_status = norm_status
            eff_open_q = clean_q or str(existing.get("open_questions") or "")
            eff_rubric = clean_rubric or str(existing.get("rubric") or "")
            eff_state = (
                _truncate_words(clean_incoming_state, 30)
                if clean_incoming_state
                else (derived_latest_state or str(existing.get("current_state") or ""))
            )
        else:
            eff_updated = existing_updated or incoming_updated
            eff_last = existing_last or incoming_last
            eff_status = str(existing.get("status") or norm_status)
            eff_open_q = str(existing.get("open_questions") or "") or clean_q
            eff_rubric = str(existing.get("rubric") or "") or clean_rubric
            eff_state = str(existing.get("current_state") or "") or (
                _truncate_words(clean_incoming_state, 30) if clean_incoming_state else derived_latest_state
            )

        eff_created = _ts_min(existing_created, incoming_created)

        doc_payload = {
            "uid": u,
            "arc_id": aid,
            "title": str(existing.get("title") or clean_title),
            "aliases": merged_aliases,
            "rubric": eff_rubric,
            "entities": merged_entities,
            "status": eff_status,
            "created_at": eff_created,
            "updated_at": eff_updated,
            "last_milestone_at": eff_last,
            "open_questions": eff_open_q,
            "current_state": eff_state,
            "milestones": milestones,
        }
        self._write_if_unchanged(path, doc_payload, version=version)
        return True

    @staticmethod
    def _snapshot_checks(snapshot: dict[str, Any], *, now: str) -> dict[str, str]:
        """Return when a snapshot last checked each source."""
        raw = snapshot.get("source_checks")
        found: list[tuple[str, Any]] = []
        if isinstance(raw, dict):
            found = [(name, when) for name in TRACKED_SOURCES if (when := raw.get(name))]
        else:
            # Local snapshots have one time for everything, so go by the newest email of each kind.
            for item in snapshot.get("digested_sources") or []:
                if isinstance(item, dict):
                    kind = str(item.get("source_kind") or "gmail")
                    found.extend((name, item.get("digested_at")) for name in tracked_sources([kind]))
        checks: dict[str, str] = {}
        for name, when in found:
            if _parse_utc_dt(when) is not None:
                checks[name] = _ts_max(checks.get(name, ""), _ts_min(_utc_iso(str(when)), now))
        return checks

    def import_snapshot(self, uid: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Merge a portable v2.0 JSON snapshot (e.g. from `cli.py memory-export`) into `users/{uid}`."""
        u = validate_uid(uid)
        if not isinstance(snapshot, dict):
            raise ValueError("'snapshot' must be a JSON object.")

        # Validate per-call limits BEFORE writing anything so large snapshots are never silently truncated.
        section_errors: list[str] = []
        sections: dict[str, list[Any]] = {}
        for sec in ("digested_sources", "seen_urls", "story_arcs", "saved_dispatches", "delivered_stories"):
            raw_sec = snapshot.get(sec)
            if raw_sec is None:
                sections[sec] = []
            elif not isinstance(raw_sec, list):
                raise ValueError(f"Snapshot field '{sec}' must be a JSON array.")
            else:
                if len(raw_sec) > MAX_IMPORT_ITEMS_PER_CALL:
                    section_errors.append(f"{sec} ({len(raw_sec)} items, max {MAX_IMPORT_ITEMS_PER_CALL})")
                sections[sec] = raw_sec

        for idx, arc in enumerate(sections["story_arcs"]):
            if isinstance(arc, dict):
                raw_ms = arc.get("milestones")
                if raw_ms is not None and not isinstance(raw_ms, list):
                    raise ValueError(f"Snapshot story_arcs[{idx}].milestones must be a JSON array.")
                if isinstance(raw_ms, list) and len(raw_ms) > 100:
                    arc_label = str(arc.get("arc_id") or arc.get("title") or f"index {idx}")
                    section_errors.append(f"story_arcs[{arc_label}].milestones ({len(raw_ms)} items, max 100)")

        if section_errors:
            raise ValueError(
                "Snapshot exceeds per-call import limits — no data was written: "
                + "; ".join(section_errors)
                + f". Split large snapshots into batches of at most {MAX_IMPORT_ITEMS_PER_CALL} items per section "
                "(and at most 100 milestones per Story Arc) and retry."
            )

        now = _utc_iso()
        default_exp = _expires_iso(now, days=SEEN_TTL_DAYS)

        dig_imported = 0
        for item in sections["digested_sources"]:
            if not isinstance(item, dict):
                continue
            sh = str(item.get("source_hash") or "").strip().lower()
            if not _HEX16_RE.fullmatch(sh):
                continue
            kind = re.sub(r"[^a-z0-9_-]+", "", str(item.get("source_kind") or "gmail").lower()) or "gmail"
            dig_at = _utc_iso(str(item.get("digested_at") or "") or None)
            exp = _utc_iso(str(item.get("expires_at") or "") or None) if item.get("expires_at") else default_exp
            if _ts_cmp(exp, now) <= 0:
                continue
            self.db.set_doc(
                f"users/{u}/digested_sources/{sh}",
                {
                    "uid": u,
                    "source_hash": sh,
                    "source_kind": kind[:24],
                    "digested_at": dig_at,
                    "expires_at": exp,
                    "ttl_at": FirestoreTimestamp(exp),
                },
            )
            dig_imported += 1

        urls_imported = 0
        for item in sections["seen_urls"]:
            if not isinstance(item, dict):
                continue
            url = unwrap_url(str(item.get("canonical_url") or item.get("url") or ""))
            uh = canonical_url_hash(url)
            if not uh:
                continue
            seen_at = _utc_iso(str(item.get("seen_at") or "") or None)
            exp = _utc_iso(str(item.get("expires_at") or "") or None) if item.get("expires_at") else default_exp
            if _ts_cmp(exp, now) <= 0:
                continue
            hl = _strip_html(str(item.get("headline") or ""))[:200]
            if self._is_prompt_injection(hl):
                continue
            self.db.set_doc(
                f"users/{u}/seen_urls/{uh}",
                {
                    "uid": u,
                    "url_hash": uh,
                    "canonical_url": url,
                    "domain": publisher_from_url(url),
                    "headline": hl,
                    "seen_at": seen_at,
                    "expires_at": exp,
                    "ttl_at": FirestoreTimestamp(exp),
                },
            )
            urls_imported += 1

        arcs_imported = 0
        for arc in sections["story_arcs"]:
            if not isinstance(arc, dict):
                continue
            try:
                if self._import_story_arc(u, arc, now=now):
                    arcs_imported += 1
            except ValueError:
                continue

        saved_imported = 0
        for item in sections["saved_dispatches"]:
            if not isinstance(item, dict) or not str(item.get("headline") or "").strip():
                continue
            tags = [str(t) for t in (item.get("tags") or []) if str(t).strip()]
            try:
                self.save_dispatch(
                    u,
                    item,
                    issue_date=str(item.get("issue_date") or ""),
                    tags=tags,
                    arc_title=str(item.get("arc") or ""),
                    timestamp_iso=str(item.get("saved_at") or "") or None,
                )
                saved_imported += 1
            except ValueError:
                continue

        history = [s for s in (story_from_snapshot(x, now=now) for x in sections["delivered_stories"]) if s]
        history_imported = self._record_stories(u, history, now=now) if history and self._history_on(u) else 0

        snap_seen = str(snapshot.get("last_seen_at") or "").strip()
        snap_checks = self._snapshot_checks(snapshot, now=now)
        if snap_seen or snap_checks:
            visit = _ts_min(_utc_iso(snap_seen), now) if snap_seen else now
            self._record_visit(u, visit, checks=snap_checks, visited=bool(snap_seen))
        effective_seen = str(self.get_profile(u)[0].get("last_seen_at") or "")

        return {
            "imported": True,
            "digested_sources_imported": dig_imported,
            "seen_urls_imported": urls_imported,
            "story_arcs_imported": arcs_imported,
            "saved_dispatches_imported": saved_imported,
            "delivered_stories_imported": history_imported,
            "last_seen_at": effective_seen,
        }

    def _delete_collections(self, u: str, names: tuple[str, ...]) -> dict[str, int]:
        return {
            name: sum(
                1
                for doc_id, _ in self.db.list_docs(f"users/{u}/{name}", page_size=250, fields=["uid"])
                if self.db.delete_doc(f"users/{u}/{name}/{doc_id}")
            )
            for name in names
        }

    def reset_reading_history(self, uid: str) -> dict[str, Any]:
        """Forget what the reader has read and been shown. Preferences, feeds, and saved stories stay."""
        u = validate_uid(uid)
        counts = self._delete_collections(u, READING_COLLECTIONS)
        counts.update(self.delete_story_history(u))
        # Last, so a reset that fails partway can be run again before the next issue starts over.
        self._clear_visits(u)
        return {"reset": True, "counts": counts}

    @_retry_conflicts
    def _clear_visits(self, u: str) -> None:
        stored, version = self.db.get_doc_with_meta(f"users/{u}")
        if stored is None:
            return
        cleared = {**stored, "last_seen_at": "", "source_checks": {}, "updated_at": _utc_iso()}
        self._write_if_unchanged(f"users/{u}", cleared, version=version)

    def delete_all_user_data(self, uid: str) -> dict[str, Any]:
        """Permanently purge all Broadsheet data belonging to `uid`."""
        u = validate_uid(uid)
        deleted_counts = self._delete_collections(u, (*READING_COLLECTIONS, "saved_dispatches"))
        deleted_counts.update(self.delete_story_history(u))
        root_deleted = self.db.delete_doc(f"users/{u}")
        deleted_counts["profile"] = 1 if root_deleted else 0
        return {"deleted": True, "counts": deleted_counts}


class _UserRenderStoreAdapter:
    """Binds a `FirestoreMemoryStore` to one authenticated `uid` for `render_bundle`."""

    def __init__(self, store: FirestoreMemoryStore, uid: str) -> None:
        self._store = store
        self._uid = uid

    def project_arcs_for_render(self, arc_refs: list[str] | set[str]) -> dict[str, dict[str, Any]]:
        return self._store.project_arcs_for_render(self._uid, arc_refs)
