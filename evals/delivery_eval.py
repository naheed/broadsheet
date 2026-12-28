"""Time how long a reader waits for the first story, the first 5, and the first 10.

A model reads made-up newsletters and calls the real server code. Its tool call is streamed, so each run
gives the moment when the reader page could show each story: when the next one starts, or when the call is
complete. A page that waits for the tool result shows them all at the end.

Run: OPENAI_API_KEY=... python3 evals/delivery_eval.py --stories 5 10 --runs 5
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import statistics
import sys
import time
import urllib.request
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "broadsheet" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from core.cloud_memory import FirestoreMemoryStore, InMemoryFirestoreClient  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402

UID = "reader_0001"
SCOPES = frozenset({"broadsheet:read", "broadsheet:write"})
MAX_STEPS = 12
MARKS = (1, 5, 10)

# (company, what happened, figure, detail)
EVENTS = [
    ("Tallis Energy", "approved a battery site near Dayton", "400 MWh", "Two utilities signed 12-year contracts for most of the output, and it opens in late 2028."),
    ("Orrin Robotics", "recalled warehouse arms over a brake fault", "3,100 arms", "The brake failed to hold at -20C. Repairs start in January and take two hours for each arm."),
    ("The Port of Calder", "began a winter test of electric yard trucks", "18 trucks", "Results are due in April, before the port decides whether to replace 140 diesel trucks."),
    ("Fennick Bank", "cut its forecast for freight volumes", "2.1%", "It blames slower restocking by retailers, and says parcel volumes are still growing."),
    ("Marlow Chips", "delayed its second factory", "9 months", "A supplier missed two deliveries of cooling equipment. The first factory runs at 88% of capacity."),
    ("Quill Systems", "opened its scheduling model to outside developers", "62% fewer idle hours", "The figure comes from its own test at four depots. An outside review is planned for March."),
    ("The Regional Grid Office", "shortened its connection queue", "26 months", "It was 41 months before the office began studying projects in groups. Small developers object to the deposit."),
    ("Hadley Foods", "moved its cold storage to night power", "$3.4 million a year", "The saving depends on a tariff that ends in 2028, and two sites could not switch."),
    ("Pell Shipping", "ordered ships that run on methanol", "6 ships", "Only three ports on its main route sell the fuel today, so the ships can also burn diesel."),
    ("Corvane", "settled a patent case over warehouse sensors", "$47 million", "It keeps selling the sensors, and pays a fee on each one until 2031."),
    ("The Lindqvist Institute", "published a study of driver fatigue", "1,900 drivers", "Shorter shifts cut near misses by a quarter, but only on routes with fixed start times."),
    ("Stanmore Rail", "reopened a freight line after flood repairs", "210 km", "Trains run at half speed until June while engineers check nine bridges."),
]
EMAILS = {
    f"m-{i + 100}": {
        "from": f"Desk Notes {i + 1} <notes{i + 1}@example.com>",
        "subject": f"{who} {did}",
        "body": (
            f"{who} {did} this week. The figure to know is {figure}. {detail} We spoke to two people in the "
            f"industry who expect others to follow within a year, and one who doubts it.\n\n"
            f"Full story: https://desk{i + 1}.example/p/story-{i + 1}"
        ),
    }
    for i, (who, did, figure, detail) in enumerate(EVENTS)
}
MAIL_TOOLS = [
    {"name": "gmail_search_messages", "description": "Search the user's Gmail. Returns message IDs, senders, and subjects.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "gmail_get_messages", "description": "Read Gmail messages by ID.",
     "inputSchema": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"}}}, "required": ["ids"]}},
]


def stories_shown(partial: str) -> int:
    """Count the stories the reader page shows from the first part of a build call's JSON arguments.

    The page leaves out the last story it has, which may be cut off, until the next one starts.
    """
    depth, started, in_string, escaped = 0, 0, False, False
    key, last_string, start, in_stories = "", "", 0, False
    for i, ch in enumerate(partial):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
                last_string = partial[start:i]
            continue
        if ch == '"':
            in_string, start = True, i + 1
        elif ch == ":" and depth == 1:
            key = last_string
        elif ch in "{[":
            depth += 1
            if ch == "[" and depth == 2 and key == "stories":
                in_stories = True
            elif in_stories and ch == "{" and depth == 3:
                started += 1
        elif ch in "}]":
            depth -= 1
            if in_stories and depth == 1:
                in_stories = False
    return max(0, started - 1)


def stream(model: str, system: str, items: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    body = {
        "model": model, "instructions": system, "input": items, "store": False, "stream": True,
        "include": ["reasoning.encrypted_content"],
        "tools": [{"type": "function", "name": t["name"], "description": t["description"],
                   "parameters": t["inputSchema"], "strict": False} for t in tools],
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/responses", data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {os.environ.get('OPENAI_API_KEY', '')}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        for line in resp:
            if line.startswith(b"data: {"):
                yield json.loads(line[6:])


def run_once(model: str, wanted: int) -> dict[str, Any]:
    """Return seconds from the reader's message to each point in the first issue."""
    server = BroadsheetMCPServer(
        remote_mode=True, stateless=True, cloud_memory=FirestoreMemoryStore(InMemoryFirestoreClient()),
        editor_mode="off", read_articles=False,
    )

    def rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
        res, _ = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                       auth_uid=UID, auth_scopes=SCOPES)
        return res.get("result") or {"isError": True, "content": [{"text": json.dumps(res["error"])}]}

    system = (
        f"You are a helpful assistant in a chat app. Today is {dt.date.today():%A, %B %d, %Y}. The user has connected "
        "Broadsheet and Gmail. Tools that display something show it to the user directly.\n\n"
        f"Instructions from the Broadsheet server:\n{rpc('initialize', {'protocolVersion': '2025-11-25'})['instructions']}"
    )
    tools = rpc("tools/list", {})["tools"] + MAIL_TOOLS
    if wanted > 6:  # Issues stop at 6 stories. Lift that here, to see what a longer one costs.
        system = system.replace("up to 6", f"up to {wanted}")
        tools = json.loads(json.dumps(tools).replace("up to 6", f"up to {wanted}"))
    items: list[dict[str, Any]] = [
        {"role": "user", "content": f"Catch me up in Broadsheet from my newsletters. I want {wanted} stories today."}
    ]
    began = time.monotonic()
    out: dict[str, Any] = {"model": model, "wanted": wanted, "output_tokens": 0, "input_tokens": 0}
    for _ in range(MAX_STEPS):
        names: dict[str, str] = {}
        partial: dict[str, str] = {}
        started: dict[str, float] = {}
        story_at: dict[str, list[float]] = {}
        output: list[dict[str, Any]] = []
        for event in stream(model, system, items, tools):
            now = time.monotonic() - began
            kind = event["type"]
            if kind == "response.output_item.added" and event["item"]["type"] == "function_call":
                names[event["item"]["id"]] = event["item"]["name"]
                started[event["item"]["id"]] = now
            elif kind == "response.function_call_arguments.delta" and names.get(event["item_id"]) == "broadsheet_build":
                call = event["item_id"]
                partial[call] = partial.get(call, "") + event["delta"]
                if "{" in event["delta"]:
                    times = story_at.setdefault(call, [])
                    times += [now] * (stories_shown(partial[call]) - len(times))
            elif kind == "response.function_call_arguments.done" and names.get(event["item_id"]) == "broadsheet_build":
                times = story_at.setdefault(event["item_id"], [])
                stories = json.loads(event["arguments"]).get("stories") or []
                times += [now] * (len(stories) - len(times))
            elif kind == "response.completed":
                output = event["response"]["output"]
                out["output_tokens"] += event["response"]["usage"]["output_tokens"]
                out["input_tokens"] += event["response"]["usage"]["input_tokens"]
            elif kind in ("response.failed", "response.incomplete", "error"):
                raise RuntimeError(json.dumps(event)[:300])
        written = time.monotonic() - began
        items += output
        calls = [o for o in output if o["type"] == "function_call"]
        if not calls:
            raise RuntimeError("The model replied without building an issue.")
        for call in calls:
            args = json.loads(call["arguments"] or "{}")
            if call["name"] == "gmail_search_messages":
                text = json.dumps([{"id": k, "from": m["from"], "subject": m["subject"]} for k, m in EMAILS.items()])
            elif call["name"] == "gmail_get_messages":
                text = json.dumps({i: EMAILS.get(i, "No message has that ID.") for i in args.get("ids", [])})
            else:
                res = rpc("tools/call", {"name": call["name"], "arguments": args})
                text = res["content"][0]["text"]
                if call["name"] == "broadsheet_build" and not res.get("isError"):
                    return {**out, "writing_began": started[call["id"]], "stories": story_at.get(call["id"], []),
                            "all_written": written}
            items.append({"type": "function_call_output", "call_id": call["call_id"], "output": text})
    raise RuntimeError(f"No issue after {MAX_STEPS} steps.")


def format_report(results: list[dict[str, Any]], server_seconds: float) -> str:
    """Show median seconds from the reader's message, for a page that waits and one that shows stories as written."""
    lines = ["| Stories asked for | Runs with that many | Page | First story | First 5 | First 10 | Checked issue |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for wanted in sorted({r["wanted"] for r in results}):
        asked = [r for r in results if r["wanted"] == wanted]
        group = [r for r in asked if len(r["stories"]) >= wanted]  # A shorter issue would look faster than it is.
        runs = f"{len(group)} of {len(asked)}"
        if not group:
            lines.append(f"| {wanted} | {runs} | No run wrote enough stories | | | | |")
            continue
        done = statistics.median(r["all_written"] for r in group) + server_seconds

        def cell(mark: int) -> str:
            return f"{statistics.median(r['stories'][mark - 1] for r in group):.0f} s" if mark <= wanted else "n/a"

        waits = " | ".join(f"{done:.0f} s" if mark <= wanted else "n/a" for mark in MARKS)
        lines.append(f"| {wanted} | {runs} | Waits for the result | {waits} | {done:.0f} s |")
        lines.append(f"| {wanted} | {runs} | Shows stories as written | {' | '.join(cell(m) for m in MARKS)} | {done:.0f} s |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="gpt-6.2-sol")
    parser.add_argument("--stories", type=int, nargs="+", default=[5, 10])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--server-seconds", type=float, default=16.0,
                        help="Time the live server takes to read articles and edit. Measured once with 6 stories: 16 seconds.")
    parser.add_argument("--json", type=Path, help="Also save every run here.")
    args = parser.parse_args()

    def job(wanted: int) -> dict[str, Any]:
        try:
            return run_once(args.model, wanted)
        except Exception as exc:  # One failed call must not lose the other runs.
            return {"wanted": wanted, "error": f"{type(exc).__name__}: {exc}"}

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(job, [w for w in args.stories for _ in range(args.runs)]))
    if args.json:
        args.json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    good = [r for r in results if "error" not in r]
    print(format_report(good, args.server_seconds))
    for r in results:
        if "error" in r:
            print(f"Failed ({r['wanted']} stories): {r['error']}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
