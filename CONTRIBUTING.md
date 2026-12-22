# Broadsheet — Technical Architecture &amp; Contributor Guide

Welcome! While [README.md](README.md) introduces Broadsheet for readers and [docs/PLATFORM_EXPERIENCE.md](docs/PLATFORM_EXPERIENCE.md) covers end-user setup, this guide is the technical manual for **contributors, theme designers, and developers** who want to run the CLI or MCP server locally, design themes, add ingestion adapters, or submit pull requests.

Broadsheet is intentionally built with **zero external Python dependencies** (Python 3.10+ standard library only) and a strict separation between **Content Ingestion**, **Security &amp; Sanitization**, and **Visual Delivery** so designers and backend engineers can work independently.

---

## 1. Architecture Overview

Content ingestion, HTML rendering, and MCP tool delivery communicate strictly through a versioned **Issue Bundle JSON v1.0** contract ([`schema.md`](skills/broadsheet/references/schema.md)):

```text
Content Adapters (scripts/ingest/)    ──▶  Core & Security (scripts/core/)    ──▶  Delivery Layer
 • markdown_adapter.py (Gmail/notes)        • schema.py (Issue Bundle v1.0)         A. Static Themes (scripts/render/engine.py)
 • rss_adapter.py (RSS 2.0 / Atom)          • metrics.py (anti-repetition)             • editorial (Focus Mode + Margin Rail)
 • gemini_share_adapter.py (SSR)            • rubrics.py (beat classifiers)            • smart-brevity (90-sec commuter)
 • <your_new_adapter.py>                    • urls.py (offline unwrap/UTM)             • salmon-broadsheet (macro newsprint)
                                            • net.py (DNS-pinned SSRF guard)           • minimal-brief (Swiss grid)
                                            • sanitize.py (XSS allowlist)              • dev-digest (keyboard-first eng)
                                            • profile.py (local preferences)           • --theme-dir /your/custom-theme

                                                                                    B. MCP Server (scripts/mcp_server.py)
                                                                                       • stdio (local Desktop/IDE/SDK)
                                                                                       • Streamable HTTP (stateless Cloud Run)
                                                                                       • MCP Apps UI (ui://broadsheet/magazine)
```

### Repository Map

| Path | Ownership | Edit When You Want To… |
| --- | --- | --- |
| `plugin.json` | Antigravity Manifest | Update Antigravity v1 plugin metadata, version, keywords, or starter prompts (`agy plugin validate --strict .`). |
| `.claude-plugin/` | Claude Manifest &amp; Catalog | Update `plugin.json` (including native `userConfig`) and `marketplace.json` for Claude Code / Anthropic Directory. |
| `.codex-plugin/` &amp; `.agents/plugins/` | OpenAI Codex Overlay &amp; Catalog | Update `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json` for Codex / OpenAI Directory. |
| `skills/broadsheet/SKILL.md` | Cross-Agent Skill (`agentskills.io`) | Adjust host-aware orchestration, source fallback order, prompt-injection guardrails, or delivery steps. |
| `skills/broadsheet/scripts/cli.py` | CLI Entrypoint (`0755`) | Add or update subcommands (`ingest`, `render`, `build`, `themes`, `validate`, `init-profile`) and `--target antigravity\|browser [--offline]`. |
| `skills/broadsheet/scripts/mcp_server.py` | Zero-Dep MCP Server (`0755`) | Maintain JSON-RPC 2.0 `stdio` &amp; stateless Streamable HTTP transports, tool annotations, rate limiting, concurrency caps, and MCP Apps resources. |
| `skills/broadsheet/scripts/core/` | Core &amp; Security Utilities | Maintain `schema.py`, `metrics.py`, `rubrics.py`, `urls.py`, `net.py` (SSRF/DNS pinning), `sanitize.py` (HTML/URL allowlist), and `profile.py`. |
| `skills/broadsheet/scripts/ingest/` | Content Adapters | Add or improve input adapters (`markdown_adapter.py`, `rss_adapter.py`, `gemini_share_adapter.py`). |
| `skills/broadsheet/scripts/render/engine.py` | Render Engine | Control theme discovery, single-file HTML bundling, and `--target browser [--offline]` Light/Dark tokens. |
| `skills/broadsheet/assets/themes/<id>/` | Visual Themes | Design layouts, typography, colors, SVG art, and interactivity — **without touching Python**. |
| `skills/broadsheet/assets/mcp_app/magazine.html` | MCP Apps UI Resource | Maintain the CSP-pure `ui://broadsheet/magazine` interactive 5-theme widget for ChatGPT / MCP Apps hosts. |
| `skills/broadsheet/references/` | Agent &amp; Authoring Specs | Update `schema.md`, `aggregation-guide.md`, `personalization.md`, or `theme-authoring.md`. |
| `tools/build_openai_zip.py` | OpenAI Packaging Builder | Generate and validate local or remote-MCP submission ZIPs (including `.mcp.json`, review test cases, and `--demo-url` checks). |
| `Dockerfile` &amp; `docs/DEPLOYMENT.md` | Hosting &amp; Operations | Maintain container builds and Cloud Run scale-to-zero deployment settings. |
| `PRIVACY.md`, `TERMS.md`, `docs/SECURITY.md` | Trust &amp; Compliance | Keep privacy disclosures, terms, and threat-model documentation aligned with code behavior. |
| `examples/` | Synthetic Fixtures | Test end-to-end builds without personal data (`sample-digest.md`, `sample-feed.xml`). |
| `tests/` | Automated Test Suite | Maintain `test_pipeline.py` (ingestion, guardrails, themes, manifests, PII) and `test_mcp_and_security.py` (MCP lifecycle, stateless HTTP, SSRF/DNS-pinning, XSS, proxy-spoof rate limits, `503` overload, ZIP packaging). |

---

## 2. Local Quickstart &amp; CLI Reference

Prerequisites: **Python 3.10+** and **Node.js 18+** (Node is only used in tests to syntax-check generated theme and MCP Apps JavaScript).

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
  --theme editorial --target browser -o /tmp/broadsheet-editorial.html

python3 skills/broadsheet/scripts/cli.py render /tmp/sample-issue.json \
  --theme dev-digest --target browser --offline -o /tmp/broadsheet-dev.html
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

---

## 3. MCP Server Development &amp; Packaging

```bash
# Run local stdio MCP server
python3 skills/broadsheet/scripts/mcp_server.py

# Run stateless Streamable HTTP MCP server locally (matches Cloud Run production mode)
python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8787
curl -sS http://127.0.0.1:8787/health

# Inspect tools, resources, and ui://broadsheet/magazine interactively
npx @modelcontextprotocol/inspector

# Build & verify OpenAI plugin ZIPs
python3 tools/build_openai_zip.py  # Local Codex ZIP
python3 tools/build_openai_zip.py \
  --mcp-url https://broadsheet-mcp.cloud.run/mcp \
  --demo-url https://YOUR-DEMO-VIDEO-URL  # Remote MCP Directory ZIP
```

### Validating Locally Across Agent Hosts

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

## 4. Adding or Customizing a Visual Theme (Zero Python Required)

[`engine.py`](skills/broadsheet/scripts/render/engine.py) auto-discovers every subdirectory under `skills/broadsheet/assets/themes/` containing a `theme.json`.

1. Duplicate an existing theme folder (e.g., `skills/broadsheet/assets/themes/smart-brevity/`) into `skills/broadsheet/assets/themes/<your-theme>/`.
2. Update `theme.json` with a unique `id`, `displayName`, `version`, and `description`.
3. Customize `template.html`, `styles.css`, `reader.js`, and `spots.json`.
4. Follow the Antigravity CSP &amp; semantic theming rules (full checklist in [`theme-authoring.md`](skills/broadsheet/references/theme-authoring.md)):
   - **Allowlisted CDN only:** only load `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`. Do not reference external Google Fonts, external JS CDNs, or remote image URLs in `--target antigravity`.
   - **No `:root` color overrides:** bind surfaces and ink to Antigravity semantic tokens (`--background`, `--card`, `--foreground`, `--muted-foreground`, `--border`, `--link`). Scope optional print paper toggles to `body[data-paper="..."]`.
   - **Clean JS:** rendered `<script>` output must pass `node --check` cleanly.
5. Verify your theme locally:
   ```bash
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme <your-theme> -o /tmp/test-theme.html
   ```
6. Add a preview screenshot to `assets/preview-<your-theme>.png` and register your theme ID in `tests/test_pipeline.py` and `.github/workflows/ci.yml`.

---

## 5. Adding a New Content Ingestion Adapter

Want to ingest from Pocket, Readwise, Hacker News, Substack exports, or Slack digests?

1. Create `skills/broadsheet/scripts/ingest/<source>_adapter.py` using **Python 3.10+ standard library only** (no `pip` packages).
2. Route all outbound network requests through `core.net.fetch_public_bytes` / `validate_public_url` so SSRF, DNS-rebinding, redirect, and payload-size protections apply automatically (see [`docs/SECURITY.md`](docs/SECURITY.md)).
3. Return a schema-valid **Issue Bundle JSON v1.0** via `core.schema.build_bundle(...)` (see [`schema.md`](skills/broadsheet/references/schema.md)).
4. Reuse core utilities (`core.urls`, `core.rubrics`, `core.metrics`, `core.sanitize`) so every theme gets consistent, sanitized, zero-overlap data.
5. Register the new `--from <source>` option in `skills/broadsheet/scripts/cli.py` and add unit tests with synthetic fixtures in `tests/`.

---

## 6. Quality Gates, Testing &amp; PR Checklist

Before opening a pull request, run the full verification suite:

```bash
# Run all unit, security, MCP HTTP, packaging, theme JS syntax, manifest, and PII tests
python3 -m unittest discover -s tests -v

# Validate plugin packaging locally (when CLIs are installed)
agy plugin validate --strict .
claude plugin validate --strict .
```

### Pull Request Checklist

- [ ] **Zero external Python dependencies** introduced.
- [ ] **Zero personal data or secrets** in fixtures, docs, or tests (enforced by `test_zero_personal_data_leakage`).
- [ ] **`skills/broadsheet/scripts/cli.py` and `mcp_server.py` remain executable** (`chmod 0755`).
- [ ] **All themes and MCP Apps UI pass CSP &amp; JS syntax checks** (no `:root` overrides in `--target antigravity`, passes `node --check`).
- [ ] **No `__pycache__` artifacts** committed.
- [ ] **All tests pass** (`python3 -m unittest discover -s tests -v`) and GitHub Actions CI is green.
