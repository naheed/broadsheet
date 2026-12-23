# Broadsheet idea backlog

**Status:** Draft. Nothing here is on the roadmap yet.

This page collects what heavy readers say they need, the ideas that follow from it, and a small test for each idea. An idea moves to a GitHub issue only after a one- to two-week test shows that readers value it.

## What heavy readers say

We read threads from 2024 to 2026 on Hacker News and in six Reddit communities: `r/digitalminimalism`, `r/productivity`, `r/getdisciplined`, `r/PKMS`, `r/ObsidianMD`, and `r/ExperiencedDevs`. Five patterns came up.

1. **People miss having an ending.** A top comment on [r/digitalminimalism](https://www.reddit.com/r/digitalminimalism/comments/1pd4uuw/does_anyone_else_struggle_w_information_overload/) said: *"Buy a newspaper. It has a beginning, a middle and an end, and once you've finished reading it, that's your news done for the day."* Inboxes and feeds never end, so [readers quit](https://www.reddit.com/r/productivity/comments/1qbe5tv/im_officially_giving_up_on_newsletters_my_inbox/).

2. **Saved links are rarely opened again.** Readers call this the ["Collector's Fallacy"](https://www.reddit.com/r/PKMS/comments/smsdo3/how_do_you_deal_with_collectors_fallacy_and/). Some say that saving works only when you can [search later by meaning and topic](https://www.reddit.com/r/getdisciplined/comments/1tghhu7/how_do_you_personally_deal_with_information/), not only by folder or exact keyword.

3. **Sorting notes feels like unpaid homework.** Heavy readers burn out on keeping tags and folders tidy in apps like Obsidian and Readwise. Some now [build their own MCP servers](https://www.reddit.com/r/PKMS/comments/1rqv62k/i_spent_years_trying_to_build_a_second_brain_with/) so that their assistant remembers articles for them.

4. **Busy engineers read when they need to.** Senior engineers say that [most daily tech news stops mattering within weeks](https://www.reddit.com/r/ExperiencedDevs/comments/1hr7iee/how_do_you_keep_yourself_updated_without_being/). Others say that newsletters take [nearly a full workday each week](https://news.ycombinator.com/item?id=45003126). They wait, and learn when a task calls for it.

5. **People distrust AI filters that they can't check.** One [Hacker News reader](https://news.ycombinator.com/item?id=41329776) wrote: *"The only person I trust to decide what is important for me to see is myself."* Other threads describe AI news tools that [get facts wrong, invent links](https://news.ycombinator.com/item?id=45427248), and [take clicks from the original writers](https://news.ycombinator.com/item?id=45668990).

## Three ideas in detail

### Ask your unread archive

**What other apps assume:** You read newsletters on the day they arrive and remember the facts until you need them.

**What people do:** They skip reading for three weeks. Then they look for trusted opinions when they have a document to write or a decision to make.

**The idea:** Broadsheet indexes facts, numbers, and original links from the writers you follow, including emails you never opened. When you start a project, you ask your assistant: "What did the writers I trust say about X in the last 90 days?" Broadsheet builds a short issue with sources for that decision.

**Why it fits Broadsheet:** Substack, Feedly, and Readwise are separate apps. Broadsheet already runs inside the assistant where you write and decide.

### The 14-day hype filter

**What other apps assume:** Better news is faster news.

**What people do:** Experienced engineers say that most breaking tech and market news turns out to be noise two weeks later.

**The idea:** Wait 14 days, then publish an issue called "Once the Dust Settles". Waiting helps in two ways:

- **Hype fades.** Launches that nobody mentions a week later drop out.
- **Evidence appears.** On day 1 there's a press release and some quick opinions. Two weeks later there are hands-on reviews, test results, bug reports, and price comparisons.

A story earns a place if at least one of these is true:

- Two or more independent writers follow up on it.
- Hands-on evidence appears, such as test scores, code, filings, or reports from production use.
- The original claim changes or reverses.

Each story compares the "Day 1 claim" with the "Day 14 reality" in two short lines each, with links to the evidence. A footer says how many launches were left out, such as "19 launches skipped because nobody followed up after two weeks".

**Fastest test:** Build one issue by hand with `cli.py`, using AI and engineering news from the past 30 days. Share it with 15 to 20 heavy readers. See whether at least half ask for the next one or forward it.

### A "What we left out" footer

This idea responds to readers who distrust AI filters. Keep it as quiet as the small print in a newspaper.

- **By default**, show one muted line in the footer: "Built from 28 items · 9 repeats merged · 6 promos skipped · View skipped".
- **When a reader selects "View skipped"**, open a plain list of the skipped titles, so that they can check that nothing important is missing.
- **Never show** scores, ranking rules, weights, or confidence levels. They would turn a calm page into a dashboard.

## How we score ideas

Each idea gets 1 to 5 points for each factor, for a maximum of 25.

| Factor | Question | 1 point | 5 points |
| --- | --- | --- | --- |
| **Real pain** | Do heavy readers complain about this now? | It would be nice to have | People quit apps or build workarounds |
| **Principle fit** | Does it follow our [product principles](PRODUCT_ONE_PAGER.md#product-principles)? | It needs alerts, guilt, or AI that people can't check | It causes no guilt, shows sources, and works where people read |
| **Compounding value** | Does it get better after 30 to 90 days? | Day 100 is the same as day 1 | It builds value that a new chat can't copy |
| **Growth pull** | Does it bring in readers or fix an empty first issue? | It helps only current heavy users | People share it at work, or it fixes first-day setup |
| **Speed to test** | Can we test it in one to two weeks? | It needs months of backend work | It needs a small change or a manual run |

## Ranked ideas

Scores are in this order: real pain, principle fit, compounding value, growth pull, speed to test.

| Rank | Idea | Type | Scores | Total | First test (1 to 2 weeks) | Continue if |
| :-: | --- | --- | :-: | :-: | --- | --- |
| **1** | **Ask your unread archive** | Intelligence | 5, 5, 5, 3, 4 | **22** | Run it locally on 10 heavy readers' last 60 days of feeds and emails, with 3 real work questions. | At least 6 of 10 paste a number or original link into a work document or message. |
| **2** | **"What we left out" footer** | Trust | 5, 5, 3, 3, 5 | **21** | Add the footer line and the list of skipped titles to v1.8 issues. Test with 5 to 10 skeptical readers. | Readers stop opening the original newsletters to check what was skipped. |
| **3** | **Share a story or Story Arc** | Growth | 4, 5, 3, 5, 4 | **21** | Add a "Copy clean brief" button that copies the summary, checked numbers, original links, and a short credit line. | At least 20% of active readers share a brief within 14 days, and coworkers open the links. |
| **4** | **Source signal report** (who breaks news and who repeats it) | Intelligence | 4, 5, 5, 3, 4 | **21** | Run a Python script over 30 days of links and story groups for 5 readers. No AI model is needed. | At least 3 of 5 readers mute or drop a source after they read the report. |
| **5** | **Topic packs** (starter lists of feeds) | Growth | 4, 4, 3, 5, 4 | **20** | Publish 3 packs (AI, systems, markets), and compare them with adding feeds by hand. | Packs bring at least twice as many first-time readers to a finished issue. |
| **6** | **The 14-day hype filter** | Intelligence | 4, 5, 5, 4, 2 | **20** | Build one issue by hand from the past 30 days with `cli.py`, and send it to 15 to 20 senior engineers. | At least 50% ask for the next issue or forward it to a teammate. |
| **7** | **Who changed their mind** (reversals and promises) | Intelligence | 4, 5, 5, 3, 2 | **19** | Wait for the automatic Story Arcs in phase 3. Until then, collect 5 real reversals by hand to test interest. | Readers rate reversals higher than daily updates in blind tests. |
| **8** | **A "Read me calmly" link for publishers** | Growth | 3, 5, 2, 4, 2 | **16** | Ask 10 newsletter writers to link to Broadsheet for readers who feel overloaded. | At least 2 writers agree to test it in a welcome email or footer. |

## Next 30 days

This order is approved.

1. **This week (one afternoon):** Prototype the "What we left out" footer on local v1.8 issues, and share it with 5 to 10 skeptical heavy readers.
2. **Week 2 (a small local script):** Test "Ask your unread archive" on 60 days of real newsletters and feeds, with real work questions. No cloud backend is needed.
3. **Alongside phase 2 ([#3](https://github.com/naheed/broadsheet/issues/3)):** Ship "Copy clean brief" and the source signal report. Both reuse the `feed_cache` and `read_history` data that phase 2 collects, and add no AI cost.
4. **In parallel (no code):** Build one "Once the Dust Settles" issue by hand, and send it to 15 to 20 engineers before you automate anything.

## Ideas we rejected

- **A public feed with likes and comments.** It breaks our promise of calm reading.
- **Reading streaks or unread badges.** They cause the guilt that makes readers quit.
- **Saving every link automatically.** It recreates the pile of forgotten links that people already dislike.
- **Dashboards for the AI filter.** Scores, weights, and confidence meters clutter a calm page.
