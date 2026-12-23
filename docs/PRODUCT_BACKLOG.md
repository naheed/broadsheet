# Broadsheet — Idea Backlog, Reader Research & Experiments

**Status:** Living Backlog (Draft — not committed to the roadmap yet)  
**Rule:** Every idea stays in this backlog until a small 1–2 week test proves real reader value. Only winners move into GitHub roadmap issues.

---

## 1. What Heavy Readers Actually Say (Reddit & Hacker News Research)

Reviewing 2024–2026 threads across `r/digitalminimalism`, `r/productivity`, `r/getdisciplined`, `r/PKMS`, `r/ObsidianMD`, `r/ExperiencedDevs`, and Hacker News surfaced five clear patterns:

1. **People miss having an ending.**  
   On [r/digitalminimalism](https://www.reddit.com/r/digitalminimalism/comments/1pd4uuw/does_anyone_else_struggle_w_information_overload/), a top comment put it simply: *"Buy a newspaper. It has a beginning, a middle and an end, and once you've finished reading it, that's your news done for the day."* Inboxes and feeds never end, so readers quit ([r/productivity](https://www.reddit.com/r/productivity/comments/1qbe5tv/im_officially_giving_up_on_newsletters_my_inbox/)).
2. **Saved links turn into graveyards.**  
   Readers call this the "Collector's Fallacy"—saving articles they never open again ([r/PKMS](https://www.reddit.com/r/PKMS/comments/smsdo3/how_do_you_deal_with_collectors_fallacy_and/)). People say saving only works when you can search later *by meaning and topic*, not just by folder or exact keyword ([r/getdisciplined](https://www.reddit.com/r/getdisciplined/comments/1tghhu7/how_do_you_personally_deal_with_information/)).
3. **Sorting notes feels like unpaid homework.**  
   Heavy readers burn out keeping tags and folders tidy in apps like Obsidian and Readwise. Some are now wiring up custom MCP servers so their AI assistant remembers saved articles for them without manual sorting ([r/PKMS](https://www.reddit.com/r/PKMS/comments/1rqv62k/i_spent_years_trying_to_build_a_second_brain_with/)).
4. **Busy builders are moving to "just-in-time" reading.**  
   Senior engineers with scarce time say most daily tech news stops mattering within weeks ([r/ExperiencedDevs](https://www.reddit.com/r/ExperiencedDevs/comments/1hr7iee/how_do_you_keep_yourself_updated_without_being/)). Others note newsletters eat nearly a full workday each week ([Hacker News](https://news.ycombinator.com/item?id=45003126)). Instead of reading everything daily, they wait and learn when a real work task needs it.
5. **People distrust black-box AI filters.**  
   On [Hacker News](https://news.ycombinator.com/item?id=41329776), one reader wrote: *"The only person I trust to decide what is important for me to see is myself."* Other threads point to AI news tools getting facts wrong, inventing links, and taking clicks away from original writers ([HN #45427248](https://news.ycombinator.com/item?id=45427248), [HN #45668990](https://news.ycombinator.com/item?id=45668990)).

---

## 2. Two Counter-Intuitive Ideas Hiding Behind That Behavior

### Bet A: "Ask Your Unread Archive" *(Read Only When Work Needs It)*
- **What every other app assumes:** You must read newsletters on the day they arrive so the facts sit in your head until you need them later.
- **What users actually do:** Busy people skip reading for three weeks, then scramble to find trusted takes *the exact moment* they write a doc or make a decision.
- **The idea:** Broadsheet quietly indexes checked facts, numbers, and original links from the writers you follow—*even from emails you never opened*. When you start a real project inside Gemini, Claude, or Antigravity, you ask: *"What did the writers I trust say about X in the last 90 days?"* Broadsheet builds a short, source-backed mini-issue just for that decision.
- **Why Broadsheet fits:** Standalone readers (Substack, Feedly, Readwise) live in a separate app. Broadsheet already sits inside the AI assistant where you actually write and decide.

### Bet B: "The 14-Day Hype Filter" *(Slower News on Purpose)*
- **What every other app assumes:** Better news means *faster* news—instant alerts and same-day takes.
- **What users actually do:** Experienced builders complain that most breaking tech and market news turns out to be noise two weeks later.
- **Why waiting 14 days wins twice:**
  1. **Hype fades on its own:** Flashy launches nobody talks about a week later drop out automatically.
  2. **Real depth shows up:** On Day 1, all you get is a company press release and quick hot takes. Two weeks later, the web has hands-on reviews, real test numbers, real-world bug reports, price comparisons, and honest second thoughts to pull from.
- **How It Works ("Once the Dust Settles"):**
  - **Simple survival bar (no black-box magic):** A story earns a spot after 14 days if at least two independent writers follow up on it, real hands-on proof appears (test scores, code, filings, or production write-ups), or the original claim shifts or reverses.
  - **Card layout:** *"Day 1 Claim"* vs. *"Day 14 Reality"* (two short lines each, plus clean links to the hands-on proof) and one quiet footer note (*"19 launches skipped—no follow-up after two weeks"*).
  - **Fastest zero-code test:** Build one real *"Once the Dust Settles"* Broadsheet issue by hand from the past 30 days of AI and engineering news using our existing `cli.py`, share it with 15–20 heavy readers, and see if at least half ask for next month's issue or forward it to teammates.

### Quick-Win Trust Twist: Subtle "What We Left Out" Footer Line
- Hiding behind the Hacker News distrust of AI filters is a simple fix: keep it **whisper-quiet, like a print newspaper's colophon**.
- **Default view:** A single muted line in the footer (*"Built from 28 items · 9 repeats merged · 6 promos skipped · [View skipped]"*).
- **Do not expose internal magic:** Never show internal scores, ranking rules, weights, or "AI confidence" debug details. Clicking `[View skipped]` opens only a plain, collapsed list of skipped titles so skeptical readers can check nothing important vanished—without turning a calm page into a dashboard.

---

## 3. Decision Rubric (Score 1–5 Each, Max 25)

| Factor | Question It Answers | Score 1 | Score 5 |
| :--- | :--- | :--- | :--- |
| **Real Pain** | Do heavy readers complain about this right now? | Nice-to-have wish | People quit apps or hack workarounds over it |
| **Principle Fit** | Does it obey our 5 Product Principles? | Needs alerts, guilt, or black-box AI | Zero guilt, clean sources, works where you read |
| **Compounding Value** | Does it get smarter after 30–90 days? | Same on Day 100 as Day 1 | Builds personal value a fresh chat cannot copy |
| **Growth Pull** | Does it bring in new readers or fix empty starts? | Only helps current power users | Naturally shared at work or fixes Day-1 setup |
| **Speed to Test** | Can we test it in 1–2 weeks with small effort? | Needs months of backend work | Testable with a tiny change or manual run |

---

## 4. Stack-Ranked Idea Backlog

Scores are listed as `(Real Pain, Principle Fit, Compounding Value, Growth Pull, Speed to Test)`.

| Rank | Idea | Type | Scores | Total | Test First (1–2 Weeks) | Pass Bar (Keep Building If...) |
| :-: | :--- | :--- | :---: | :---: | :--- | :--- |
| **1** | **Ask Your Unread Archive** *(just-in-time work brief)* | Intelligence | `5, 5, 5, 3, 4` | **22/25** | Run locally on 10 heavy readers' last 60 days of feeds/emails for 3 real work questions. | At least 6 of 10 paste a stat or original link into a real work doc or message. |
| **2** | **Subtle "What We Left Out" Footer** *(plain cut list)* | Trust | `5, 5, 3, 3, 5` | **21/25** | Add a whisper-quiet 1-line footer + collapsed skipped-title list to v1.8 issues (no scores/innards); test with 5–10 skeptical readers. | Readers stop opening raw newsletters to double-check what was skipped. |
| **3** | **1-Click "Share This Story / Arc"** *(clean team brief)* | Growth | `4, 5, 3, 5, 4` | **21/25** | Add a "Copy clean brief" button (summary + checked numbers + original links + quiet credit line). | At least 20% of active readers copy/share a brief in 14 days, with coworkers clicking through. |
| **4** | **Source Signal Report** *(who breaks news vs. repeats it)* | Intelligence | `4, 5, 5, 3, 4` | **21/25** | Run a simple Python script over 30 days of URLs/clusters for 5 readers (no LLM needed). | At least 3 of 5 readers mute or drop a repeat-heavy source right after reading the report. |
| **5** | **Shareable Topic Packs** *(1-click starter lists)* | Growth | `4, 4, 3, 5, 4` | **20/25** | Publish 3 starter packs (AI, Systems, Markets) and track clicks vs. manual feed entry. | Pack links convert at least 2x more first-time readers to a finished issue. |
| **6** | **The 14-Day Hype Filter** *("Once the Dust Settles" — Day 1 Claim vs. Day 14 Reality)* | Intelligence | `4, 5, 5, 4, 2` | **20/25** | Hand-build one real *"Once the Dust Settles"* issue from the past 30 days using `cli.py` and send it to 15–20 senior engineers (zero code; also naturally shareable). | At least 50% reply asking for next month's issue or forward it to a teammate. |
| **7** | **Who Changed Their Mind** *(reversal & promise tracking)* | Intelligence | `4, 5, 5, 3, 2` | **19/25** | Wait until Phase 3 Story Arcs exist; hand-curate 5 real reversal examples to test interest. | Readers rate reversal cards higher than normal daily updates in blind tests. |
| **8** | **Publisher "Read Me Calmly" Link** *(writer opt-in)* | Growth | `3, 5, 2, 4, 2` | **16/25** | Pitch 10 newsletter writers on linking Broadsheet instead of losing burned-out readers. | At least 2 writers agree to test it in their welcome email or footer. |

---

## 5. Recommended Next 30 Days (Test Order — Approved)

1. **This week (1 afternoon):** Prototype the subtle 1-line **"What We Left Out"** footer (plus plain collapsed skipped-title list—no internal scores or rules) on local `v1.8` issues and share with 5–10 skeptical heavy readers.
2. **Week 2 (small local script):** Test **Ask Your Unread Archive** against 60 days of real newsletters/feeds using real work questions (no cloud backend needed yet).
3. **Alongside Phase 2 (`#3`):** Ship **"Copy Clean Team Brief"** and the math-only **Source Signal Report**—both reuse the exact `feed_cache` and `read_history` data Phase 2 already collects, with zero extra AI cost.
4. **In parallel (zero code):** Hand-build one real *"Once the Dust Settles"* (**14-Day Hype Filter**) issue using *"Day 1 Claim vs. Day 14 Reality"* cards and send it to 15–20 engineers before automating it.

---

## 6. Ideas Explicitly Parked or Rejected

- **Public social feed / likes / comments:** Breaks our core calm reading promise.
- **Daily reading streaks or unread badges:** Triggers the exact guilt that makes readers quit.
- **Auto-saving every link without purpose:** Recreates the "read-it-later graveyard" people already hate.
- **Debug-style AI filter dashboards:** Showing internal scores, weights, or confidence meters clutters a calm reading page.
