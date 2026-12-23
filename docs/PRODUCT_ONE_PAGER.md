# Broadsheet — Product One-Pager

**Status:** Internal Strategy Draft  
**Audience:** Core team, advisors, platform partners  
**Scope:** Product strategy only (separate from the external launch story and engineering docs)

---

## 1. Outcome, Constraints & Product Principles

### User Outcome (Goal)
**Understand what actually changed in the topics you care about—fast enough to use it.**  
Easy reading is just a way to get there. The real goal is clear understanding.

### Constraints
- Start from the emails, writers, and chat assistants people already use.
- Respect publisher paywalls and link straight to the original source.

### Five Product Principles (`X over Y`)
Every feature and claim must trace back to one of these tie-breakers. If it does not, we cut it.

| # | Principle | What Other Apps Choose Instead (`Y`) | What We Build Because of It |
| :- | :--- | :--- | :--- |
| **1** | **Catch up on your own schedule** over **Unread-count guilt** | Unread badges, push alerts, daily streaks, clearing every email. | No unread badges. No streak nagging. Cover whatever time passed since your last visit—1 day or 5 days—and say plainly if little changed. |
| **2** | **Work where you already read** over **Making you switch apps** | Separate reader apps that make you move all your subscriptions first. | Live inside the assistants and reading sources people already open. No setup tax before the first useful issue. |
| **3** | **Cut the noise** over **Show everything** | Endless timelines and "12 links you might have missed" lists. | Merge repeat coverage into one story. Hide extra details until you click. Judge quality by what we safely leave out. |
| **4** | **Show the source** over **Black-box summaries** | Chat answers that mix original papers with secondhand opinions. | Put original links (papers, official posts, filings) above commentary, remove tracking links, and drop any number not backed by a source. |
| **5** | **Remember the whole story** over **Starting from zero every day** | Resetting every morning like Day 1 and repeating old background. | Remember what you already saw and connect follow-up news into ongoing **Story Arcs** so your understanding builds week by week. |

---

## 2. The Problem

Heavy readers—founders, engineers, researchers, and analysts—follow 20 to 50 newsletters, blogs, and research feeds. Most days, those sources repeat the same five to eight stories wrapped in filler and tracking links.

Today's tools fall short on both sides:

- **Inboxes and feed readers** pile up every message with no merging and growing unread guilt. Miss three days on a trip and the backlog feels impossible, so people give up.
- **Basic chat summaries** save a minute today, then break trust tomorrow. They do not know your favorite writers, repeat what you saw yesterday, mix facts with opinions, and forget everything by next week.

---

## 3. Why People Try It on Day One vs. Why They Stay After a Month

Basic daily summaries of today's headlines will soon be built into every assistant. Stopping at a daily summary gives people no reason to stick around.

- **Day One (Easy Catch-Up):** Meet readers where they already are and merge repeat sources into one short catch-up of only what changed since their last visit.
- **Day Thirty and Beyond (Ongoing Story Arcs & Memory):** Over weeks, connect related stories into simple timelines—showing changes of direction, big turning points, and where trusted writers changed their minds. A blank chat window cannot recreate two months of your reading history.

### Three Reading Modes
Principles #3 and #4 point to **three** reading modes—each built for one clear way people read, not just for looks:

1. **Brief** *(90-second scan)* — The core fact, why it matters to you, and checked numbers. Extra details stay hidden until you click.
2. **Editorial** *(Full read)* — Calm magazine layout with full background, numbered sources in the side margin, and Focus Mode.
3. **Technical** *(Original sources first)* — Papers, official posts, and releases pinned at the top, with keyboard shortcuts.

Broadsheet ships strictly these three focused reading modes (plus light and warm paper comfort inside Editorial mode) instead of extra decorative themes.

---

## 4. Four Clear Ways Heavy Readers Use Broadsheet

Built for heavy readers tracking 20 to 50 sources. Each job is distinct and covers a different need:

| # | Job | Time & Depth | Current Problem | What Happens With Broadsheet |
| :- | :--- | :--- | :--- | :--- |
| **1** | **Catch up after missing a few days** | *Broad scan* (1–14 days) | 30+ emails repeat 5 stories; taking 4 days off creates a pile you never finish. | One short issue showing **only what changed since your last visit**—zero unread guilt. |
| **2** | **Check what really happened** | *Deep look* (One big story) | A major launch, paper, or rule lands; 6 newsletters spin it differently and bury the original link. | One view with the **original source on top**, plus where trusted writers agree or disagree. |
| **3** | **Follow a big story over weeks** | *Over time* (Weeks or months) | Daily digests forget everything—re-explaining basics every week and missing slow shifts. | Updates link into a **simple timeline** showing what moved over 30–90 days without repeating old backstory. |
| **4** | **Find something you read weeks ago** | *Looking back* (When writing) | A number you read three weeks ago is needed for a memo, buried in old emails. | Ask in plain English and get the **saved story, exact number, and clean original link** in seconds. |

---

## 5. Strategy & Ecosystem Fit

1. **A calm habit beats noisy alerts.** People come back when a tool saves real time and earns trust—without pinging them every hour.
2. **Memory over weeks beats daily summaries.** Built-in assistants can summarize *today*. Broadsheet tracks *what changed since last month* across the sources you pick.
3. **Good for writers and publishers.** Putting original links first and stripping tracking clutter sends real readers straight back to the source.
4. **Works inside the assistants you already use.** Readers keep their current habits instead of learning a brand-new app.

---

## 6. What We Will Not Build

Broadsheet will **not** become:

- **A social feed or trending tab.** No likes, comments, or chasing clicks.
- **A breaking-news ticker.** We care about understanding, not minute-by-minute panic.
- **An unread-count or streak app.** No badges, guilt alerts, or pressure to read everything you get.
- **A way around paywalls.** We respect publishers and link readers straight to the original article.
- **A pile of forgotten links.** Saving exists so you can find facts later, not hoard browser tabs.

---

## 7. Roadmap

- **Phase 1 — Clean Catch-Up & Source Checking:** Merge repeat stories, put original links first, clean tracking links, and offer three reading modes inside existing assistants.
- **Phase 2 — Personal Desk & Multi-Day Catch-Up:** Saved sources, memory across devices, catch-up since your last visit, and searchable saved stories.
- **Phase 3 — Automatic Story Arcs:** Group updates into multi-week timelines automatically, highlight changes of direction, and let people pull past timelines into work.

---

## 8. How We Measure Success & Key Risks

### Numbers That Matter
- **Time to catch up:** Most catch-ups finished in 3 to 5 minutes, even after a few days away.
- **Repeat visits without alerts:** Share of readers who come back within 7 days on their own.
- **Noise cut:** Share of incoming items merged or skipped as repeats.
- **Trust in original links:** How often readers click original sources versus commentary.
- **Memory in use:** Share of active readers reopening a Story Arc or finding a saved story within 30 days.

### Top Risks & How We Handle Them
| Risk | Why It Matters | Our Response |
| :--- | :--- | :--- |
| **Daily summaries get built in everywhere** | Assistants will summarize today's inbox for free. | Focus on **Story Arcs**, comparing writers, and personal reading memory. |
| **Empty first run** | New readers quit if they must add 15 feeds before seeing value. | Offer starter topic packs alongside inbox catch-up. |
| **Wrong numbers or claims** | One made-up figure ruins trust for good. | Follow Principle #4: drop any number without a real source link. |
