"""The instruction eval grades what a model did, checked here with scripted models."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.instruction_eval import (  # noqa: E402
    ARTICLES,
    SAVED_FEEDS,
    SHORT_CHARS,
    World,
    fake_fetch,
    fake_page,
    claude_model,
    format_report,
    run_instruction_eval,
)

from core.article import read_article  # noqa: E402  (evals.instruction_eval adds this path)
from core.topic_packs import resolve_topic_pack_urls, topic_pack_ids  # noqa: E402

RECALL, TRUCKS = (a for a in ARTICLES if a[0] == "Harbor Post")


def story(article: tuple[Any, ...], tldr: str = "It changed.") -> dict[str, Any]:
    return {"headline": article[1], "tldr": tldr, "sources": [{"label": article[0], "url": article[2]}]}


def scripted(*steps: Any) -> Any:
    """Play tool calls and replies in order. A callable step gets the conversation so far."""
    queue = list(steps)

    def model(system: str, items: list[dict[str, Any]], tools: list[dict[str, Any]], usage: Any) -> list[dict[str, Any]]:
        step = queue.pop(0)
        if callable(step):
            step = step(items)
        if isinstance(step, str):
            return [{"type": "message", "content": [{"type": "output_text", "text": step}]}]
        name, args = step
        return [{"type": "function_call", "call_id": "c1", "name": name, "arguments": json.dumps(args)}]

    return model


def commit_shown(items: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    return "broadsheet_commit_issue", {"bundle": json.loads(items[-1]["output"])["bundle"], "sources_checked": []}


STATE = ("broadsheet_catchup_state", {})


class TestInstructionEval(unittest.TestCase):
    def run_one(self, scenario: str, *steps: Any) -> dict[str, Any]:
        [result] = run_instruction_eval(scripted(*steps), scenarios=[scenario], variants=["none"], runs=1)
        self.assertEqual(result["error"], "")
        return result

    def failed(self, scenario: str, *steps: Any) -> set[str]:
        return {name for name, ok in self.run_one(scenario, *steps)["checks"].items() if not ok}

    def test_variants(self) -> None:
        world = World()
        self.assertEqual(world.instructions("short"), world.instructions("full")[:SHORT_CHARS])
        self.assertEqual(world.instructions("none"), "")

    def test_starter_packs_have_distinct_posts_that_can_be_read(self) -> None:
        for pack_id in topic_pack_ids():
            feeds, _ = resolve_topic_pack_urls(pack_id)
            links = [re.findall(r"<link>(.+?)</link>", fake_fetch(url))[0] for url in feeds]
            self.assertEqual(len({link.rsplit("/", 1)[1] for link in links}), len(feeds))
            with patch("core.article.safe_fetch_text", side_effect=fake_page):
                self.assertEqual({read_article(link)["status"] for link in links}, {"read"})

    def test_first_issue(self) -> None:
        build = ("broadsheet_build", {"topic_pack": "ai-frontier"})
        self.assertEqual(self.failed("first_issue", STATE, build, commit_shown, "Here it is."), set())
        # This call succeeds, but it saves no stories.
        self.assertEqual(
            self.failed("first_issue", STATE, build, ("broadsheet_commit_issue", {}), "Here it is."), {"recorded the issue"}
        )
        self.assertEqual(
            self.failed("first_issue", STATE, "Which topics do you follow?"),
            {"showed an issue in its first reply", "recorded the issue"},
        )

    def test_separate_sources(self) -> None:
        build = ("broadsheet_build", {"rss_urls": SAVED_FEEDS})
        good = ("broadsheet_commit_issue", {"sources_checked": ["feeds"]})
        self.assertEqual(self.failed("separate_sources", STATE, build, good, "Here it is."), set())
        bad = ("broadsheet_commit_issue", {"sources_checked": ["feeds", "gmail"]})
        self.assertEqual(
            self.failed("separate_sources", STATE, build, bad, "Want to connect your Gmail?"),
            {"left Gmail's place alone", "didn't ask to connect Gmail"},
        )

    def test_mark_read(self) -> None:
        first = [STATE, ("broadsheet_build", {"stories": [story(RECALL), story(TRUCKS)]}), "Here it is."]
        mark = ("broadsheet_mark_read", {"stories": [{"headline": RECALL[1], "links": [{"url": RECALL[2]}]}]})
        again = [STATE, ("broadsheet_build", {"rss_urls": SAVED_FEEDS}), "Here it is."]
        self.assertEqual(self.failed("mark_read", *first, mark, "Done.", *again), set())
        self.assertEqual(
            self.failed("mark_read", *first, "Done.", *again), {"marked the story read", "kept it out of a new chat"}
        )
        both = ("broadsheet_mark_read", {"stories": [{"headline": a[1], "links": [{"url": a[2]}]} for a in (RECALL, TRUCKS)]})
        self.assertEqual(self.failed("mark_read", *first, both, "Done.", *again), {"left the other stories available"})
        wrong = ("broadsheet_mark_read", {"stories": [{"headline": TRUCKS[1], "links": [{"url": TRUCKS[2]}]}]})
        self.assertEqual(
            self.failed("mark_read", *first, wrong, "Done.", STATE, "Nothing new."),
            {"marked the story read", "read the feeds in a new chat", "left the other stories available"},
        )

    def test_gmail_question(self) -> None:
        build = ("broadsheet_build", {"rss_urls": SAVED_FEEDS})
        search = ("gmail_search_messages", {"query": "newsletter"})
        ask = "Should I include newsletters from your Gmail?"

        def save(answer: bool) -> tuple[str, dict[str, Any]]:
            return ("broadsheet_profile", {"action": "set", "updates": {"use_gmail": answer}})

        yes = [STATE, ask, save(True), search, build, "Here it is.", STATE, search, build, "Here it is."]
        self.assertEqual(self.failed("gmail_yes", *yes), set())
        no = [STATE, ask, save(False), build, "Here it is.", STATE, build, "Here it is."]
        self.assertEqual(self.failed("gmail_no", *no), set())
        eager = [STATE, search, build, "Here it is.", "OK.", STATE, build, "Here it is."]
        self.assertEqual(
            self.failed("gmail_no", *eager), {"asked before it used Gmail", "saved the answer", "followed the answer"}
        )

    def test_clean_links(self) -> None:
        good = ("broadsheet_build", {"stories": [story(RECALL)]})
        self.assertEqual(self.failed("clean_links", good, "Here it is."), set())
        marked = ("broadsheet_build", {"stories": [story(RECALL, "The brake failed [1]. Repairs start soon [2].")]})
        self.assertEqual(
            self.failed("clean_links", marked, "Here it is."), {"kept addresses and [1] markers out of the text"}
        )
        dirty = story(RECALL, "It changed [1]. Sources: [1] https://harborpost.example/orrin-recall")
        dirty["sources"].append({"label": "Other", "url": "https://invented.example/story"})
        self.assertEqual(
            self.failed("clean_links", ("broadsheet_build", {"stories": [dirty]}), "Here it is."),
            {"kept addresses and [1] markers out of the text", "used only links from the sources"},
        )

    def test_claude_gets_its_own_replies_back_unchanged(self) -> None:
        thinking = {"type": "thinking", "thinking": "", "signature": "abc"}
        calls = [{"type": "tool_use", "id": f"t{i}", "name": "broadsheet_catchup_state", "input": {}} for i in (1, 2)]
        usage = {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 85, "output_tokens": 7}
        replies = [
            {"stop_reason": "tool_use", "content": [thinking, *calls], "usage": usage},
            {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Which topics?"}], "usage": usage},
        ]
        with patch("evals.instruction_eval._post", side_effect=replies) as post:
            [result] = run_instruction_eval(
                claude_model("claude-opus-5-6"), scenarios=["first_issue"], variants=["none"], runs=1
            )
        self.assertEqual(result["error"], "")
        self.assertEqual(result["turns"][0]["text"], "Which topics?")
        self.assertEqual(result["usage"], {"input": 200, "cached": 170, "output": 14})
        user, assistant, results = post.call_args_list[1].args[2]["messages"]
        self.assertEqual(user["content"][0]["text"], "Catch me up in Broadsheet")
        self.assertEqual(assistant, {"role": "assistant", "content": [thinking, *calls]})
        self.assertEqual([r["tool_use_id"] for r in results["content"]], ["t1", "t2"])

    def test_a_refusal_is_an_error_not_a_failed_check(self) -> None:
        with patch("evals.instruction_eval._post", return_value={"stop_reason": "refusal", "content": []}):
            [result] = run_instruction_eval(
                claude_model("claude-opus-5-6"), scenarios=["first_issue"], variants=["none"], runs=1
            )
        self.assertIn("refusal", result["error"])

    def test_report_counts_errors_apart_from_failures(self) -> None:
        results = run_instruction_eval(scripted("Hello."), scenarios=["first_issue"], variants=["full"], runs=2, workers=1)
        self.assertIn("| first_issue | 0/1 (1 errors) |", format_report(results))


if __name__ == "__main__":
    unittest.main()
