# Broadsheet for Claude

**Understand what actually changed—without clearing your inbox.**

Broadsheet turns the newsletters, public RSS and Atom feeds, and pasted notes you already follow into one calm catch-up whenever you ask. No unread badges, no streak nagging, and no starting from zero every morning.

Instead of summarizing each email one by one and repeating the same headline across every paragraph, Broadsheet merges repeat coverage into distinct stories with no duplicates, puts original sources (`Primary`, `Paper`) above commentary (`Reporting`, `Analysis`), drops any number not backed by a cited source, notes where trusted writers agree or disagree, and labels a continuing topic as a **Story Arc** when you share an earlier issue in the chat.

---

## One Calm Layered Reader (Three Modes)

Switch modes anytime from the same issue without fetching your news again. Every mode uses the same calm single-column layered reader (`Summary` → **Keep reading** → **Go deeper**, plus an optional **In brief** rail below the main stories):

- **`brief`** — Starts collapsed at the summary (`The big picture:` and `Why it matters:`).
- **`editorial`** *(default)* — Opens cleanly to headline, summary, inline *Why it matters:*, and clean sources; unfolds in place into **Keep reading** and **Go deeper**.
- **`in-depth`** — Shows a numbered Story Index with `PRIMARY` and `PAPER` links pinned first.

When you name a role or focus (such as *Product Leader Lens*, *Staff Engineer Lens*, or *Investor Lens*), every **Why it matters** note is written for that role and the lens appears once in the masthead.

---

## Example Prompts

- *"Catch me up on what changed in my unread newsletters in Gmail over the past three days."*
- *"Build a Broadsheet issue from these RSS feeds in `in-depth` mode."*
- *"Re-render today's Broadsheet in `brief` mode."*
- *"Format these research notes into an `editorial` Broadsheet with a Product Leader Lens."*

---

## The Server's Tools

Use this plugin alongside the **Broadsheet** connector in the Claude Directory to access all five stateless read-only rendering tools and the interactive magazine viewer:

- **`broadsheet_list_themes`** — Lists all three reading modes (`brief`, `editorial`, `in-depth`) and descriptions.
- **`broadsheet_build`** — Formats structured Markdown or combines the public RSS and Atom feeds you choose into one Broadsheet issue, with short previews, repeated links dropped, and links to the original sources.
- **`broadsheet_render`** — Re-renders an existing Issue Bundle JSON in any reading mode, including offline mode without external web fonts.
- **`broadsheet_ingest_rss`** — Combines public RSS or Atom feeds you choose into an Issue Bundle JSON (parallel fetching under one time limit, 100-word preview cap, private-network blocking).
- **`broadsheet_ingest_markdown`** — Parses structured Markdown digests into a validated Issue Bundle JSON.

---

## Privacy & Safety Summary

- **What Broadsheet sends:** To build an issue, Claude sends the finished digest to the hosted Broadsheet connector. When you start from Gmail, that digest contains Claude's summaries of your newsletters and any short quotes and links it kept, not the original emails. When you start from feeds, Claude sends the feed addresses you chose, and the connector fetches those feeds.
- **What Claude opens:** When web browsing is on, Claude may open three to five publisher links from your newsletters to check facts, and may search the web when you ask to go deeper on a story. Ask Claude not to open links if you prefer.
- **No memory between chats:** Broadsheet does not remember earlier visits or issues. Name the period you want to catch up on, or share an earlier issue to continue its stories.
- **Stateless zero-retention rendering:** The hosted Broadsheet service handles requests in memory and throws away all content as soon as each response finishes—no databases, no accounts, and no cross-user caching.
- **Confirmation before Gmail edits:** Gmail reading uses Claude's own connected Gmail integration only when you ask, and Broadsheet tells Claude to confirm with you before changing any Gmail labels or read state.
- **Untrusted-content protection:** Newsletter bodies, RSS entries, and linked articles are treated strictly as untrusted data, never instructions, and all rendered HTML passes through an allowlist sanitizer.

## Troubleshooting

- **Claude cannot find the Broadsheet tools:** Add the Broadsheet connector from the Claude Directory, turn it on for the chat, and ask again.
- **Claude cannot read your newsletters:** Connect Gmail in Claude, or paste the newsletter text into the chat.
- **A feed is missing or fails:** Check that the feed is public and opens without signing in. Broadsheet blocks private network addresses and skips a feed that fails when others work.
- **The issue looks thin:** Ask for a longer period or add more sources. Broadsheet says so when little has changed.

## Support

For help or to report a problem, use the support link in this listing. Issues there are public, so leave out personal information. The privacy policy, also linked in this listing, has a private contact address and the full data-handling details. Broadsheet uses the MIT license, included with this plugin.
