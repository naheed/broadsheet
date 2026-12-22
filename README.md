# Broadsheet

> Turn cluttered inbox newsletters, RSS feeds, and digests into a calm, print-inspired interactive magazine — with **TL;DRs**, role-tailored **Why It Matters** pull-boxes, and clean, unwrapped primary sources.

**Broadsheet** is an open-source [Google Antigravity](https://antigravity.google) plugin engineered with a clean boundary between **Content Ingestion / Aggregation** and **Visual Layouts / Themes**. Zero external Python dependencies, zero API keys required, and zero personal data hardcoded in the plugin.

---

## Install in Antigravity

### Antigravity CLI (syncs automatically with Antigravity App & IDE)

```bash
agy plugin install https://github.com/naheed/broadsheet
```

Once installed, **Broadsheet** appears under **Plugins → Installed** with its icon, documentation, and clickable starter prompts. Invoke `/broadsheet` in any chat or describe what you want in natural language.

### Local / Workspace Install

```bash
git clone https://github.com/naheed/broadsheet.git
agy plugin validate --strict ./broadsheet
agy plugin install ./broadsheet
```

---

## Personalize Broadsheet with Your Agent

Broadsheet ships completely generic so anyone can install it safely. Every user personalizes their own beats, Gmail labels, reader lens, RSS feeds, and visual theme in a **local profile file** (`~/.config/broadsheet/profile.json` or workspace `.broadsheet.json`) — never committed to Git.

Just ask your agent:

- **Product Leader (Gmail newsletters)**:
  > *"Personalize Broadsheet: name it 'The Morning Pulse', use the `new-yorker` theme, set my reader lens to 'Product Leader Lens', scan Gmail `label:Newsletters -label:_Broadsheet/Read newer_than:2d`, and label processed threads `_Broadsheet/Read`."*
- **Software Engineer (RSS feeds)**:
  > *"Set up my Broadsheet profile with the `minimal-brief` theme, reader lens 'Staff Engineer Lens', and subscribe to these RSS feeds: ..."*
- **Investor / Analyst (Markets digest)**:
  > *"Configure Broadsheet as 'The Markets Dispatch' with an 'Investor Lens' scanning my Finance newsletters in Gmail."*

Or run the CLI helper directly:

```bash
python3 skills/broadsheet/scripts/cli.py init-profile \
  --publication "THE MORNING EDITION" \
  --lens "Product Leader Lens" \
  --theme new-yorker \
  --gmail-query "label:Newsletters -label:_Broadsheet/Read newer_than:2d" \
  --digested-label "_Broadsheet/Read"
```

See [skills/broadsheet/references/personalization.md](skills/broadsheet/references/personalization.md) for all profile keys and optional personal rule overlays.

---

## Architecture: Clean Building Blocks

Content ingestion and visual presentation communicate strictly through a versioned **Issue Bundle JSON v1.0** contract:

```text
Content Adapters (scripts/ingest/)  ──▶  Issue Bundle JSON v1.0  ──▶  Theme Engine (scripts/render/)
 • Gmail synthesis + Markdown             (schema.py + metrics.py)     • new-yorker (literary + Focus Mode)
 • RSS 2.0 / Atom XML feeds               • zero-overlap guardrails    • minimal-brief (Swiss grid)
 • Public Gemini share URLs               • numeric-root stat dedupe   • smart-brevity (90-sec commuter)
 • Pasted notes / digests                                              • salmon-broadsheet (FT markets)
                                                                       • dev-digest (keyboard-first eng)
                                                                       • --theme-dir /your/custom-theme
```

| Layer | Location | Edit When You Want To… |
| --- | --- | --- |
| **Core Utilities** | `skills/broadsheet/scripts/core/` | Adjust URL unwrapping/UTM stripping, beat rubrics, anti-repetition guardrails (`dedupe_stats`, `filter_redundant_pull_quote`, `trim_tldr_echo`), schema validation, or profile loading. |
| **Content Ingestion** | `skills/broadsheet/scripts/ingest/` | Add or modify content fetchers (`markdown_adapter.py`, `rss_adapter.py`, `gemini_share_adapter.py`, or new sources). |
| **Render Engine** | `skills/broadsheet/scripts/render/engine.py` | Control how theme assets are bundled into a single self-contained HTML file. |
| **Visual Themes** | `skills/broadsheet/assets/themes/<theme>/` | Tweak typography, drop caps, colors, columns, SVG spot art, or reader controls (`styles.css`, `template.html`, `reader.js`, `spots.json`) — **without touching Python**. |

---

## Built-In Themes (5 Personas)

### 1. `new-yorker` *(default — Literary Editorial + Focus Mode)*
Literary magazine spread with a compact above-the-fold serif masthead, asymmetric **8-column essay + 4-column Margin Rail** (featuring **By the Numbers** stat cards and hover-synced **`[1]`/`[2]` numbered references**), editorial **Pull Quotes**, auto-chunked deep-reading paragraphs, bespoke pen-and-ink SVG spot art, 30-second **Exec Brief** (`B`), distraction-free single-story **Focus Mode** (`F`, `←`/`→` pagination), archive search (`/`), `A-`/`A+` sizing, and an explicit **Theme | Paper** archival print toggle.

![Broadsheet New Yorker Editorial Theme](assets/preview-new-yorker.png)

### 2. `minimal-brief` *(Swiss-Grid Executive)*
High-density Swiss-grid executive brief with a synchronized sticky left table of contents, live beat filter chips, structured stat pills, expandable deep dives with pull quotes, and domain-tagged citation cards.

![Broadsheet Minimal Brief Theme](assets/preview-minimal-brief.png)

### 3. `smart-brevity` *(90-Second Commuter)*
Axios-inspired ultra-scannable commuter brief with a live word-count skim timer (`282 words · 1 min skim`), 1-tap story jump pills, bold lead-in bullets (**The big picture:**, **Why it matters:**, **By the numbers:**), and 1-tap **Go deeper** drawers with source role badges.

![Broadsheet Smart Brevity Theme](assets/preview-smart-brevity.png)

### 4. `salmon-broadsheet` *(Markets & Macro Broadsheet)*
Financial Times-inspired newspaper front page featuring a **Key Figures KPI ticker ribbon** (click any metric pill to jump straight to that dispatch), classic Lead Dispatch + secondary column grid, Strategic Impact callout, and an explicit **Theme | Salmon** warm `#FFF1E5` newsprint paper toggle.

![Broadsheet Salmon Broadsheet Theme](assets/preview-salmon-broadsheet.png)

### 5. `dev-digest` *(Keyboard-First Technical)*
Linear / Stripe Docs / HN engineering reader with a numbered **Release Index** table (`#01 [PAPER]`, `#03 [PRIMARY]`), **`PRIMARY` & `PAPER` artifacts pinned first** above story prose, beat filters, and full keyboard navigation (`j`/`k` move, `Enter` toggle details, `s` save, `/` filter).

![Broadsheet Dev Digest Theme](assets/preview-dev-digest.png)

List available themes anytime:

```bash
python3 skills/broadsheet/scripts/cli.py themes
```

---

## Try the Demo Locally (30 Seconds)

```bash
# 1. Ingest the included synthetic sample digest into Issue Bundle JSON
python3 skills/broadsheet/scripts/cli.py ingest \
  --from markdown examples/sample-digest.md \
  --date 2026-12-22 -o /tmp/sample-issue.json

# 2. Render with the New Yorker editorial theme
python3 skills/broadsheet/scripts/cli.py render /tmp/sample-issue.json \
  --theme new-yorker -o /tmp/broadsheet-ny.html

# 3. Render the exact same JSON with the Minimal Brief theme
python3 skills/broadsheet/scripts/cli.py render /tmp/sample-issue.json \
  --theme minimal-brief -o /tmp/broadsheet-brief.html
```

Or run a one-shot build from an RSS/Atom feed:

```bash
python3 skills/broadsheet/scripts/cli.py build \
  --from rss examples/sample-feed.xml \
  --theme new-yorker -o /tmp/broadsheet-rss.html
```

---

## Testing & Contributing

```bash
python3 -m unittest discover -s tests -v
```

Contributions are welcome — especially new **visual themes** (`assets/themes/<your-theme>/`) and new **ingestion adapters** (`scripts/ingest/`). See [CONTRIBUTING.md](CONTRIBUTING.md) and [theme-authoring.md](skills/broadsheet/references/theme-authoring.md).

## License

MIT — see [LICENSE](LICENSE).
