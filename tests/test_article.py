"""Tests for reading public articles on the server, and for using them in an issue."""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "skills" / "broadsheet" / "scripts"))

from core import article, editor, net  # noqa: E402
from core.editor import ingest_stories, maybe_edit_bundle, source_warnings  # noqa: E402
from mcp_server import BroadsheetMCPServer  # noqa: E402

URL = "https://news.example.com/2026/grid-batteries"
BODY = (
    "Grid batteries supplied 38 percent of evening demand in the test region, up from 12 percent a year earlier. "
    "The operator credits 4,200 megawatts of new storage. Critics say that the count leaves out imports. "
) * 4
PAGE = (
    "<html><head><title>Grid batteries grow</title><meta name='description' content='A short public summary.'>"
    "<body><nav><p>Subscribe to our many newsletters today, please.</p></nav>"
    f"<article><h1>Grid batteries grow</h1><p>{BODY}</p>"
    "<script>var hidden = 'never show this script text to anyone';</script></article>"
    "<footer><p>All rights reserved by the example company.</p></footer></body></html>"
)
PAID = PAGE.replace(
    "</title>", '</title><script type="application/ld+json">{"@type":"NewsArticle","isAccessibleForFree":"False"}</script>'
)


def _site(pages: dict[str, object]):
    """Return a stand-in for the network. A missing robots.txt is a 404."""
    opened: list[str] = []

    def fetch(url: str, **kwargs):
        opened.append(url)
        page = pages.get(url)
        if page is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        if isinstance(page, Exception):
            raise page
        return page

    return opened, mock.patch.object(article, "safe_fetch_text", side_effect=fetch)


def _bundle(tldr: str = "Grid batteries met more evening demand.", url: str = URL):
    return ingest_stories(
        [{"headline": "Batteries meet more demand", "tldr": tldr, "sources": [{"label": "News", "url": url}]}],
        timestamp_iso="2026-12-26",
    )


class RobotsTests(unittest.TestCase):
    def allows(self, robots: str, path: str) -> bool:
        return article.robots_allows(robots, f"https://example.com{path}")

    def test_longest_rule_wins_and_allow_wins_a_tie(self) -> None:
        robots = "User-agent: *\nDisallow: /news\nAllow: /news/free\nDisallow: /same\nAllow: /same"
        self.assertFalse(self.allows(robots, "/news/today"))
        self.assertTrue(self.allows(robots, "/news/free/one"))
        self.assertTrue(self.allows(robots, "/same"))
        self.assertTrue(self.allows(robots, "/other"))

    def test_wildcards_and_end_of_path(self) -> None:
        robots = "User-agent: *\nDisallow: /*/private\nDisallow: /*.pdf$\nDisallow: /*?print="
        self.assertFalse(self.allows(robots, "/a/private/x"))
        self.assertFalse(self.allows(robots, "/a/report.pdf"))
        self.assertTrue(self.allows(robots, "/a/report.pdf.html"))
        self.assertFalse(self.allows(robots, "/story?print=1"))

    def test_rules_for_broadsheet_replace_the_general_ones(self) -> None:
        robots = "User-agent: *\nDisallow: /\n\nUser-agent: OtherBot\nUser-agent: Broadsheet/2.1\nAllow: /\nDisallow: /tags/"
        self.assertTrue(self.allows(robots, "/story"))
        self.assertFalse(self.allows(robots, "/tags/x"))
        self.assertFalse(self.allows("User-agent: broadsheet\nDisallow: /", "/story"))
        self.assertTrue(self.allows("User-agent: OtherBot\nDisallow: /", "/story"))

    def test_hostile_pattern_is_fast(self) -> None:
        started = time.monotonic()
        self.assertTrue(self.allows("User-agent: *\nDisallow: /" + "*a" * 5000 + "b$", "/" + "a" * 5000))
        self.assertLess(time.monotonic() - started, 1.0)


class ReadArticleTests(unittest.TestCase):
    def setUp(self) -> None:
        article.clear_cache()

    def read(self, pages: dict[str, object], url: str = URL):
        opened, patch = _site(pages)
        with patch:
            return article.read_article(url), opened

    def test_reads_the_article_without_menus_scripts_or_footers(self) -> None:
        got, _ = self.read({URL: PAGE})
        self.assertEqual((got["status"], got["title"]), ("read", "Grid batteries grow"))
        self.assertIn("4,200 megawatts", got["text"])
        for noise in ("Subscribe", "hidden", "rights reserved"):
            self.assertNotIn(noise, got["text"])

    def test_page_without_a_head_end_tag_or_article_tag(self) -> None:
        got, _ = self.read({URL: f"<head><title>T</title><form id=page><div>{BODY}</div></form>"})
        self.assertEqual(got["status"], "read")

    def test_related_story_cards_do_not_replace_the_article(self) -> None:
        cards = "<article><a href='/x'>Another story that is only a link to elsewhere</a></article>" * 5
        got, _ = self.read({URL: f"<body><div><p>{BODY}</p></div>{cards}</body>"})
        self.assertIn("4,200 megawatts", got["text"])
        self.assertNotIn("Another story", got["text"])

    def test_paid_post_gives_only_its_public_description(self) -> None:
        got, _ = self.read({URL: PAID})
        self.assertEqual((got["status"], got["text"]), ("paid", "A short public summary."))

    def test_robots_txt_stops_the_read(self) -> None:
        got, opened = self.read({"https://news.example.com/robots.txt": "User-agent: *\nDisallow: /2026", URL: PAGE})
        self.assertEqual((got["status"], got["text"]), ("disallowed", ""))
        self.assertNotIn(URL, opened)

    def test_robots_txt_server_error_stops_the_read(self) -> None:
        error = urllib.error.HTTPError(URL, 503, "Unavailable", None, None)
        got, opened = self.read({"https://news.example.com/robots.txt": error, URL: PAGE})
        self.assertEqual(got["status"], "failed")  # Not "disallowed", which would hide a saved copy
        self.assertNotIn(URL, opened)

    def test_a_redirect_is_checked_against_the_new_sites_robots_txt(self) -> None:
        moved = "https://closed.example.org/story"

        def fetch(url: str, **kwargs):
            if url == URL:
                kwargs["on_redirect"](moved)
                return PAGE
            if url == "https://closed.example.org/robots.txt":
                return "User-agent: *\nDisallow: /"
            return ""

        with mock.patch.object(article, "safe_fetch_text", side_effect=fetch):
            self.assertEqual(article.read_article(URL)["status"], "disallowed")

    def test_a_redirect_to_an_account_or_email_link_is_not_followed(self) -> None:
        for target in ("https://news.example.com/unsubscribe?id=1", "https://mail.google.com/mail/u/0/#inbox"):
            article.clear_cache()
            followed: list[str] = []

            def fetch(url: str, **kwargs):
                if url == URL:
                    kwargs["on_redirect"](target)
                    followed.append(target)
                    return PAGE
                return ""

            with mock.patch.object(article, "safe_fetch_text", side_effect=fetch):
                self.assertEqual(article.read_article(URL)["status"], "failed")
            self.assertEqual(followed, [])

    def test_a_huge_page_is_cut_and_the_cache_stays_small(self) -> None:
        page = PAGE.replace(BODY, "Useful sentence here. " * 60_000)
        self.assertEqual(len(self.read({URL: page})[0]["text"]), article.MAX_ARTICLE_CHARS)
        article.clear_cache()
        with mock.patch.object(article, "_MAX_CACHED_CHARS", 250):
            for key in "abc":
                article._remember(article._articles, key, {"text": "x" * 100}, 60)
            self.assertEqual(sorted(article._articles), ["b", "c"])

    def test_text_is_deleted_on_time_without_another_read(self) -> None:
        if article._cleanup is not None:
            article._cleanup.cancel()
            article._cleanup = None
        with mock.patch.object(article, "_ARTICLE_TTL_SECONDS", 0.1):
            self.read({URL: PAGE})
            self.assertEqual(len(article._articles), 1)
            deadline = time.monotonic() + 2
            while article._articles and time.monotonic() < deadline:
                time.sleep(0.02)
        self.assertEqual(article._articles, {})

    def test_email_search_home_and_account_links_are_never_opened(self) -> None:
        for url in (
            "https://mail.google.com/mail/u/0/#search/news",
            "https://news.example.com/",
            "https://news.example.com/unsubscribe?id=1",
            "https://news.example.com/account/login",
            "file:///etc/passwd",
        ):
            got, opened = self.read({}, url)
            self.assertEqual((got["status"], opened), ("skipped", []), url)

    def test_private_addresses_are_refused(self) -> None:
        for url in ("http://127.0.0.1/admin", "http://169.254.169.254/latest/meta", "http://10.0.0.8/x"):
            self.assertEqual(article.read_article(url)["status"], "failed", url)

    def test_same_article_is_opened_once(self) -> None:
        opened, patch = _site({URL: PAGE})
        with patch:
            article.read_article(URL)
            article.read_article(URL + "/?utm_source=x")
        self.assertEqual(opened.count(URL), 1)

    def test_slow_site_does_not_hold_up_the_others(self) -> None:
        def fetch(url: str, **kwargs):
            if "slow" in url:
                time.sleep(1.5)
            return "" if url.endswith("robots.txt") else PAGE

        started = time.monotonic()
        with mock.patch.object(article, "safe_fetch_text", side_effect=fetch):
            got = article.read_articles([URL, "https://slow.example.com/story"], total_seconds=0.4)
        self.assertLess(time.monotonic() - started, 1.2)
        self.assertEqual(sorted(a["status"] for a in got.values()), ["failed", "read"])

    def test_deeply_nested_page_is_refused_quickly(self) -> None:
        started = time.monotonic()
        got, _ = self.read({URL: "<div>" * 200_000 + "</p>" * 200_000})
        self.assertEqual(got["status"], "failed")
        self.assertLess(time.monotonic() - started, 2.0)

    def test_download_stops_at_its_deadline(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers = {}
        response.read1.return_value = b"x"
        with (
            mock.patch.object(net, "resolve_and_validate_public_url", return_value=(URL, "news.example.com", "1.1.1.1")),
            mock.patch.object(net.urllib.request.OpenerDirector, "open", return_value=response),
            self.assertRaises(TimeoutError),
        ):
            net.safe_fetch_bytes(URL, deadline=time.monotonic() + 0.1)


class IssueTests(unittest.TestCase):
    def setUp(self) -> None:
        article.clear_cache()
        opened, patch = _site({URL: PAGE})
        with patch:
            self.articles = article.read_articles([URL])

    def edit(self, change: dict[str, str], articles=None, intro: str = ""):
        sent: list[dict] = []

        def transport(payload, *, api_key, timeout_s):
            sent.append({**payload, "timeout": timeout_s})
            stories = [{**st, **change} for st in json.loads(payload["input"])["draft_stories"]]
            text = json.dumps({"stories": stories, "intro": intro})
            return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}

        _, report = maybe_edit_bundle(
            _bundle(), mode="on", timeout_s=8, transport_fn=transport, articles=self.articles if articles is None else articles
        )
        return report["status"], sent[0]

    def test_editor_gets_the_article_and_can_use_its_figures(self) -> None:
        status, sent = self.edit({"more_details": "**New storage.** The operator added 4,200 megawatts."})
        self.assertEqual(status, "applied")
        self.assertIn("megawatts of new storage", sent["input"])
        self.assertIn("ARTICLES", sent["system_instruction"])
        self.assertEqual(sent["timeout"], 24)

    def test_many_long_articles_share_the_editors_word_limit(self) -> None:
        bundle = _bundle()
        read = {
            article.article_key(url): {"url": url, "status": "read", "title": "", "text": "word " * 5000, "words": 5000}
            for url in [URL, *(f"https://news.example.com/{n}" for n in range(29))]
        }
        payload = editor._bundle_to_editor_payload(bundle, reader_lens="", hot_roster=None, articles=read)
        (sent,) = payload["draft_stories"][0]["articles"]
        self.assertEqual(len(sent["text"].split()), editor.MAX_EDITOR_TOTAL_WORDS // 30)
        self.assertEqual((sent["paid"], sent["cut"]), (False, True))

    def test_editor_cannot_use_the_article_when_it_was_not_read(self) -> None:
        status, sent = self.edit({"more_details": "The operator added 4,200 megawatts."}, articles={})
        self.assertEqual(status, "fallback_guardrail")
        self.assertNotIn("ARTICLES", sent["system_instruction"])
        self.assertEqual(sent["timeout"], 8)

    def test_editor_cannot_invent_a_figure_or_copy_a_passage(self) -> None:
        self.assertEqual(self.edit({"more_details": "It added 9,900 megawatts."})[0], "fallback_guardrail")
        self.assertEqual(self.edit({"more_details": BODY[:260]})[0], "fallback_guardrail")
        self.assertEqual(self.edit({}, intro=BODY[:260])[0], "applied_partly")  # The story passes, the intro doesn't
        self.assertEqual(self.edit({}, intro="Batteries met 38 percent of demand.")[0], "applied")

    def test_warns_about_a_figure_the_article_does_not_have(self) -> None:
        self.assertEqual(source_warnings(_bundle("Batteries met 38% of demand."), self.articles), [])
        warnings = source_warnings(_bundle("Batteries met 61% of demand."), self.articles)
        self.assertEqual(len(warnings), 1)
        self.assertIn("61", warnings[0])

    def test_does_not_warn_when_a_link_was_not_read_in_full(self) -> None:
        bundle = _bundle("Batteries met 61% of demand.")
        bundle["editions"][0]["stories"][0]["links"].append({"url": "https://mail.google.com/mail/u/0/#search/x"})
        self.assertEqual(source_warnings(bundle, self.articles), [])

    def test_build_reads_links_on_the_hosted_server_only(self) -> None:
        args = {
            "stories": [
                {"headline": "Batteries", "tldr": "Batteries met 61% of demand.", "sources": [{"label": "N", "url": URL}]}
            ]
        }
        for remote in (True, False):
            article.clear_cache()
            opened, patch = _site({URL: PAGE})
            with patch, mock.patch.dict(os.environ):
                os.environ.pop("BROADSHEET_READ_ARTICLES", None)
                res = BroadsheetMCPServer(remote_mode=remote).call_tool("broadsheet_build", args)["structuredContent"]
            self.assertEqual(bool(opened), remote)
            self.assertEqual("articles_read" in res, remote)
            self.assertNotIn("megawatts of new storage", json.dumps(res))
            if remote:
                self.assertEqual(res["articles_read"][0]["status"], "read")
                self.assertTrue(any("61" in w for w in res["editorial_quality"]["warnings"]))


if __name__ == "__main__":
    unittest.main()
