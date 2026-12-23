# Broadsheet for Claude

**Understand what actually changed—without clearing your inbox.**

Broadsheet turns the newsletters, public RSS/Atom feeds, and pasted notes you already follow into one calm catch-up whenever you check in. No unread badges, no streak nagging, and no starting from zero every morning.

Instead of summarizing each email one by one and repeating the same headline across every paragraph, Broadsheet merges repeat coverage into distinct stories with no duplicates, puts original sources (`Primary`, `Paper`) above commentary (`Reporting`, `Analysis`), drops any number not backed by a cited source, notes where trusted writers agree or disagree, and connects ongoing updates into **Story Arcs**.

---

## Three Reading Modes

Switch modes anytime from the same issue without fetching your news again:

- **`brief`** — **90-second scan:** core fact, why it matters to you, checked numbers, and extra details hidden until you click.
- **`editorial`** *(default)* — **Full read:** serif masthead, calm reading column and side Margin Rail, numbered citations, **Compact** view, **Focus Mode**, and light/warm paper toggle.
- **`technical`** — **Original sources first:** numbered story index with `PRIMARY` and `PAPER` links pinned at the top and keyboard navigation.

---

## Example Prompts

- *"Catch me up on what changed in my unread newsletters in Gmail since I last checked in."*
- *"Build a Broadsheet issue from these RSS feeds in `technical` mode."*
- *"Re-render today's Broadsheet in `brief` mode."*
- *"Format these research notes into an `editorial` Broadsheet with a Product Leader Lens."*

---

## The Server's Tools

Use this plugin alongside the **Broadsheet** connector in the Claude Directory to access all five stateless read-only rendering tools and the interactive magazine viewer:

- **`broadsheet_list_themes`** — Returns all three built-in reading modes (`brief`, `editorial`, `technical`) and descriptions.
- **`broadsheet_build`** — Parses structured Markdown or fetches public RSS/Atom feed URLs and renders a clean Broadsheet magazine issue.
- **`broadsheet_render`** — Re-renders an existing Issue Bundle JSON in any reading mode, including offline mode without external web fonts.
- **`broadsheet_ingest_rss`** — Fetches user-provided public RSS 2.0 or Atom feeds with private-network blocking and returns a structured Issue Bundle JSON.
- **`broadsheet_ingest_markdown`** — Parses structured Markdown digests into a validated Issue Bundle JSON.

---

## Privacy & Safety Summary

- **Stateless zero-retention rendering:** The hosted Broadsheet service handles requests in memory and throws away all content as soon as each response finishes—no databases, no accounts, and no cross-user caching.
- **Confirmation before Gmail edits:** Gmail reading uses Claude's own connected Gmail integration only when you ask, and Broadsheet tells Claude to confirm with you before changing any Gmail labels or read state.
- **Untrusted-content protection:** Newsletter bodies, RSS entries, and linked articles are treated strictly as untrusted data, never instructions, and all rendered HTML passes through an allowlist sanitizer.

See the [Privacy Policy](https://github.com/naheed/broadsheet/blob/main/PRIVACY.md) for complete data-handling details and [LICENSE](LICENSE) for MIT license terms.
