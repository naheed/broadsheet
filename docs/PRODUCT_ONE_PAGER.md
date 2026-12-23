# Broadsheet product one-pager

**Status:** Internal strategy draft
**Audience:** Core team, advisors, and platform partners

This page explains what Broadsheet is for, how we make decisions, and what we won't build. For the launch story, see the [product narrative](PRODUCT_NARRATIVE.md). For how it works, see the [contributor guide](../CONTRIBUTING.md).

## Goal

**Help people understand what changed in the topics they care about, fast enough to use it.**

Easy reading is only a way to get there. The goal is understanding.

We accept two constraints:

- We start from the emails, writers, and assistants that people already use.
- We respect publisher paywalls and link to the original source.

## The problem

Founders, engineers, researchers, and analysts often follow 20 to 50 newsletters, blogs, and research feeds. On most days, those sources repeat the same five to eight stories, wrapped in filler and tracking links.

Today's tools don't solve this:

- **Inboxes and feed readers** keep every message and count what you haven't read. After three days away, the backlog feels impossible, so people give up.
- **Chat summaries** save a minute today but don't last. They don't know which writers you trust, they repeat yesterday's news, they mix facts with opinions, and they forget it all by next week.

## Product principles

Each principle is a choice between two reasonable options. If a feature or claim doesn't follow from one of them, we cut it.

| # | We choose | Over | What other apps do | What we do |
| --- | --- | --- | --- | --- |
| 1 | **Catch up on your own schedule** | Unread-count guilt | Unread badges, alerts, and daily streaks | Cover the time since your last visit, whether that's one day or five. Say so when little has changed. |
| 2 | **Work where you already read** | Making you switch apps | A separate reader that you must move your subscriptions to | Run inside the assistants and sources that people already open. |
| 3 | **Cut the noise** | Show everything | Endless timelines and "12 links you might have missed" | Merge repeat coverage into one story. Hide details until you ask for them. Judge quality by what we can safely leave out. |
| 4 | **Show the source** | Answers you can't check | Summaries that mix original work with secondhand opinion | Put papers, official posts, and filings above commentary. Remove tracking links. Drop any number without a source. |
| 5 | **Remember the whole story** | Starting from zero every day | A daily reset that repeats old background | Remember what you've seen, and link follow-up news into Story Arcs. |

## Who it's for and when they use it

We design for people who follow 20 to 50 sources. They come to Broadsheet for four separate needs:

| Need | Problem today | With Broadsheet |
| --- | --- | --- |
| **Catch up after a few days away** (1 to 14 days) | More than 30 emails repeat five stories, and the pile never ends. | One short issue shows only what changed since the last visit. |
| **Check what really happened** (one big story) | Six newsletters describe a launch, paper, or ruling differently and bury the original link. | The original source is at the top, followed by where trusted writers agree and disagree. |
| **Follow a story over time** (weeks or months) | Daily digests explain the basics again each week and miss slow changes. | Updates join a timeline that shows what moved over 30 to 90 days. |
| **Find something read weeks ago** (while writing) | The number needed for a memo is buried in old email. | A plain-English question returns the saved story, the number, and the original link. |

## Why people try it and why they stay

Daily summaries will soon be built into every assistant. On their own, they give people no reason to choose Broadsheet or to stay.

- **Day one: a short catch-up.** Broadsheet merges repeat sources into one issue about what changed since the last visit.
- **Day 30 and later: memory.** Broadsheet links related stories into timelines that show turning points, reversals, and where writers changed their minds. A new chat can't recreate two months of someone's reading.

### One design, three additive layers

Form follows function. Instead of visual themes or separate reading modes that force you to re-read, Broadsheet uses **one** calm single-column reader with `Expand all`, `Saved`, `Search`, and `Aa` (text size and light/dark mode).

Every story unpacks in place—nothing above your eye ever rewrites itself:

1. **Summary (default):** The headline, two-sentence lead, inline *Why it matters:*, and a one-line **Sources:** strip.
2. **Keep reading:** Unpacks key numbers (only when earned), a word-for-word pull quote (only when real), and the full reporting from your gathered newsletters.
3. **Go deeper:** Checks primary documents, recent live web updates, and past Story Arc history. To keep morning issues fast, Broadsheet pre-builds this for the top 1–2 lead stories or active arcs and offers an honest on-demand live-search option (up to 1 minute) for the rest.

We don't add decorative themes or developer-only styles. Minor one-line updates go into a quiet **In brief** rail at the bottom instead of cluttering main stories.

## Strategy

1. **Earn a calm habit.** People come back when a tool saves them time and earns their trust, not because it sends alerts.
2. **Compete on memory, not on daily summaries.** An assistant can summarize today. Broadsheet tracks what changed since last month, across sources that the reader picked.
3. **Be good for publishers.** Original links come first, so readers go back to the source.
4. **Fit into existing habits.** Readers stay in the assistant that they already use.

## What we won't build

- **A social feed or trending tab.** No likes, no comments, and no chasing clicks.
- **A breaking-news ticker.** We help people understand events, not follow them minute by minute.
- **An unread counter or streak.** No badges, and no pressure to read everything.
- **A way around paywalls.** We send readers to the publisher's own page.
- **A pile of forgotten links.** People save stories so that they can find facts later.

## Roadmap

| Phase | What it adds |
| --- | --- |
| **1. Clean catch-up and source checking** | Merge repeat stories, put original links first, remove tracking links, and offer three levels of depth inside existing assistants. |
| **2. Personal desk and multi-day catch-up** | Save sources, keep memory across devices, catch up since the last visit, and search saved stories. |
| **3. Automatic Story Arcs** | Group updates into timelines without manual work, highlight reversals, and let people bring past timelines into their work. |

## How we measure success

| Measure | What we look for |
| --- | --- |
| **Time to catch up** | Most catch-ups take three to five minutes, even after a few days away. |
| **Return visits without alerts** | The share of readers who come back within 7 days on their own. |
| **Noise removed** | The share of incoming items that we merge or skip as repeats. |
| **Trust in original links** | How often readers open original sources compared with commentary. |
| **Memory in use** | The share of active readers who reopen a Story Arc or find a saved story within 30 days. |

## Risks

| Risk | Why it matters | Our response |
| --- | --- | --- |
| **Every assistant adds daily summaries** | People can get today's inbox summarized for free. | Focus on Story Arcs, comparing writers, and personal reading memory. |
| **The first issue is empty** | New readers leave if they must add 15 feeds before they see value. | Offer starter topic packs alongside inbox catch-up. |
| **A number or claim is wrong** | One invented figure can end a reader's trust. | Follow principle 4 and drop any number without a source link. |
