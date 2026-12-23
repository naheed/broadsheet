# Broadsheet for Claude

**Understand what actually changed—without clearing your inbox.**

Broadsheet turns the newsletters, public RSS/Atom feeds, and pasted notes you already follow into one calm catch-up edition when you lean in. No unread counters, no streak nagging, and no starting from scratch every morning.

Instead of summarizing each email one by one and repeating the same headline across every paragraph, Broadsheet merges overlapping coverage into Mutually Exclusive, Collectively Exhaustive (MECE) dispatches, separates primary proof (`Primary`, `Paper`) from commentary (`Reporting`, `Analysis`), drops any number not tied to a cited source, notes where trusted writers agree or diverge, and threads ongoing developments into Story Arcs.

---

## Three Functional Reading Modes

Switch modes anytime from the exact same compiled edition without re-fetching your news:

- **`brief`** — **Scan (90-second pass):** core fact, why it matters to your role, verified numbers, and collapsible **Go deeper** drawers.
- **`editorial`** *(default)* — **Understand (full context):** serif masthead, asymmetric reading column and Margin Rail, synced numbered citations, **Compact** view, **Focus Mode**, and paper palette toggle.
- **`technical`** — **Verify (primary sources first):** numbered release index with `PRIMARY` and `PAPER` links pinned first and keyboard navigation.

---

## Example Prompts

- *"Catch me up on what changed in my unread newsletters in Gmail since I last checked in."*
- *"Build a Broadsheet edition from these RSS feeds in `technical` mode."*
- *"Re-render today's Broadsheet in `brief` mode."*
- *"Format these research notes into an `editorial` Broadsheet with a Product Leader Lens."*

---

## The Server's Tools

Use this plugin alongside the **Broadsheet** connector in the Claude Directory to access all five stateless read-only rendering tools and the interactive magazine viewer:

- **`broadsheet_list_themes`** — Returns all three built-in reading modes (`brief`, `editorial`, `technical`) and descriptions.
- **`broadsheet_build`** — Parses synthesized Markdown or fetches public RSS/Atom feed URLs and renders a sanitized Broadsheet magazine issue.
- **`broadsheet_render`** — Re-renders an existing Issue Bundle JSON in any reading mode, including strict offline mode without external web fonts.
- **`broadsheet_ingest_rss`** — Fetches user-provided public RSS 2.0 or Atom feeds with private-network blocking and returns a structured Issue Bundle JSON.
- **`broadsheet_ingest_markdown`** — Parses structured Markdown digests into a validated Issue Bundle JSON.

---

## Privacy & Safety Summary

- **Stateless zero-retention rendering:** The hosted Broadsheet service processes requests transiently in memory and discards all content as soon as each response finishes—no databases, no accounts, and no cross-user caching.
- **Confirmation-gated Gmail actions:** Gmail reading uses Claude's own connected Gmail integration only when you ask, and Broadsheet instructs Claude to confirm with you before changing any Gmail labels or read state.
- **Untrusted-content protection:** Newsletter bodies, RSS entries, and linked articles are treated strictly as untrusted data, never instructions, and all rendered HTML passes through an allowlist sanitizer.

See the [Privacy Policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md) for complete data-handling disclosures and [LICENSE](LICENSE) for MIT license terms.
