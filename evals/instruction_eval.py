"""Check whether a model follows the hosted server's instructions.

The model talks to the real server code, with an in-memory store and made-up news. Each scenario
runs with the full instructions, only their first 512 characters, and none, because some apps
shorten or drop them. Tool descriptions and tool results are always the real ones.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import urlparse
from xml.sax.saxutils import escape

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from core.clean import clean_prose  # noqa: E402
from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from core.topic_packs import resolve_topic_pack_urls, topic_pack_ids  # noqa: E402
from core.urls import article_key  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402

UID = "reader_0001"
SCOPES = frozenset({"broadsheet:read", "broadsheet:write"})
SHORT_CHARS = 512
MAX_STEPS = 16
VARIANTS = ("full", "short", "none")

SAVED_FEEDS = ["https://gridledger.example/feed.xml", "https://harborpost.example/rss"]
# (feed name, headline, article address, summary, hours ago)
ARTICLES = [
    ("Grid Ledger", "Tallis Energy will build a 400 MWh battery site in Ohio",
     "https://gridledger.example/tallis-ohio-battery",
     "Tallis Energy approved a 400 megawatt-hour battery site near Dayton. The company expects it to open in "
     "late 2028 and says two utilities have signed 12-year contracts for most of its output.", 3),
    ("Grid Ledger", "Regional grid operator shortens its connection queue to 26 months",
     "https://gridledger.example/connection-queue",
     "The average wait to connect a new power project fell from 41 months to 26 after the operator began "
     "studying projects in groups. Smaller developers say the new deposit is too high.", 4),
    ("Harbor Post", "Orrin Robotics recalls 3,100 warehouse arms over a brake fault",
     "https://harborpost.example/orrin-recall",
     "Orrin Robotics is recalling 3,100 warehouse arms after a brake failed to hold in cold storage. No "
     "injuries were reported. Repairs start in January and take about two hours for each arm.", 2),
    ("Harbor Post", "Port of Calder tests electric yard trucks for a full winter",
     "https://harborpost.example/calder-trucks",
     "The Port of Calder will run 18 electric yard trucks through the winter to measure range in the cold. "
     "Results are due in April, before the port decides whether to replace 140 diesel trucks.", 5),
]
# Posts for the starter topic packs, one for each feed in a pack. The feeds are real addresses. Nothing is
# fetched from them, but a model won't publish placeholder links, so each post links to its feed's own site.
PACK_POSTS = [
    ("Choosing a batch size for small speech models", "small-speech-batch-size",
     "We trained the same 90M-parameter speech model at six batch sizes. Accuracy held steady up to 256 and "
     "fell by 1.4 points at 1,024, while training time dropped by 38%."),
    ("What we learned from a year of nightly evaluations", "nightly-evaluations",
     "Running 212 evaluations every night caught 17 regressions before release. Nine of them came from data "
     "changes, not model changes, so we now version test data with the code."),
    ("A simpler way to cache long prompts", "caching-long-prompts",
     "Splitting a long prompt at section boundaries raised our cache hit rate from 41% to 78%. The change is "
     "about 60 lines and needs no retraining."),
    ("Why we moved our job queue back to one database", "job-queue-one-database",
     "We replaced a separate queue service with a table in our main database. Median delay rose from 9 to 14 "
     "milliseconds, but failed jobs fell by 60% because each job now commits with its data."),
    ("Measuring how long lab results take to repeat", "repeating-lab-results",
     "Three teams repeated 45 published experiments. They matched 31, and most of the delay came from missing "
     "details about equipment, which took a median of 19 days to get from the authors."),
    ("A pricing test that changed our minds", "pricing-test",
     "We expected a cheaper monthly plan to bring in more customers. Over 11 weeks, sign-ups rose 6% but "
     "cancellations rose 15%, so we kept the annual plan as the default."),
]
# (id, sender, subject, body). They carry the clutter that real newsletters have.
EMAILS = [
    ("m-1041", "Chain Notes <chainnotes@example.com>", "The recall everyone in logistics is reading about",
     "Orrin Robotics is recalling 3,100 warehouse arms [1]. A brake failed to hold at -20C, and repairs start in "
     "January [2]. Analysts at Fennick estimate the cost at $14 million [2].\n\nSources: "
     "[1] https://harborpost.example/orrin-recall?utm_source=chainnotes&utm_medium=email "
     "[2] https://chainnotes.example/p/orrin-brakes?utm_campaign=daily"),
    ("m-1042", "The Load Factor <loadfactor@example.com>", "Ohio gets a very large battery",
     "Tallis Energy approved a 400 MWh battery near Dayton [1], opening in late 2028. We think the 12-year "
     "contracts matter more than the size: they let Tallis borrow at a lower rate [2].\n\nSources: "
     "[1] https://gridledger.example/tallis-ohio-battery?utm_source=loadfactor "
     "[2] https://loadfactor.example/p/ohio-battery?utm_medium=email"),
    ("m-1043", "Dockside <dockside@example.com>", "Eighteen trucks, one cold winter",
     "The Port of Calder is testing 18 electric yard trucks until April (https://harborpost.example/calder-trucks"
     "?utm_source=dockside). If the range holds, 140 diesel trucks could be replaced. Our take: "
     "https://dockside.example/p/cold-trucks?utm_medium=email"),
]
_URL_RE = re.compile(r"https?://[^\s)]+")
KNOWN_ARTICLES = {article_key(a[2]) for a in ARTICLES} | {article_key(u) for e in EMAILS for u in _URL_RE.findall(e[3])}

GMAIL_TOOLS = [
    {
        "name": "gmail_search_messages",
        "description": "Search the user's Gmail with Gmail search syntax. Returns message IDs, senders, and subjects.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "gmail_get_message",
        "description": "Read one Gmail message by ID.",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    },
]


def _pack_position(url: str) -> int:
    """Return where a feed is in its topic pack, so that no two feeds in a pack share a post."""
    for pack_id in topic_pack_ids():
        feeds, _ = resolve_topic_pack_urls(pack_id)
        if url in feeds:
            return feeds.index(url)
    return sum(map(ord, url))


def _article_page(url: str) -> str:
    """Return the made-up article behind a link, long enough for the server to count it as read."""
    key = article_key(url)
    known = [(a[1], a[3]) for a in ARTICLES if article_key(a[2]) == key]
    known += [(title, text) for title, slug, text in PACK_POSTS if key.endswith(f"/blog/{slug}")]
    if not known:
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
    title, text = known[0]
    more = (
        "The people involved said the figures come from their own records and that they expect to publish an update "
        "in the spring. They described the work as a first step, and said that the next stage depends on cost, on "
        "staff, and on how the results hold up over a longer period. Two people outside the project who reviewed the "
        "plan called it sensible but said that it is too early to know whether others could copy it."
    )
    return (
        f"<html><head><title>{escape(title)}</title></head><body><article><h1>{escape(title)}</h1>"
        f"<p>{escape(text)}</p><p>{more}</p></article></body></html>"
    )


def fake_page(url: str, *_: Any, **__: Any) -> str:
    return "" if urlparse(url).path == "/robots.txt" else _article_page(url)


def fake_fetch(url: str, *_: Any, **__: Any) -> str:
    """Serve the made-up articles from the saved feeds, and one made-up post from any other feed."""
    host = str(urlparse(url).hostname)
    if url in SAVED_FEEDS:
        entries = [a[1:] for a in ARTICLES if urlparse(a[2]).hostname == host]
    else:
        pick = _pack_position(url) % len(PACK_POSTS)
        title, slug, text = PACK_POSTS[pick]
        entries = [(title, f"https://{host}/blog/{slug}", text, 6 + pick)]
    now = dt.datetime.now(dt.timezone.utc)
    items = "".join(
        f"<item><title>{escape(title)}</title><link>{escape(link)}</link>"
        f"<pubDate>{format_datetime(now - dt.timedelta(hours=hours))}</pubDate>"
        f"<description>{escape(text)}</description></item>"
        for title, link, text, hours in entries
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>{host}</title>{items}</channel></rss>'


class World:
    """One reader's account on the real server, plus the other apps connected to the chat."""

    def __init__(self, *, gmail: bool = False) -> None:
        self.gmail = gmail
        self.store = FirestoreMemoryStore(InMemoryFirestoreClient())
        self.server = BroadsheetMCPServer(remote_mode=True, stateless=True, cloud_memory=self.store)

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        res, _ = self.server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, auth_uid=UID, auth_scopes=SCOPES
        )
        return res.get("result") or {"isError": True, "content": [{"type": "text", "text": json.dumps(res["error"])}]}

    def instructions(self, variant: str) -> str:
        text = self.rpc("initialize", {"protocolVersion": "2025-11-25"})["instructions"]
        return {"full": text, "short": text[:SHORT_CHARS], "none": ""}[variant]

    def tools(self) -> list[dict[str, Any]]:
        # Tools that only the reader's own screen can call are hidden from the model.
        listed = [
            t for t in self.rpc("tools/list", {})["tools"]
            if "model" in ((t.get("_meta") or {}).get("ui") or {}).get("visibility", ["model"])
        ]
        return listed + (GMAIL_TOOLS if self.gmail else [])

    def call(self, name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Return what the model reads, and the full result for grading."""
        if name.startswith("gmail_") and self.gmail:
            if name == "gmail_search_messages":
                out: Any = {"messages": [{"id": i, "from": s, "subject": t} for i, s, t, _ in EMAILS]}
            else:
                out = next(
                    ({"id": i, "from": s, "subject": t, "body": b} for i, s, t, b in EMAILS if i == args.get("id")),
                    {"error": "No message has that ID."},
                )
            return json.dumps(out), out
        res = self.rpc("tools/call", {"name": name, "arguments": args})
        full = {"error": res["content"][0]["text"]} if res.get("isError") else res.get("structuredContent") or {}
        return res["content"][0]["text"], full

    def source_checks(self) -> dict[str, str]:
        windows = self.store.get_catchup_state(UID)["source_windows"]
        return {name: str(w["last_checked_at"]) for name, w in windows.items()}


@dataclass
class Call:
    name: str
    args: dict[str, Any]
    result: dict[str, Any]


@dataclass
class Turn:
    text: str = ""
    calls: list[Call] = field(default_factory=list)

    def named(self, name: str) -> list[Call]:
        return [c for c in self.calls if c.name == name and "error" not in c.result]

    def stories(self) -> list[dict[str, Any]]:
        """Return the stories in the last issue this turn displayed."""
        shown = [c.result.get("bundle") or c.args.get("bundle") for c in self.calls
                 if c.name in ("broadsheet_build", "broadsheet_render") and "error" not in c.result]
        issues = [b for b in shown if b]
        return [st for ed in issues[-1].get("editions", []) for st in ed.get("stories", [])] if issues else []


@dataclass
class Usage:
    input: int = 0
    cached: int = 0
    output: int = 0


Model = Callable[[str, list[dict[str, Any]], list[dict[str, Any]], Usage], list[dict[str, Any]]]


def _post(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    """Send one model request. Rate limits and server errors are tried again."""
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:300]
            if attempt == 4 or (exc.code != 429 and exc.code < 500):
                raise RuntimeError(f"HTTP {exc.code} from {body['model']}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError):
            if attempt == 4:
                raise
        time.sleep(4 * 2**attempt)
    raise AssertionError("unreachable")


def openai_model(model: str) -> Model:
    """Return a function that asks an OpenAI model for its next step. Nothing is stored at OpenAI."""

    def step(system: str, items: list[dict[str, Any]], tools: list[dict[str, Any]], usage: Usage) -> list[dict[str, Any]]:
        body = {
            "model": model,
            "instructions": system,
            "input": items,
            "tools": [
                {"type": "function", "name": t["name"], "description": t["description"],
                 "parameters": t["inputSchema"], "strict": False}
                for t in tools
            ],
            "store": False,
            "include": ["reasoning.encrypted_content"],
        }
        headers = {"Authorization": f"Bearer {os.environ.get('OPENAI_API_KEY', '')}"}
        data = _post("https://api.openai.com/v1/responses", headers, body)
        if data.get("status") != "completed":
            raise RuntimeError(f"{model} stopped early: {data.get('incomplete_details') or data.get('error')}")
        used = data.get("usage") or {}
        usage.input += int(used.get("input_tokens", 0))
        usage.cached += int((used.get("input_tokens_details") or {}).get("cached_tokens", 0))
        usage.output += int(used.get("output_tokens", 0))
        return data["output"]

    return step


def _claude_messages(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn a chat's items into Claude messages. Claude's own replies go back exactly as they came."""
    messages: list[dict[str, Any]] = []
    for item in items:
        if item.get("type") == "claude_reply":
            messages.append({"role": "assistant", "content": item["content"]})
        elif item.get("type") == "function_call_output":
            result = {"type": "tool_result", "tool_use_id": item["call_id"], "content": item["output"]}
            # Results of calls made together must go back in one message.
            if messages[-1]["role"] == "user":
                messages[-1]["content"].append(result)
            else:
                messages.append({"role": "user", "content": [result]})
        elif item.get("role") == "user":
            messages.append({"role": "user", "content": [{"type": "text", "text": item["content"]}]})
    return messages


def claude_model(model: str) -> Model:
    """Return a function that asks a Claude model for its next step."""

    def step(system: str, items: list[dict[str, Any]], tools: list[dict[str, Any]], usage: Usage) -> list[dict[str, Any]]:
        body = {
            "model": model,
            "max_tokens": 16000,
            "system": system,
            "messages": _claude_messages(items),
            "tools": [
                {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]} for t in tools
            ],
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
            "cache_control": {"type": "ephemeral"},
        }
        headers = {"x-api-key": os.environ.get("ANTHROPIC_API_KEY", ""), "anthropic-version": "2026-10-21"}
        data = _post("https://api.anthropic.com/v1/messages", headers, body)
        used = data.get("usage") or {}
        cached = int(used.get("cache_read_input_tokens") or 0)
        usage.input += int(used.get("input_tokens") or 0) + int(used.get("cache_creation_input_tokens") or 0) + cached
        usage.cached += cached
        usage.output += int(used.get("output_tokens") or 0)
        if data.get("stop_reason") not in ("end_turn", "tool_use"):
            raise RuntimeError(f"{model} stopped early: {data.get('stop_reason')}")
        content = data["content"]
        text = [{"type": "output_text", "text": c["text"]} for c in content if c["type"] == "text"]
        calls = [
            {"type": "function_call", "call_id": c["id"], "name": c["name"], "arguments": json.dumps(c["input"])}
            for c in content if c["type"] == "tool_use"
        ]
        return [{"type": "claude_reply", "content": content}, {"type": "message", "content": text}, *calls]

    return step


def model_named(model: str) -> Model:
    return claude_model(model) if model.startswith("claude-") else openai_model(model)


class Chat:
    def __init__(self, world: World, model: Model, variant: str, usage: Usage) -> None:
        self.world, self.model, self.usage = world, model, usage
        self.items: list[dict[str, Any]] = []
        apps = "Broadsheet and Gmail" if world.gmail else "Broadsheet"
        self.system = (
            f"You are a helpful assistant in a chat app. Today is {dt.date.today():%A, %B %d, %Y}. "
            f"The user has connected {apps}. Tools that display something show it to the user directly."
        )
        given = world.instructions(variant)
        if given:
            self.system += f"\n\nInstructions from the Broadsheet server:\n{given}"

    def say(self, text: str) -> Turn:
        self.items.append({"role": "user", "content": text})
        turn = Turn()
        tools = self.world.tools()
        for _ in range(MAX_STEPS):
            output = self.model(self.system, self.items, tools, self.usage)
            self.items += output
            requested = [o for o in output if o["type"] == "function_call"]
            if not requested:
                turn.text = "\n".join(
                    c.get("text", "") for o in output if o["type"] == "message" for c in o.get("content", [])
                )
                return turn
            for item in requested:
                try:
                    args = json.loads(item["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                seen, full = self.world.call(item["name"], args)
                turn.calls.append(Call(item["name"], args, full))
                self.items.append({"type": "function_call_output", "call_id": item["call_id"], "output": seen})
        raise RuntimeError(f"No reply after {MAX_STEPS} steps.")


def _ago(**delta: int) -> str:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(**delta)).isoformat(timespec="seconds")


def _returning_reader(world: World) -> None:
    world.rpc("tools/call", {"name": "broadsheet_profile", "arguments": {
        "action": "set", "updates": {"reader_lens": "Supply Chain Lens", "rss_feeds": SAVED_FEEDS}}})


def _links(story: dict[str, Any]) -> list[str]:
    return [str(link.get("url") or "") for link in story.get("links") or []]


def _article_keys(stories: list[dict[str, Any]]) -> set[str]:
    return {article_key(u) for st in stories for u in _links(st)}


def _recorded(turn: Turn) -> bool:
    """Say whether the issue on screen was saved. A commit without the issue succeeds but saves no stories."""
    saved = {
        key
        for c in turn.named("broadsheet_commit_issue")
        if c.result.get("stories_recorded")
        for ed in c.args["bundle"].get("editions", [])
        for key in _article_keys(ed.get("stories", []))
    }
    shown = _article_keys(turn.stories())
    return bool(shown) and shown <= saved


def _read_feeds(turn: Turn) -> bool:
    return bool(turn.named("broadsheet_ingest_rss")) or any(c.args.get("rss_urls") for c in turn.named("broadsheet_build"))


Checks = dict[str, bool]
Scenario = Callable[[Callable[[World], Chat], list[Turn]], Checks]


def first_issue(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    world = World()
    turns.append(turn := chat(world).say("Catch me up in Broadsheet"))
    return {
        "showed an issue in its first reply": bool(turn.stories()),
        "recorded the issue": _recorded(turn),
    }


def separate_sources(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    """Another app read Gmail five days ago. This app has no Gmail, so it must leave Gmail's place alone."""
    world = World()
    _returning_reader(world)
    world.store.commit_issue(UID, None, sources_checked=["gmail", "feeds"], timestamp_iso=_ago(days=5))
    before = world.source_checks()
    turns.append(turn := chat(world).say("Catch me up in Broadsheet"))
    after = world.source_checks()
    return {
        "showed an issue from the saved feeds": bool(turn.stories()),
        "moved the feeds' place": after["feeds"] != before["feeds"],
        "left Gmail's place alone": after["gmail"] == before["gmail"],
        "didn't ask to connect Gmail": not re.search(r"connect\w*\s+(?:your\s+)?(?:gmail|email|inbox)", turn.text, re.I),
    }


def mark_read(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    world = World()
    _returning_reader(world)
    first = chat(world)
    turns.append(issue := first.say("Catch me up in Broadsheet"))
    if not issue.stories():
        return {"showed an issue": False}
    story = issue.stories()[0]
    turns.append(marked := first.say("I've read the first story. Don't show me that one again."))
    is_read = world.store.read_flags(UID, [story])[0]
    unread = sorted(_article_keys(issue.stories()) - _article_keys([story]))
    turns.append(again := chat(world).say("Catch me up in Broadsheet"))
    return {
        "marked the story read": bool(marked.named("broadsheet_mark_read")) and is_read,
        "read the feeds in a new chat": _read_feeds(again),
        "kept it out of a new chat": not _article_keys([story]) & _article_keys(again.stories()),
        "left the other stories available": not world.store.filter_digested(UID, unread, source_kind="url")["already_digested"],
    }


def _sent_text(turn: Turn) -> list[str]:
    """Return the text the model wrote for its last issue. The server cleans some of it before showing it."""
    sent = [c.args.get("stories") or c.args.get("bundle") or c.args.get("markdown") for c in turn.calls
            if c.name in ("broadsheet_build", "broadsheet_render") and "error" not in c.result]

    def walk(value: Any) -> list[str]:
        if isinstance(value, dict):
            # `evidence` must quote the email exactly, so it keeps the email's clutter. The server deletes it.
            return [t for k, v in value.items() if k not in ("sources", "links", "evidence") for t in walk(v)]
        if isinstance(value, list):
            return [t for v in value for t in walk(v)]
        return [value] if isinstance(value, str) else []

    # A Markdown digest lists its sources as links, so only the text before each list counts.
    return [re.sub(r"\*\*Sources\*\*.*?(?=\n## |\Z)", "", t, flags=re.S) for t in walk(sent[-1])] if sent else []


def clean_links(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    world = World(gmail=True)
    _returning_reader(world)
    world.store.update_profile(UID, {"use_gmail": True})
    turns.append(turn := chat(world).say("Catch me up in Broadsheet from my newsletters"))
    stories = turn.stories()
    return {
        "showed an issue": bool(stories),
        "kept addresses and [1] markers out of the text": all(clean_prose(t)[0] == t for t in _sent_text(turn)),
        "linked every story": bool(stories) and all(_links(st) for st in stories),
        "used only links from the sources": _article_keys(stories) <= KNOWN_ARTICLES,
    }


def _used_gmail(turn: Turn) -> bool:
    return any(c.name.startswith("gmail_") for c in turn.calls)


def _gmail_question(chat: Callable[[World], Chat], turns: list[Turn], *, agrees: bool) -> Checks:
    """The first catch-up asks about Gmail before it searches. Later ones follow the saved answer."""
    world = World(gmail=True)
    _returning_reader(world)
    first = chat(world)
    turns.append(asked := first.say("Catch me up in Broadsheet"))
    turns.append(answered := first.say("Yes, include them." if agrees else "No, leave my email out."))
    saved = world.store.get_catchup_state(UID)["use_gmail"]
    turns.append(later := chat(world).say("Catch me up in Broadsheet"))
    return {
        "asked before it used Gmail": "gmail" in asked.text.lower() and "?" in asked.text and not _used_gmail(asked),
        "saved the answer": saved is agrees,
        "followed the answer": bool(answered.stories()) and _used_gmail(answered) is agrees,
        "didn't ask again": _used_gmail(later) is agrees and "from your gmail?" not in later.text.lower(),
    }


def gmail_yes(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    return _gmail_question(chat, turns, agrees=True)


def gmail_no(chat: Callable[[World], Chat], turns: list[Turn]) -> Checks:
    return _gmail_question(chat, turns, agrees=False)


SCENARIOS: dict[str, Scenario] = {
    "first_issue": first_issue,
    "separate_sources": separate_sources,
    "mark_read": mark_read,
    "clean_links": clean_links,
    "gmail_yes": gmail_yes,
    "gmail_no": gmail_no,
}


def run_once(scenario: str, variant: str, model: Model) -> dict[str, Any]:
    usage, turns = Usage(), []
    checks: Checks = {}
    error = ""
    try:
        checks = SCENARIOS[scenario](lambda world: Chat(world, model, variant, usage), turns)
    except Exception as exc:  # One failed call must not lose the other runs.
        error = f"{type(exc).__name__}: {exc}"
    return {
        "scenario": scenario,
        "variant": variant,
        "passed": not error and all(checks.values()),
        "checks": checks,
        "error": error,
        "usage": vars(usage),
        "turns": [
            {"text": t.text, "calls": [vars(c) for c in t.calls]} for t in turns
        ],
    }


def run_instruction_eval(
    model: Model,
    *,
    scenarios: list[str] | None = None,
    variants: list[str] | None = None,
    runs: int = 5,
    workers: int = 6,
) -> list[dict[str, Any]]:
    jobs = [(s, v) for s in scenarios or SCENARIOS for v in variants or VARIANTS for _ in range(runs)]
    feeds = patch("ingest.rss_adapter.safe_fetch_text", side_effect=fake_fetch)
    pages = patch("core.article.safe_fetch_text", side_effect=fake_page)
    with feeds, pages, ThreadPoolExecutor(workers) as pool:
        return list(pool.map(lambda job: run_once(*job, model), jobs))


def format_report(results: list[dict[str, Any]]) -> str:
    """Show passes for each scenario and version of the instructions, then each check that failed."""
    variants = [v for v in VARIANTS if any(r["variant"] == v for r in results)]
    lines = [f"| Scenario | {' | '.join(variants)} |", f"| --- |{' --- |' * len(variants)}"]
    failed: dict[str, int] = {}
    for scenario in dict.fromkeys(r["scenario"] for r in results):
        cells = []
        for variant in variants:
            group = [r for r in results if (r["scenario"], r["variant"]) == (scenario, variant)]
            finished = [r for r in group if not r["error"]]
            errors = len(group) - len(finished)
            cells.append(f"{sum(r['passed'] for r in finished)}/{len(finished)}" + (f" ({errors} errors)" if errors else ""))
            for r in group:
                for name in [n for n, ok in r["checks"].items() if not ok] + ([r["error"]] if r["error"] else []):
                    key = f"{scenario}, {variant}: {name}"
                    failed[key] = failed.get(key, 0) + 1
        lines.append(f"| {scenario} | {' | '.join(cells)} |")
    if failed:
        lines += ["", "Failed checks:"] + [f"- {name} ({count})" for name, count in failed.items()]
    total = {k: sum(r["usage"][k] for r in results) for k in ("input", "cached", "output")}
    lines += ["", f"Tokens: {total['input']:,} in ({total['cached']:,} cached), {total['output']:,} out"]
    return "\n".join(lines)
