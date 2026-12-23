"""Optional headless Chromium (Playwright) UX verification for rendered Broadsheet issues.

Reuses the Chromium discovery pattern from `tests/test_widget.py` and checks:
- 3 responsive viewports: desktop (1440x900), split-pane (520x900), mobile (390x844)
- Zero console errors and zero uncaught page errors
- Zero external network requests in `--offline` mode
- Zero horizontal overflow
- Visible headlines, safe link schemes, and clickable reader toggles
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
BROADSHEET_SCRIPTS = REPO_ROOT / "skills" / "broadsheet" / "scripts"
if str(BROADSHEET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BROADSHEET_SCRIPTS))

from ingest.markdown_adapter import ingest_markdown  # noqa: E402
from render.engine import render_bundle  # noqa: E402

VIEWPORTS = (
    ("desktop", 1440, 900),
    ("split_pane", 520, 900),
    ("mobile", 390, 844),
)


def _find_chromium_executable() -> str | None:
    for candidate in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def verify_html_ux(
    digest_text: str,
    *,
    depth: str = "editorial",
    target: str = "browser",
    offline: bool = True,
) -> dict[str, Any]:
    """Render Markdown digest and verify live DOM, responsiveness, and offline isolation."""
    if not playwright_available():
        return {"passed": True, "skipped": True, "reason": "playwright not installed"}

    from playwright.sync_api import sync_playwright

    bundle = ingest_markdown(digest_text, issue_number=1, timestamp_iso="2026-12-23")
    theme_name = depth if depth in ("brief", "editorial", "in-depth") else "editorial"
    html_text = render_bundle(bundle, theme_name=theme_name, target=target, offline=offline)
    expected_headlines = [st["headline"] for st in (bundle["editions"][0].get("stories") or []) if st.get("headline")]

    console_errors: list[str] = []
    page_errors: list[str] = []
    external_requests: list[str] = []
    unsafe_hrefs: list[str] = []
    viewport_results: list[dict[str, Any]] = []
    interactions_tested: list[str] = []

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(html_text)
        tmp_path = Path(tmp.name)

    try:
        exe = _find_chromium_executable()
        with sync_playwright() as p:
            launch_kwargs: dict[str, Any] = {"headless": True}
            if exe:
                launch_kwargs["executable_path"] = exe
            browser = p.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900})

                def _route_handler(route: Any) -> None:
                    req_url = route.request.url
                    if req_url.startswith(("http://", "https://")):
                        external_requests.append(req_url)
                        route.abort()
                        return
                    route.continue_()

                if offline:
                    context.route("**/*", _route_handler)

                page = context.new_page()
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.goto(tmp_path.as_uri(), wait_until="domcontentloaded")
                page.wait_for_timeout(150)

                body_text = page.inner_text("body")
                missing_headlines = [hl for hl in expected_headlines if hl not in body_text]

                hrefs = page.eval_on_selector_all(
                    "a[href]", "els => els.map(e => (e.getAttribute('href') || '').trim().toLowerCase())"
                )
                for h in hrefs:
                    if h.startswith(("javascript:", "vbscript:", "data:")):
                        unsafe_hrefs.append(h)

                # Test safe interactive reader controls if present
                for label in ("Focus", "Compact", "Warm", "Paper"):
                    btn = page.locator(f"button:has-text('{label}')")
                    if btn.count() > 0 and btn.first.is_visible():
                        btn.first.click()
                        page.wait_for_timeout(60)
                        btn.first.click()
                        interactions_tested.append(label)

                for vp_name, w, h in VIEWPORTS:
                    page.set_viewport_size({"width": w, "height": h})
                    page.wait_for_timeout(80)
                    metrics = page.evaluate(
                        "() => ({scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth})"
                    )
                    overflow = metrics["scrollWidth"] > metrics["innerWidth"] + 2
                    viewport_results.append(
                        {
                            "viewport": vp_name,
                            "width": w,
                            "scroll_width": metrics["scrollWidth"],
                            "overflow": overflow,
                        }
                    )
            finally:
                browser.close()
    finally:
        tmp_path.unlink(missing_ok=True)

    overflow_any = any(v["overflow"] for v in viewport_results)
    passed = (
        not console_errors
        and not page_errors
        and not (offline and external_requests)
        and not unsafe_hrefs
        and not missing_headlines
        and not overflow_any
    )
    return {
        "passed": passed,
        "skipped": False,
        "viewports": viewport_results,
        "missing_headlines": missing_headlines,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "external_requests": external_requests,
        "unsafe_hrefs": unsafe_hrefs,
        "interactions_tested": interactions_tested,
    }
