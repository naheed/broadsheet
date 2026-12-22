# Broadsheet — Technical Architecture &amp; Contributor Guide

Welcome! While [README.md](README.md) introduces Broadsheet for readers, this guide is the technical manual for **contributors, theme designers, and developers** who want to run the CLI locally, tweak layouts, add new ingestion sources, or submit PRs.

Broadsheet is intentionally built with **zero external Python dependencies** (Python 3.10+ standard library only) and a strict separation between **Content Ingestion** and **Visual Rendering** so designers and backend engineers can work independently.

---

## 1. Architecture Overview

Content ingestion and visual presentation communicate strictly through a versioned **Issue Bundle JSON v1.0** contract ([schema.md](skills/broadsheet/references/schema.md)):

```text
Content Adapters (scripts/ingest/)    ──▶  Issue Bundle JSON v1.0  ──▶  Theme Engine (scripts/render/)
 • markdown_adapter.py (Gmail/notes)        (core/schema.py)             • new-yorker (editorial + Focus Mode)
 • rss_adapter.py (RSS 2.0 / Atom)          (core/metrics.py)            • minimal-brief (Swiss grid)
 • gemini_share_adapter.py (SSR)             - numeric-root stat dedupe  • smart-brevity (90-sec commuter)
 • <your_new_adapter.py>                     - pull-quote echo filter    • salmon-broadsheet (FT markets)
                                             - TL;DR recap trimmer       • dev-digest (keyboard-first eng)
                                                                         • --theme-dir /your/custom-theme
```

### Repository Map

| Path | Ownership | Edit When You Want To… |
| --- | --- | --- |
| `plugin.json` | Antigravity Manifest | Update Antigravity v1 plugin metadata, version, keywords, or starter prompts (must stay strict-valid for `agy plugin validate --strict .`). |
| `.claude-plugin/` | Claude Code Manifest &amp; Catalog | Update `plugin.json` (including native `userConfig`) and `marketplace.json` for `claude plugin marketplace add naheed/broadsheet`. |
| `.codex-plugin/` &amp; `.agents/plugins/` | OpenAI Codex Overlay &amp; Catalog | Update `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json` for `codex plugin marketplace add naheed/broadsheet`. |
| `skills/broadsheet/SKILL.md` | Cross-Agent Skill (`agentskills.io`) | Adjust host-aware orchestration, source fallback priority, or delivery steps across Antigravity, Claude Code, and Codex. |
| `skills/broadsheet/scripts/cli.py` | CLI Entrypoint (`0755`) | Add or update subcommands (`ingest`, `render`, `build`, `themes`, `validate`, `init-profile`) and `--target antigravity\|browser`. |
| `skills/broadsheet/scripts/core/` | Core Utilities | Modify URL unwrapping/UTM stripping (`urls.py`), beat classifiers (`rubrics.py`), anti-repetition guardrails (`metrics.py`), JSON validation (`schema.py`), or profile loader (`profile.py`). |
| `skills/broadsheet/scripts/ingest/` | Content Layer | Add or improve input adapters (`markdown_adapter.py`, `rss_adapter.py`, `gemini_share_adapter.py`). |
| `skills/broadsheet/scripts/render/engine.py` | Render Engine | Control theme discovery, single-file HTML bundling, and `--target browser` standalone OS Light/Dark CSS tokens. |
| `skills/broadsheet/assets/themes/<id>/` | Visual Layer | Design or customize layouts, typography, colors, SVG art, and interactivity — **without touching Python**. |
| `skills/broadsheet/references/` | Specs &amp; Guides | Update schema docs, editorial zero-overlap rules, personalization keys, or theme authoring specs. |
| `examples/` | Synthetic Fixtures | Test end-to-end builds without personal data (`sample-digest.md`, `sample-feed.xml`). |
| `tests/test_pipeline.py` | Automated Tests | Verify ingestion, guardrails, all themes (including `node --check`), manifest compliance, and PII leakage guards. |

---

## 2. Local Quickstart &amp; CLI Reference

Prerequisites: **Python 3.10+** and **Node.js 18+** (Node is only used in tests to syntax-check generated theme JavaScript).

### Try a 30-Second Local Build

```bash
# List all discovered themes
python3 skills/broadsheet/scripts/cli.py themes

# 1. Ingest the synthetic sample digest into Issue Bundle JSON
python3 skills/broadsheet/scripts/cli.py ingest \
  --from markdown examples/sample-digest.md \
  --date 2026-12-22 -o /tmp/sample-issue.json

# 2. Validate the bundle against Issue Bundle JSON v1.0
python3 skills/broadsheet/scripts/cli.py validate /tmp/sample-issue.json

# 3. Render the exact same JSON for standalone browsers (automatic OS Light/Dark mode)
python3 skills/broadsheet/scripts/cli.py render /tmp/sample-issue.json \
  --theme new-yorker --target browser -o /tmp/broadsheet-ny.html

python3 skills/broadsheet/scripts/cli.py render /tmp/sample-issue.json \
  --theme dev-digest --target browser -o /tmp/broadsheet-dev.html
```

### One-Shot `build` &amp; Profile Initialization

```bash
# One-shot RSS build for local browser viewing
python3 skills/broadsheet/scripts/cli.py build \
  --from rss examples/sample-feed.xml \
  --theme salmon-broadsheet --target browser -o /tmp/broadsheet-rss.html

# Create a local personalization profile (~/.config/broadsheet/profile.json)
python3 skills/broadsheet/scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Staff Engineer Lens" \
  --theme dev-digest \
  --gmail-query "label:Newsletters -label:_Broadsheet/Read newer_than:2d" \
  --digested-label "_Broadsheet/Read"
```

### Installing &amp; Validating Locally Across Agents

```bash
# Google Antigravity
agy plugin validate --strict .
agy plugin install .

# Claude Code / Claude CLI
claude plugin validate --strict .
claude --plugin-dir .

# OpenAI Codex CLI
codex plugin marketplace add .
```

---

## 3. Adding or Customizing a Visual Theme (Zero Python Required)

[`engine.py`](skills/broadsheet/scripts/render/engine.py) auto-discovers every subdirectory under `skills/broadsheet/assets/themes/` containing a `theme.json`.

1. Duplicate an existing theme folder (e.g., `skills/broadsheet/assets/themes/smart-brevity/`) into `skills/broadsheet/assets/themes/<your-theme>/`.
2. Update `theme.json` with a unique `id`, `displayName`, `version`, and `description`.
3. Customize `template.html`, `styles.css`, `reader.js`, and `spots.json`.
4. Follow the Antigravity CSP &amp; semantic theming rules (full checklist in [theme-authoring.md](skills/broadsheet/references/theme-authoring.md)):
   - **Allowlisted CDN only**: only load `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`. Do not reference external Google Fonts, external JS CDNs, or remote image URLs.
   - **No `:root` color overrides**: bind surfaces and ink to Antigravity semantic tokens (`--background`, `--card`, `--foreground`, `--muted-foreground`, `--border`, `--link`). If your theme offers an optional print paper toggle, scope it to an explicit `body[data-paper="..."]` selector.
   - **Clean JS**: rendered `<script>` output must pass `node --check` cleanly.
5. Verify your theme locally:
   ```bash
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme <your-theme> -o /tmp/test-theme.html
   ```
6. Add a preview screenshot to `assets/preview-<your-theme>.png` and register your theme ID in `tests/test_pipeline.py` and `.github/workflows/ci.yml`.

---

## 4. Adding a New Content Ingestion Adapter

Want to ingest from Pocket, Readwise, Hacker News, Substack exports, or Slack digests?

1. Create `skills/broadsheet/scripts/ingest/<source>_adapter.py` using **Python 3.10+ standard library only** (no `pip` packages).
2. Return a schema-valid **Issue Bundle JSON v1.0** via `core.schema.build_bundle(...)` (see [schema.md](skills/broadsheet/references/schema.md)).
3. Reuse core utilities so every theme gets consistent, clean data:
   - `core.urls.unwrap_url` &amp; `publisher_from_url` — strip redirect wrappers and UTM tracking parameters.
   - `core.rubrics.classify_rubric` — assign domain-agnostic beats &amp; motifs.
   - `core.metrics` (`dedupe_stats`, `filter_redundant_pull_quote`, `trim_tldr_echo`, `chunk_paragraphs`) — enforce Broadsheet's zero-overlap editorial guardrails.
4. Register the new `--from <source>` option in `skills/broadsheet/scripts/cli.py`.
5. Add unit tests with synthetic fixtures in `tests/test_pipeline.py`.

---

## 5. Quality Gates, Testing &amp; PR Checklist

Before opening a pull request, run the full verification suite:

```bash
# Run all unit tests, theme JS syntax checks, manifest checks, and PII guards
python3 -m unittest discover -s tests -v

# Validate Antigravity plugin packaging (if agy CLI is installed locally)
agy plugin validate --strict .
```

### Pull Request Checklist

- [ ] **Zero external Python dependencies** introduced.
- [ ] **Zero personal data or secrets** in fixtures, docs, or tests (enforced by `test_zero_personal_data_leakage` in `tests/test_pipeline.py` — no real email addresses, private Gmail labels, or personal Gemini share URLs).
- [ ] **`skills/broadsheet/scripts/cli.py` remains executable** (`chmod 0755`).
- [ ] **All themes pass CSP &amp; syntax checks** (no `:root` overrides, no external fonts/CDNs beyond allowlisted Tailwind, passes `node --check`).
- [ ] **No `__pycache__` artifacts** committed.
- [ ] **Tests pass** (`python3 -m unittest discover -s tests -v`) and GitHub Actions CI is green.
