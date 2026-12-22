#!/usr/bin/env python3
"""Broadsheet MCP Server — zero-dependency Model Context Protocol server (stdio + Streamable HTTP).

Exposes Broadsheet's decoupled editorial ingestion and 5-theme magazine rendering engine
to Claude Desktop, Claude Code, OpenAI Codex, OpenAI Agents SDK, Cursor, and remote HTTP
MCP clients using Python 3.10+ standard library only.

Usage:
  # Local stdio transport (default — Claude Desktop, Claude Code, Codex, Agents SDK, Cursor)
  python3 skills/broadsheet/scripts/mcp_server.py

  # Optional Streamable HTTP transport (for remote / ChatGPT Web MCP deployments)
  python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8787
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import uuid
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from core.net import URLSecurityError  # noqa: E402
from core.profile import load_profile, write_profile_template  # noqa: E402
from core.schema import validate_bundle  # noqa: E402
from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from ingest.rss_adapter import ingest_rss  # noqa: E402
from render.engine import list_themes, render_bundle  # noqa: E402

SERVER_NAME = "broadsheet"
SERVER_VERSION = "1.6.0"
SUPPORTED_PROTOCOL_VERSIONS = {
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
}
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
MAX_CACHED_ISSUES = 32
MAX_HTTP_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB
ALLOWED_PROFILE_KEYS = {
    "publication",
    "subtitle",
    "reader_lens",
    "theme",
    "rss_feeds",
    "gmail_query",
    "digested_label",
    "issue_count",
}


class BroadsheetMCPServer:
    """Zero-dependency MCP JSON-RPC 2.0 dispatcher for Broadsheet."""

    def __init__(self, *, remote_mode: bool = False) -> None:
        self.remote_mode = remote_mode
        self._lock = threading.Lock()
        self._issues: OrderedDict[str, dict[str, Any]] = OrderedDict()

    # ------------------------------------------------------------------
    # Issue cache helpers
    # ------------------------------------------------------------------
    def _store_issue(
        self,
        bundle: dict[str, Any],
        *,
        theme: str = "new-yorker",
        html_text: str | None = None,
    ) -> str:
        issue_id = f"issue-{uuid.uuid4().hex[:8]}"
        with self._lock:
            self._issues[issue_id] = {
                "issue_id": issue_id,
                "bundle": bundle,
                "theme": theme,
                "html": html_text,
            }
            while len(self._issues) > MAX_CACHED_ISSUES:
                self._issues.popitem(last=False)
        return issue_id

    def _get_cached_issue(self, issue_id: str) -> dict[str, Any]:
        with self._lock:
            if not self._issues:
                raise ValueError("No issues have been built in this session yet.")
            if issue_id in ("latest", ""):
                return next(reversed(self._issues.values()))
            if issue_id not in self._issues:
                raise ValueError(f"Unknown issue_id '{issue_id}'. Build or ingest an issue first.")
            return self._issues[issue_id]

    @staticmethod
    def _summarize_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
        editions = bundle.get("editions") or []
        latest = editions[0] if editions else {}
        stories = latest.get("stories") or []
        return {
            "publication": bundle.get("publication", "BROADSHEET"),
            "edition_count": len(editions),
            "date": latest.get("date_iso", ""),
            "story_count": len(stories),
            "total_read_minutes": latest.get("total_read_minutes", 0),
            "headlines": [
                {
                    "number": s.get("number"),
                    "rubric": s.get("rubric", ""),
                    "headline": s.get("headline", ""),
                    "read_minutes": s.get("read_minutes", 1),
                    "source_count": len(s.get("links") or []),
                }
                for s in stories
            ],
        }

    # ------------------------------------------------------------------
    # Tool definitions (with inputSchema, outputSchema, annotations)
    # ------------------------------------------------------------------
    def list_tools(self) -> list[dict[str, Any]]:
        theme_ids = [t["id"] for t in list_themes()] or [
            "new-yorker",
            "smart-brevity",
            "salmon-broadsheet",
            "minimal-brief",
            "dev-digest",
        ]
        tools = [
            {
                "name": "broadsheet_list_themes",
                "description": (
                    "List all built-in Broadsheet magazine visual themes with descriptions, "
                    "persona fit, and signature layout features."
                ),
                "annotations": {
                    "title": "List Broadsheet Themes",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "themes": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "displayName": {"type": "string"},
                                    "description": {"type": "string"},
                                    "version": {"type": "string"},
                                },
                                "required": ["id", "displayName", "description"],
                            },
                        }
                    },
                    "required": ["themes"],
                },
            },
            {
                "name": "broadsheet_ingest_markdown",
                "description": (
                    "Parse structured Broadsheet Markdown (e.g., synthesized from Gmail newsletters "
                    "or pasted notes) into a validated Issue Bundle JSON v1.0 with zero-overlap "
                    "anti-repetition guardrails. Caches the issue and returns an issue_id."
                ),
                "annotations": {
                    "title": "Ingest Markdown Digest",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "markdown": {"type": "string", "description": "Structured editorial Markdown digest."},
                        "publication": {"type": "string", "description": "Optional masthead title override."},
                        "subtitle": {"type": "string", "description": "Optional masthead subtitle override."},
                        "reader_lens": {"type": "string", "description": "Optional Why It Matters lens label."},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "date": {"type": "string", "description": "Optional ISO date/timestamp (e.g. 2026-12-22)."},
                        "source_kind": {"type": "string", "default": "markdown"},
                        "include_bundle": {"type": "boolean", "default": True},
                    },
                    "required": ["markdown"],
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "resource_uri": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                    },
                    "required": ["issue_id", "resource_uri", "summary"],
                },
            },
            {
                "name": "broadsheet_ingest_rss",
                "description": (
                    "Fetch and parse one or more public HTTP(S) RSS 2.0 or Atom feed URLs into a "
                    "validated Issue Bundle JSON v1.0. Enforces SSRF protection, redirect limits, "
                    "payload size caps, and XXE filtering."
                ),
                "annotations": {
                    "title": "Ingest Public RSS/Atom Feeds",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": False,
                    "openWorldHint": True,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": 20,
                            "description": "Public http:// or https:// RSS/Atom feed URLs.",
                        },
                        "max_stories": {"type": "integer", "minimum": 1, "maximum": 25, "default": 8},
                        "since_hours": {"type": "integer", "minimum": 1, "maximum": 720},
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "include_bundle": {"type": "boolean", "default": True},
                    },
                    "required": ["urls"],
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "resource_uri": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                    },
                    "required": ["issue_id", "resource_uri", "summary"],
                },
            },
            {
                "name": "broadsheet_render",
                "description": (
                    "Render an Issue Bundle JSON (supplied directly or referenced by cached issue_id) "
                    "into a sanitized, self-contained HTML magazine using any of Broadsheet's 5 themes."
                ),
                "annotations": {
                    "title": "Render Issue to HTML Magazine",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string", "description": "Cached issue_id (or 'latest')."},
                        "bundle": {"type": "object", "description": "Direct Issue Bundle JSON v1.0 object."},
                        "theme": {"type": "string", "enum": theme_ids, "default": "new-yorker"},
                        "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                        "offline": {
                            "type": "boolean",
                            "default": False,
                            "description": "Omit external Google Fonts links in browser target mode.",
                        },
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "output_path": {
                            "type": "string",
                            "description": "Optional local file path to write HTML (local stdio mode only).",
                        },
                        "include_html": {"type": "boolean", "default": True},
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "theme": {"type": "string"},
                        "target": {"type": "string"},
                        "offline": {"type": "boolean"},
                        "html_bytes": {"type": "integer"},
                        "output_path": {"type": "string"},
                        "summary": {"type": "object"},
                        "html": {"type": "string"},
                    },
                    "required": ["issue_id", "theme", "target", "offline", "html_bytes", "summary"],
                },
            },
            {
                "name": "broadsheet_build",
                "description": (
                    "One-shot ingest and render: pass either structured `markdown` OR public `rss_urls` "
                    "to build a zero-overlap Issue Bundle and render a self-contained HTML magazine."
                ),
                "annotations": {
                    "title": "Build Broadsheet Magazine Issue",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": False,
                    "openWorldHint": True,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "markdown": {"type": "string", "description": "Structured editorial Markdown digest."},
                        "rss_urls": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": 20,
                            "description": "Public RSS/Atom feed URLs (used if markdown is not provided).",
                        },
                        "theme": {"type": "string", "enum": theme_ids, "default": "new-yorker"},
                        "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                        "offline": {"type": "boolean", "default": False},
                        "max_stories": {"type": "integer", "minimum": 1, "maximum": 25, "default": 8},
                        "since_hours": {"type": "integer", "minimum": 1, "maximum": 720},
                        "publication": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "reader_lens": {"type": "string"},
                        "issue_number": {"type": "integer", "minimum": 1, "default": 1},
                        "date": {"type": "string"},
                        "source_kind": {"type": "string"},
                        "output_path": {
                            "type": "string",
                            "description": "Optional local file path to write HTML (local stdio mode only).",
                        },
                        "include_html": {"type": "boolean", "default": True},
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "resource_uri": {"type": "string"},
                        "theme": {"type": "string"},
                        "target": {"type": "string"},
                        "offline": {"type": "boolean"},
                        "html_bytes": {"type": "integer"},
                        "output_path": {"type": "string"},
                        "summary": {"type": "object"},
                        "html": {"type": "string"},
                    },
                    "required": ["issue_id", "resource_uri", "theme", "target", "offline", "html_bytes", "summary"],
                },
            },
            {
                "name": "broadsheet_get_issue",
                "description": (
                    "Retrieve a previously built issue from the current session by `issue_id` "
                    "(or 'latest') as a compact summary, full Issue Bundle JSON, or re-rendered HTML."
                ),
                "annotations": {
                    "title": "Get Cached Broadsheet Issue",
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string", "default": "latest"},
                        "format": {"type": "string", "enum": ["summary", "json", "html"], "default": "summary"},
                        "theme": {"type": "string", "enum": theme_ids},
                        "target": {"type": "string", "enum": ["browser", "antigravity"], "default": "browser"},
                        "offline": {"type": "boolean", "default": False},
                    },
                    "additionalProperties": False,
                },
                "outputSchema": {
                    "type": "object",
                    "properties": {
                        "issue_id": {"type": "string"},
                        "theme": {"type": "string"},
                        "summary": {"type": "object"},
                        "bundle": {"type": "object"},
                        "html": {"type": "string"},
                    },
                    "required": ["issue_id", "theme", "summary"],
                },
            },
        ]

        if not self.remote_mode:
            tools.append(
                {
                    "name": "broadsheet_profile",
                    "description": (
                        "Read or update local Broadsheet display and feed preferences in "
                        "~/.config/broadsheet/profile.json (never stores credentials or email bodies)."
                    ),
                    "annotations": {
                        "title": "Manage Local Broadsheet Profile",
                        "readOnlyHint": False,
                        "destructiveHint": False,
                        "idempotentHint": True,
                        "openWorldHint": False,
                    },
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["get", "set"], "default": "get"},
                            "updates": {
                                "type": "object",
                                "description": (
                                    "Allowed keys for action='set': publication, subtitle, reader_lens, "
                                    "theme, rss_feeds, gmail_query, digested_label, issue_count."
                                ),
                                "additionalProperties": False,
                                "properties": {
                                    "publication": {"type": "string"},
                                    "subtitle": {"type": "string"},
                                    "reader_lens": {"type": "string"},
                                    "theme": {"type": "string", "enum": theme_ids},
                                    "rss_feeds": {"type": "array", "items": {"type": "string"}},
                                    "gmail_query": {"type": "string"},
                                    "digested_label": {"type": "string"},
                                    "issue_count": {"type": "integer", "minimum": 1, "maximum": 30},
                                },
                            },
                        },
                        "additionalProperties": False,
                    },
                    "outputSchema": {
                        "type": "object",
                        "properties": {
                            "profile": {"type": "object"},
                            "saved_path": {"type": "string"},
                        },
                        "required": ["profile"],
                    },
                }
            )
        return tools

    # ------------------------------------------------------------------
    # Tool execution
    # ------------------------------------------------------------------
    def _load_defaults(self) -> dict[str, Any]:
        if self.remote_mode:
            return {
                "publication": "BROADSHEET",
                "subtitle": "A Curated Daily Chronicle",
                "reader_lens": "Strategic Lens",
                "theme": "new-yorker",
            }
        return load_profile()

    def _maybe_write_output(self, output_path: str | None, html_text: str) -> str | None:
        if not output_path:
            return None
        if self.remote_mode:
            raise ValueError("Writing to local output_path is disabled in remote HTTP mode.")
        target = Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html_text, encoding="utf-8")
        return str(target)

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments if isinstance(arguments, dict) else {}
        try:
            structured = self._dispatch_tool(name, args)
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(structured, ensure_ascii=False),
                    }
                ],
                "structuredContent": structured,
                "isError": False,
            }
        except (ValueError, FileNotFoundError, RuntimeError, URLSecurityError) as exc:
            err_payload = {"error": str(exc), "error_type": type(exc).__name__}
            return {
                "content": [{"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}],
                "isError": True,
            }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        defaults = self._load_defaults()

        if name == "broadsheet_list_themes":
            themes = [
                {
                    "id": t["id"],
                    "displayName": t.get("displayName", t["id"]),
                    "description": t.get("description", ""),
                    "version": t.get("version", SERVER_VERSION),
                }
                for t in list_themes()
            ]
            return {"themes": themes}

        if name == "broadsheet_ingest_markdown":
            md = args.get("markdown")
            if not isinstance(md, str) or not md.strip():
                raise ValueError("'markdown' must be a non-empty string.")
            bundle = ingest_markdown(
                md,
                issue_number=int(args.get("issue_number") or 1),
                timestamp_iso=args.get("date"),
                publication=args.get("publication") or defaults["publication"],
                subtitle=args.get("subtitle") or defaults["subtitle"],
                reader_lens=args.get("reader_lens") or defaults["reader_lens"],
                source_kind=args.get("source_kind") or "markdown",
            )
            issue_id = self._store_issue(bundle)
            out: dict[str, Any] = {
                "issue_id": issue_id,
                "resource_uri": f"broadsheet://issues/{issue_id}",
                "summary": self._summarize_bundle(bundle),
            }
            if args.get("include_bundle", True):
                out["bundle"] = bundle
            return out

        if name == "broadsheet_ingest_rss":
            urls = args.get("urls")
            if not isinstance(urls, list) or not urls or not all(isinstance(u, str) for u in urls):
                raise ValueError("'urls' must be a non-empty list of public http(s) feed URLs.")
            bundle = ingest_rss(
                urls,
                max_stories=int(args.get("max_stories") or 8),
                since_hours=int(args["since_hours"]) if args.get("since_hours") is not None else None,
                issue_number=int(args.get("issue_number") or 1),
                publication=args.get("publication") or defaults["publication"],
                subtitle=args.get("subtitle") or defaults["subtitle"],
                reader_lens=args.get("reader_lens") or defaults["reader_lens"],
                allow_local_files=False,
            )
            issue_id = self._store_issue(bundle)
            out = {
                "issue_id": issue_id,
                "resource_uri": f"broadsheet://issues/{issue_id}",
                "summary": self._summarize_bundle(bundle),
            }
            if args.get("include_bundle", True):
                out["bundle"] = bundle
            return out

        if name == "broadsheet_render":
            bundle = args.get("bundle")
            issue_id = args.get("issue_id")
            if bundle is None:
                cached = self._get_cached_issue(issue_id or "latest")
                bundle = cached["bundle"]
                issue_id = cached["issue_id"]
            else:
                if not isinstance(bundle, dict):
                    raise ValueError("'bundle' must be a valid Issue Bundle JSON object.")
                errors = validate_bundle(bundle)
                if errors:
                    raise ValueError("Invalid Issue Bundle JSON: " + "; ".join(errors))
                issue_id = self._store_issue(bundle)

            theme = args.get("theme") or defaults.get("theme") or "new-yorker"
            target = args.get("target") or "browser"
            offline = bool(args.get("offline", False))
            html_out = render_bundle(
                bundle,
                theme_name=theme,
                target=target,
                offline=offline,
                publication_override=args.get("publication"),
                subtitle_override=args.get("subtitle"),
                lens_override=args.get("reader_lens"),
            )
            with self._lock:
                if issue_id in self._issues:
                    self._issues[issue_id]["theme"] = theme
                    self._issues[issue_id]["html"] = html_out

            written_path = self._maybe_write_output(args.get("output_path"), html_out)
            res: dict[str, Any] = {
                "issue_id": issue_id,
                "theme": theme,
                "target": target,
                "offline": offline,
                "html_bytes": len(html_out.encode("utf-8")),
                "summary": self._summarize_bundle(bundle),
            }
            if written_path:
                res["output_path"] = written_path
            if args.get("include_html", True):
                res["html"] = html_out
            return res

        if name == "broadsheet_build":
            md = args.get("markdown")
            rss_urls = args.get("rss_urls")
            if bool(md) == bool(rss_urls):
                raise ValueError("Provide exactly one of 'markdown' or 'rss_urls'.")

            if md:
                bundle = ingest_markdown(
                    md,
                    issue_number=int(args.get("issue_number") or 1),
                    timestamp_iso=args.get("date"),
                    publication=args.get("publication") or defaults["publication"],
                    subtitle=args.get("subtitle") or defaults["subtitle"],
                    reader_lens=args.get("reader_lens") or defaults["reader_lens"],
                    source_kind=args.get("source_kind") or "markdown",
                )
            else:
                if not isinstance(rss_urls, list) or not all(isinstance(u, str) for u in rss_urls):
                    raise ValueError("'rss_urls' must be a list of public http(s) URLs.")
                bundle = ingest_rss(
                    rss_urls,
                    max_stories=int(args.get("max_stories") or 8),
                    since_hours=int(args["since_hours"]) if args.get("since_hours") is not None else None,
                    issue_number=int(args.get("issue_number") or 1),
                    publication=args.get("publication") or defaults["publication"],
                    subtitle=args.get("subtitle") or defaults["subtitle"],
                    reader_lens=args.get("reader_lens") or defaults["reader_lens"],
                    allow_local_files=False,
                )

            theme = args.get("theme") or defaults.get("theme") or "new-yorker"
            target = args.get("target") or "browser"
            offline = bool(args.get("offline", False))
            html_out = render_bundle(bundle, theme_name=theme, target=target, offline=offline)
            issue_id = self._store_issue(bundle, theme=theme, html_text=html_out)
            written_path = self._maybe_write_output(args.get("output_path"), html_out)

            res = {
                "issue_id": issue_id,
                "resource_uri": f"broadsheet://issues/{issue_id}",
                "theme": theme,
                "target": target,
                "offline": offline,
                "html_bytes": len(html_out.encode("utf-8")),
                "summary": self._summarize_bundle(bundle),
            }
            if written_path:
                res["output_path"] = written_path
            if args.get("include_html", True):
                res["html"] = html_out
            return res

        if name == "broadsheet_get_issue":
            cached = self._get_cached_issue(str(args.get("issue_id") or "latest"))
            fmt = args.get("format") or "summary"
            theme = args.get("theme") or cached["theme"] or "new-yorker"
            out = {
                "issue_id": cached["issue_id"],
                "theme": theme,
                "summary": self._summarize_bundle(cached["bundle"]),
            }
            if fmt == "json":
                out["bundle"] = cached["bundle"]
            elif fmt == "html":
                target = args.get("target") or "browser"
                offline = bool(args.get("offline", False))
                out["html"] = render_bundle(
                    cached["bundle"],
                    theme_name=theme,
                    target=target,
                    offline=offline,
                )
            return out

        if name == "broadsheet_profile":
            if self.remote_mode:
                raise ValueError("Local profile management is disabled in remote HTTP mode.")
            action = args.get("action") or "get"
            if action == "get":
                return {"profile": load_profile()}
            if action == "set":
                updates = args.get("updates")
                if not isinstance(updates, dict) or not updates:
                    raise ValueError("'updates' must be a non-empty object when action='set'.")
                unknown = set(updates.keys()) - ALLOWED_PROFILE_KEYS
                if unknown:
                    raise ValueError(f"Unsupported profile key(s): {', '.join(sorted(unknown))}")
                current = load_profile()
                current.update(updates)
                target_path = Path.home() / ".config" / "broadsheet" / "profile.json"
                saved = write_profile_template(target_path, overrides=current)
                return {"profile": load_profile(str(saved)), "saved_path": str(saved)}
            raise ValueError(f"Unsupported profile action '{action}'.")

        raise ValueError(f"Unknown tool '{name}'.")

    # ------------------------------------------------------------------
    # Resources & Prompts
    # ------------------------------------------------------------------
    def list_resources(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = [
            {
                "uri": "broadsheet://themes",
                "name": "Broadsheet Themes",
                "description": "Catalog of all built-in Broadsheet reading themes.",
                "mimeType": "application/json",
            },
            {
                "uri": "broadsheet://schema/v1",
                "name": "Issue Bundle JSON v1.0 Schema Reference",
                "description": "Documentation for Broadsheet's decoupled content-to-theme JSON contract.",
                "mimeType": "text/markdown",
            },
        ]
        with self._lock:
            for issue_id, item in self._issues.items():
                pub = item["bundle"].get("publication", "BROADSHEET")
                resources.append(
                    {
                        "uri": f"broadsheet://issues/{issue_id}",
                        "name": f"{pub} ({issue_id} JSON)",
                        "description": "Validated Issue Bundle JSON v1.0 for this session issue.",
                        "mimeType": "application/json",
                    }
                )
                resources.append(
                    {
                        "uri": f"broadsheet://issues/{issue_id}/html",
                        "name": f"{pub} ({issue_id} HTML)",
                        "description": f"Rendered magazine HTML ({item['theme']} theme).",
                        "mimeType": "text/html",
                    }
                )
        return resources

    def read_resource(self, uri: str) -> list[dict[str, Any]]:
        if uri == "broadsheet://themes":
            return [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(self._dispatch_tool("broadsheet_list_themes", {}), indent=2),
                }
            ]
        if uri == "broadsheet://schema/v1":
            schema_doc = SKILL_ROOT / "references" / "schema.md"
            text = schema_doc.read_text(encoding="utf-8") if schema_doc.exists() else "# Issue Bundle JSON v1.0"
            return [{"uri": uri, "mimeType": "text/markdown", "text": text}]
        if uri.startswith("broadsheet://issues/"):
            rest = uri[len("broadsheet://issues/") :]
            if rest.endswith("/html"):
                issue_id = rest[: -len("/html")]
                cached = self._get_cached_issue(issue_id)
                html_text = cached.get("html") or render_bundle(
                    cached["bundle"], theme_name=cached.get("theme") or "new-yorker", target="browser"
                )
                return [{"uri": uri, "mimeType": "text/html", "text": html_text}]
            cached = self._get_cached_issue(rest)
            return [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(cached["bundle"], indent=2, ensure_ascii=False),
                }
            ]
        raise ValueError(f"Unknown resource URI '{uri}'.")

    def list_prompts(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "morning-briefing",
                "description": (
                    "Zero-overlap MECE editorial workflow for turning unread newsletters, RSS feeds, "
                    "or notes into a Broadsheet interactive magazine issue."
                ),
                "arguments": [
                    {
                        "name": "theme",
                        "description": "Preferred visual theme (new-yorker, smart-brevity, salmon-broadsheet, minimal-brief, dev-digest).",
                        "required": False,
                    },
                    {
                        "name": "reader_lens",
                        "description": "Role perspective for Why It Matters (e.g., Product Leader Lens, Staff Engineer Lens).",
                        "required": False,
                    },
                ],
            }
        ]

    def get_prompt(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        if name != "morning-briefing":
            raise ValueError(f"Unknown prompt '{name}'.")
        args = arguments if isinstance(arguments, dict) else {}
        theme = args.get("theme") or "new-yorker"
        lens = args.get("reader_lens") or "Strategic Lens"
        instructions = (
            f"Build today's Broadsheet morning briefing using the '{theme}' theme and '{lens}' perspective.\n\n"
            "Editorial rules:\n"
            "1. Cluster overlapping newsletters/feeds into 3-6 mutually exclusive (MECE) stories.\n"
            "2. Zero repetition: What's the TL;DR states facts; Why It Matters states role-specific impact; "
            "By the Numbers lists unique metrics; More Details adds technical/market depth without recapping TL;DR.\n"
            "3. Attach direct primary source URLs tagged as Primary, Paper, Reporting, or Analysis.\n"
            "4. If reading from a connected Gmail tool, ask for explicit confirmation before modifying Gmail "
            "labels or marking threads as read, and never store email bodies or credentials in profile.json.\n"
            "5. Call `broadsheet_build` with the structured Markdown (or `rss_urls`) to render the interactive magazine."
        )
        return {
            "description": "Broadsheet zero-overlap morning magazine workflow",
            "messages": [{"role": "user", "content": {"type": "text", "text": instructions}}],
        }

    # ------------------------------------------------------------------
    # JSON-RPC 2.0 request handler
    # ------------------------------------------------------------------
    def handle_message(self, msg: Any) -> dict[str, Any] | None:
        if not isinstance(msg, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request"},
            }

        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # JSON-RPC notifications have no 'id' -> no response emitted
        if req_id is None:
            return None

        if not isinstance(method, str):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Missing method name"},
            }

        try:
            if method == "initialize":
                client_ver = params.get("protocolVersion")
                negotiated = (
                    client_ver if client_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
                )
                result: Any = {
                    "protocolVersion": negotiated,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.list_tools()}
            elif method == "tools/call":
                tool_name = params.get("name")
                if not isinstance(tool_name, str):
                    raise KeyError("Missing required 'name' parameter for tools/call.")
                result = self.call_tool(tool_name, params.get("arguments"))
            elif method == "resources/list":
                result = {"resources": self.list_resources()}
            elif method == "resources/read":
                uri = params.get("uri")
                if not isinstance(uri, str):
                    raise KeyError("Missing required 'uri' parameter for resources/read.")
                result = {"contents": self.read_resource(uri)}
            elif method == "prompts/list":
                result = {"prompts": self.list_prompts()}
            elif method == "prompts/get":
                pname = params.get("name")
                if not isinstance(pname, str):
                    raise KeyError("Missing required 'name' parameter for prompts/get.")
                result = self.get_prompt(pname, params.get("arguments"))
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except ValueError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": f"Internal error: {exc}"},
            }


def serve_stdio(server: BroadsheetMCPServer) -> int:
    """Run line-delimited JSON-RPC 2.0 MCP loop over stdin/stdout."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        response = server.handle_message(payload)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def serve_http(server: BroadsheetMCPServer, host: str, port: int) -> int:
    """Run optional MCP Streamable HTTP transport (POST /mcp + GET /healthz)."""

    class _MCPHTTPHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            sys.stderr.write(f"[broadsheet-mcp-http] {self.address_string()} - {fmt % args}\n")

        def _send_json(self, status: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.rstrip("/") == "/healthz":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "server": SERVER_NAME,
                        "version": SERVER_VERSION,
                        "transport": "streamable-http",
                    },
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found. POST JSON-RPC 2.0 to /mcp."})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.rstrip("/") != "/mcp":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "POST JSON-RPC 2.0 requests to /mcp."})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header."})
                return
            if length <= 0 or length > MAX_HTTP_BODY_BYTES:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": f"Body length must be between 1 and {MAX_HTTP_BODY_BYTES} bytes."},
                )
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                )
                return

            if isinstance(payload, list):
                responses = [r for r in (server.handle_message(item) for item in payload) if r is not None]
                if not responses:
                    self.send_response(HTTPStatus.ACCEPTED)
                    self.end_headers()
                    return
                self._send_json(HTTPStatus.OK, responses)
                return

            resp = server.handle_message(payload)
            if resp is None:
                self.send_response(HTTPStatus.ACCEPTED)
                self.end_headers()
                return
            self._send_json(HTTPStatus.OK, resp)

    httpd = ThreadingHTTPServer((host, port), _MCPHTTPHandler)
    sys.stderr.write(f"Broadsheet MCP Streamable HTTP server listening on http://{host}:{port}/mcp\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="broadsheet-mcp",
        description="Broadsheet zero-dependency Model Context Protocol server (stdio or Streamable HTTP).",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="MCP transport mode: 'stdio' (default for local clients) or 'http' (Streamable HTTP).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for --transport http (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8787, help="Bind port for --transport http (default: 8787).")
    args = parser.parse_args(argv)

    server = BroadsheetMCPServer(remote_mode=(args.transport == "http"))
    if args.transport == "http":
        return serve_http(server, args.host, args.port)
    return serve_stdio(server)


if __name__ == "__main__":
    raise SystemExit(main())
