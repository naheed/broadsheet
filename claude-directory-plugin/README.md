# Broadsheet for Claude

**No BS. Just the signal.**

Broadsheet is a personal editorial intelligence plugin for Claude that turns 10–25 overlapping daily newsletters, public RSS/Atom feeds, or pasted reading notes into a calm, print-inspired interactive magazine you can scan in 3 minutes or read in depth over coffee.

Instead of summarizing each email one by one and repeating the same headline across every paragraph, Broadsheet clusters overlapping coverage into Mutually Exclusive, Collectively Exhaustive (MECE) dispatches, enforces strict zero-overlap sections (`TL;DR`, role-tailored `Why It Matters`, deduplicated `By the Numbers`, `Pull Quote`, and strictly new `More Details`), strips marketing noise into a one-line housekeeping footnote, and attaches clean canonical primary source links.

---

## Five Built-In Reading Themes

Switch themes anytime from the exact same compiled edition without re-fetching your news:

- **`editorial`** *(default)* — Literary magazine spread with serif masthead, drop caps, asymmetric Margin Rail, **Exec Brief**, **Focus Mode**, and archival Print Paper mode.
- **`smart-brevity`** — 90-second commuter brief with an upfront reading-time bar, one-tap story jump pills, bold lead-in bullets, and collapsible **Go deeper** drawers.
- **`salmon-broadsheet`** — Macro and markets newspaper layout with a clickable front-page **Key Figures** ticker ribbon, Lead Dispatch grid, and warm salmon newsprint surface.
- **`minimal-brief`** — Crisp Swiss-grid executive brief with a sticky table of contents, synchronized beat filter chips, and one-click deep dives.
- **`dev-digest`** — Keyboard-first engineering changelog and research reader with a numbered **Release Index** and `PRIMARY` and `PAPER` links pinned first.

---

## Example Prompts

- *"Turn my unread newsletters from the last 24 hours in Gmail into a morning Broadsheet."*
- *"Build a Broadsheet magazine from these RSS feeds using the `dev-digest` theme."*
- *"Re-render today's Broadsheet in `smart-brevity`."*
- *"Format these pasted meeting and research notes into an `editorial` Broadsheet with a Product Leader Lens."*

---

## The Server's Tools

Connect the paired **Broadsheet** MCP connector (`https://broadsheet-mcp.cloud.run/mcp`) in Claude to use all five stateless read-only rendering tools and the interactive magazine viewer:

- **`broadsheet_list_themes`** — Returns all five built-in magazine themes and descriptions.
- **`broadsheet_build`** — Parses synthesized Markdown or fetches public RSS/Atom feed URLs and renders a complete sanitized Broadsheet magazine issue.
- **`broadsheet_render`** — Re-renders an existing Issue Bundle JSON in any theme, including strict offline mode without external web fonts.
- **`broadsheet_ingest_rss`** — Fetches user-provided public RSS 2.0 or Atom feeds with private-network blocking and returns a structured Issue Bundle JSON.
- **`broadsheet_ingest_markdown`** — Parses structured Markdown digests into a validated Issue Bundle JSON.

---

## Privacy & Safety Summary

- **Stateless zero-retention rendering:** The hosted Broadsheet MCP service processes requests transiently in memory and discards all content as soon as each response finishes—no databases, no accounts, and no cross-user caching.
- **Confirmation-gated Gmail actions:** Gmail reading uses Claude's own connected Gmail integration only when you ask, and Broadsheet instructs Claude to confirm with you before changing any Gmail labels or read state.
- **Untrusted-content protection:** Newsletter bodies, RSS entries, and linked articles are treated strictly as untrusted data, never instructions, and all rendered HTML passes through an allowlist sanitizer.

See the [Privacy Policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md) for complete data-handling disclosures and [LICENSE](LICENSE) for MIT license terms.
