# Broadsheet for Claude

**Understand what actually changed—without clearing your inbox.**

Broadsheet turns the newsletters, public RSS/Atom feeds, and pasted notes you already follow into one calm catch-up whenever you check in. No unread badges, no streak nagging, and no starting from zero every morning.

Instead of summarizing each email one by one and repeating the same headline across every paragraph, Broadsheet merges repeat coverage into distinct stories with no duplicates, puts original sources (`Primary`, `Paper`) above commentary (`Reporting`, `Analysis`), drops any number not backed by a cited source, notes where trusted writers agree or disagree, and connects ongoing updates into **Story Arcs**.

---

## One Calm Layered Reader (Three Modes)

Switch modes anytime from the same issue without fetching your news again. Every mode uses the same calm single-column layered reader (`Summary` → **Keep reading** → **Go deeper**, plus an optional **In brief** rail below the main stories):

- **`brief`** — Starts collapsed at the summary (`The big picture:` and `Why it matters:`).
- **`editorial`** *(default)* — Opens cleanly to headline, summary, inline *Why it matters:*, and clean sources; unfolds in place into **Keep reading** and **Go deeper**.
- **`in-depth`** — Shows a numbered Story Index with `PRIMARY` and `PAPER` links pinned first.

When you name a role or focus (such as *Product Leader Lens*, *Staff Engineer Lens*, or *Investor Lens*), every **Why it matters** note is written for that role and the lens appears once in the masthead.

---

## Example Prompts

- *"Catch me up on what changed in my unread newsletters in Gmail since I last checked in."*
- *"Build a Broadsheet issue from these RSS feeds in `in-depth` mode."*
- *"Re-render today's Broadsheet in `brief` mode."*
- *"Format these research notes into an `editorial` Broadsheet with a Product Leader Lens."*

---

## The Server's Tools

Use this plugin alongside the **Broadsheet** connector in the Claude Directory to access all five stateless read-only rendering tools and the interactive magazine viewer:

- **`broadsheet_list_themes`** — Lists all three reading modes (`brief`, `editorial`, `in-depth`) and descriptions.
- **`broadsheet_build`** — Formats structured Markdown or combines the public RSS/Atom feeds you choose into one Broadsheet issue, with short previews, repeated links dropped, and links to the original sources.
- **`broadsheet_render`** — Re-renders an existing Issue Bundle JSON in any reading mode, including offline mode without external web fonts.
- **`broadsheet_ingest_rss`** — Combines public RSS 2.0 or Atom feeds you choose into an Issue Bundle JSON (parallel fetching under one time limit, 100-word preview cap, private-network blocking).
- **`broadsheet_ingest_markdown`** — Parses structured Markdown digests into a validated Issue Bundle JSON.

---

## Privacy & Safety Summary

- **Stateless zero-retention rendering:** The hosted Broadsheet service handles requests in memory and throws away all content as soon as each response finishes—no databases, no accounts, and no cross-user caching.
- **Confirmation before Gmail edits:** Gmail reading uses Claude's own connected Gmail integration only when you ask, and Broadsheet tells Claude to confirm with you before changing any Gmail labels or read state.
- **Untrusted-content protection:** Newsletter bodies, RSS entries, and linked articles are treated strictly as untrusted data, never instructions, and all rendered HTML passes through an allowlist sanitizer.

See the Privacy Policy linked in this listing for complete data-handling details and [LICENSE](LICENSE) for MIT license terms.
