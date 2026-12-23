# Broadsheet — Product One-Pager

**Status:** Internal Strategy Draft (Revised)  
**Audience:** Core team, advisors, platform partners  
**Scope:** Product strategy only (separate from external PR narrative and engineering design docs)

---

## 1. Outcome, Constraints & Product Principles

### User Outcome (Goal)
**Understand what actually changed in the domains you care about—fast enough to act on it.**  
Easy reading is a means, not the goal. The job is orientation and comprehension.

### Constraints
- Start from sources and assistants people already use (email inboxes, favorite writers, current chat and desktop assistants).
- Respect publisher paywalls and canonical source links.

### Five Falsifiable Product Principles (`X over Y`)
Every feature and launch claim must trace back to one of these tie-breakers. If it does not, we cut it.

| # | Principle | What a Competitor Chooses Instead (`Y`) | Product Decision It Forces |
| :- | :--- | :--- | :--- |
| **1** | **Lean-In Catch-Up over Inbox-Zero Guilt** | Unread counters, push pings, daily streaks, clearing every email. | No unread badges. No streak nagging. Compress whatever window passed since the last check-in—whether 1 day or 5 days—and say plainly if nothing material moved. |
| **2** | **Existing Habits over New Destinations** | Standalone reader apps requiring subscription migration on day one. | Live inside the assistants and reading sources users already open. Zero migration tax before the first useful brief. |
| **3** | **Subtraction over Completeness** | Chronological firehoses and "12 links you might have missed" roundups. | Merge overlapping mentions into one story. Hide depth behind progressive disclosure. Judge quality by what we safely cut. |
| **4** | **Proof Beside Every Claim over Opaque Synthesis** | Flat chat prose blending primary papers with third-hand spin. | Separate primary artifacts (papers, filings, official posts) from commentary, strip tracking redirects, and drop any number not tied to a source. |
| **5** | **Continuity Over Time over Amnesiac Snapshots** | Resetting every morning like Day 1, repeating background and yesterday's news. | Track what the reader already knows and thread developments into living **Story Arcs** so comprehension compounds across weeks. |

---

## 2. The Problem

Heavy readers—founders, engineers, researchers, and analysts—follow 20 to 50 newsletters, blogs, and research feeds. Most days, those sources recycle the same five to eight developments wrapped in filler and tracking links.

Current tools fail at both ends:

- **Inboxes and feed readers** push chronological volume with zero deduplication and rising unread guilt. Miss three days on a trip and the backlog becomes impossible, so readers quit.
- **Generic chat summaries** solve overload for one minute, then break trust the next. They do not know your trusted writers, repeat what you saw yesterday, flatten primary facts into commentary, and leave no durable memory across weeks.

---

## 3. Core Thesis: Wedge vs. Moat

Summarizing *today's zeitgeist* is quickly becoming a commodity built into every assistant. If Broadsheet stops at daily snapshots, platforms absorb it.

**Broadsheet separates its Day-1 wedge from its Day-30+ moat:**

- **Day-1 Wedge (Guilt-Free Catch-Up):** Meet readers inside their existing habits and compress overlapping sources into one fast brief covering only what changed since they last leaned in.
- **Day-30+ Moat (Living Story Arcs & Editorial Memory):** Over weeks, Broadsheet threads related dispatches into evolving timelines—highlighting reversals, slow inflection points, and where trusted writers changed their minds. A fresh chat window cannot reproduce 60 days of your personal editorial context.

### Three Functional Comprehension Modes
Principle #3 and #4 dictate **three** reading modes—each mapped to a distinct cognitive job, not cosmetic variety:

1. **Scan (*Brief*):** 90-second pass—core fact, why it matters to your role, verifiable numbers.
2. **Understand (*Editorial*):** Full context, background on demand, and narrative flow for slower comprehension.
3. **Verify (*Technical*):** Primary papers, filings, and official releases pinned first; secondary spin pushed down.

*(Additional visual palettes remain optional appearance preferences, not headline product modes.)*

---

## 4. MECE Key Use Cases (Heavy Users)

Four mutually exclusive, collectively exhaustive jobs across two axes—time horizon and depth—built for heavy readers managing 20 to 50 sources:

| # | Job | Axis | Current Friction | Outcome With Broadsheet |
| :- | :--- | :--- | :--- | :--- |
| **1** | **Catch Up on Lean-In** | *Breadth × Now* (1–7 days) | 30+ emails repeat 5 stories; taking 4 days off creates an unrecoverable backlog. | One compressed brief of **only what materially changed since last check-in**—zero unread guilt. |
| **2** | **Triangulate & Verify a Claim** | *Depth × Single Story* | A major launch, paper, or policy lands; 6 newsletters spin it differently and bury primary links. | One view separating **primary proof** from **where trusted writers agree or diverge**. |
| **3** | **Follow a Living Story Arc** | *Continuity × Weeks/Months* | Daily digests have amnesia—re-explaining basics every week and missing slow reversals. | Dispatches link into an **evolving timeline** showing what shifted over 30–90 days without rehashing backstory. |
| **4** | **Pull Evidence Into Work** | *Retrieval × Output* | A key figure read three weeks ago is needed for a memo, but buried across 4 newsletter archives. | Instant conversational recall of **saved dispatches and past arcs** with exact numbers and clean primary links. |

---

## 5. Strategic Bets & Ecosystem Fit

1. **Pull-based habit over notification fatigue.** A quiet, high-trust catch-up earns durable repeat visits when readers lean in—without competing via noisy alerts.
2. **Longitudinal arcs defeat snapshot commoditization.** Native assistant summaries cover *today*. Broadsheet owns *what changed since last month* inside the reader's chosen sources.
3. **Publisher-aligned open web.** Separating primary proof from commentary and stripping tracking clutter drives qualified deep-read clicks back to original publishers.
4. **One desk across existing assistants.** Readers keep the assistants and source habits they already trust instead of migrating to another standalone destination.

---

## 6. Explicit Non-Goals

Broadsheet will **not** become:

- **A social feed or algorithmic discovery engine.** No likes, comments, trending tabs, or engagement farming.
- **A breaking-news ticker.** We optimize for comprehension, not minute-by-minute urgency.
- **An unread-count or streak machine.** No badges, guilt notifications, or pressure to read everything received.
- **A paywall circumvention tool.** We respect publishers and link readers straight to the source.
- **An unread-link graveyard.** Saving exists for deliberate recall and evidence, not tab hoarding.

---

## 7. Product Roadmap (Value-Driven)

- **Phase 1 — Zero-Overlap Catch-Up & Verification Wedge:** Clean deduplication, primary-source separation, link cleanup, and the 3 comprehension modes running inside existing assistants.
- **Phase 2 — Personal Desk & Lean-In Delta:** Saved sources, persistent reading memory, arbitrary lean-in catch-up window ("since last check-in"), and searchable saved dispatches.
- **Phase 3 — Living Story Arcs (The Moat):** Automatic clustering of updates into multi-week timelines, explicit milestone/reversal summaries, and arc-level recall for memos and decisions.

---

## 8. Success Metrics & Key Risks

### Metrics That Matter
- **Comprehension speed:** Median catch-up completed in 3 to 5 minutes, even after a multi-day gap.
- **Lean-in return rate:** Share of readers who pull a new brief within 7 days without push nagging.
- **Overlap cut:** Share of raw incoming items merged or skipped as already covered.
- **Primary-source trust:** Click-through rate to verified primary links vs. commentary.
- **Continuity & recall:** Share of active readers reopening a Story Arc or pulling a saved dispatch within 30 days.

### Top Risks & Mitigations
| Risk | Why It Matters | Mitigation |
| :--- | :--- | :--- |
| **Snapshot commoditization** | Assistants will natively summarize today's inbox. | Double down on **Story Arcs**, writer triangulation, and personal reading memory. |
| **Cold-start emptiness** | New readers quit if forced to add 15 sources before seeing value. | Offer curated starter beats alongside zero-migration inbox catch-up. |
| **Silent editorial errors** | One invented number or misread claim breaks trust permanently. | Enforce Principle #4: drop unverified stats and keep primary proof next to every claim. |
