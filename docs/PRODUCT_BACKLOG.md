# Broadsheet idea backlog

**Status:** Draft. These ideas aren't on the roadmap, except topic packs, which have shipped.

This page lists what heavy readers say they need, our ideas for them, and a small test for each idea. We build an idea only after a one- to two-week test shows that readers want it. [#51](https://github.com/naheed/broadsheet/issues/51) tracks the tests.

## What heavy readers say

We read threads from 2024 to 2026 on Hacker News and in six Reddit communities: `r/digitalminimalism`, `r/productivity`, `r/getdisciplined`, `r/PKMS`, `r/ObsidianMD`, and `r/ExperiencedDevs`. Five patterns came up.

1. **People miss having an ending.** A top comment on [r/digitalminimalism](https://www.reddit.com/r/digitalminimalism/comments/1pd4uuw/does_anyone_else_struggle_w_information_overload/) said: *"Buy a newspaper. It has a beginning, a middle and an end, and once you've finished reading it, that's your news done for the day."* Inboxes and feeds never end, so [readers quit](https://www.reddit.com/r/productivity/comments/1qbe5tv/im_officially_giving_up_on_newsletters_my_inbox/).

2. **Saved links are rarely opened again.** Readers call this the ["Collector's Fallacy"](https://www.reddit.com/r/PKMS/comments/smsdo3/how_do_you_deal_with_collectors_fallacy_and/). Some say that saving works only when you can [search later by meaning and topic](https://www.reddit.com/r/getdisciplined/comments/1tghhu7/how_do_you_personally_deal_with_information/), not only by folder or exact keyword.

3. **Sorting notes feels like unpaid homework.** Heavy readers burn out on keeping tags and folders tidy in apps like Obsidian and Readwise. Some now [build their own MCP servers](https://www.reddit.com/r/PKMS/comments/1rqv62k/i_spent_years_trying_to_build_a_second_brain_with/) so that their assistant remembers articles for them.

4. **Busy engineers read when they need to.** Senior engineers say that [most daily tech news stops mattering within weeks](https://www.reddit.com/r/ExperiencedDevs/comments/1hr7iee/how_do_you_keep_yourself_updated_without_being/). Others say that newsletters take [nearly a full workday each week](https://news.ycombinator.com/item?id=45003126). They wait, and learn when a task calls for it.

5. **People distrust AI filters that they can't check.** One [Hacker News reader](https://news.ycombinator.com/item?id=41329776) wrote: *"The only person I trust to decide what is important for me to see is myself."* Other threads describe AI news tools that [get facts wrong, invent links](https://news.ycombinator.com/item?id=45427248), and [take clicks from the original writers](https://news.ycombinator.com/item?id=45668990).

## Three ideas in detail

### Ask your unread archive

**What people do:** They skip reading for three weeks. Then they have a decision to make, and they want to know what the writers they trust said about it.

**The idea:** Broadsheet indexes facts, numbers, and original links from the writers you follow, including emails you never opened. You ask your assistant, "What did the writers I trust say about X in the last 90 days?" Broadsheet builds a short issue with sources.

### The 14-day hype filter

**What people do:** Experienced engineers say that most tech news stops mattering within weeks.

**The idea:** Wait 14 days, then publish an issue called "Once the Dust Settles". By then, launches that nobody follows up on have dropped out. The rest have hands-on reviews, test results, and bug reports.

A story earns a place if at least one of these is true:

- Two or more independent writers follow up on it.
- Hands-on evidence appears, such as test scores, code, filings, or reports from production use.
- The original claim changes or reverses.

Each story compares the day 1 claim with what was true on day 14, with links to the evidence. A footer says how many launches were left out.

### A "What we left out" footer

**What people say:** They don't trust AI filters that they can't check.

**The idea:** Show what was left out, in small print.

- **By default**, show one muted line in the footer: "Built from 28 items · 9 repeats merged · 6 promos skipped · View skipped".
- **When a reader selects "View skipped"**, open a plain list of the skipped titles.
- **Never show** scores, ranking rules, weights, or confidence levels.

## How we score ideas

Each idea gets 1 to 5 points for each factor, for a maximum of 25.

| Factor | Question | 1 point | 5 points |
| --- | --- | --- | --- |
| **Real pain** | Do heavy readers complain about this now? | It would be nice to have | People quit apps or build workarounds |
| **Principle fit** | Does it follow our [product principles](PRODUCT_ONE_PAGER.md#product-principles)? | It needs alerts, guilt, or AI that people can't check | It causes no guilt, shows sources, and works where people read |
| **Compounding value** | Does it get better after 30 to 90 days? | Day 100 is the same as day 1 | A new chat can't copy it |
| **Growth pull** | Does it bring in readers or fix an empty first issue? | It helps only current heavy users | People share it at work, or it fixes first-day setup |
| **Speed to test** | Can we test it in one to two weeks? | It needs months of backend work | It needs a small change or a manual run |

## Ranked ideas

Scores are in this order: real pain, principle fit, compounding value, growth pull, speed to test.

| Rank | Idea | Type | Scores | Total | First test (1 to 2 weeks) | Continue if |
| :-: | --- | --- | :-: | :-: | --- | --- |
| **1** | **Ask your unread archive** | Intelligence | 5, 5, 5, 3, 4 | **22** | Run it locally on 10 heavy readers' last 60 days of feeds and emails, with 3 real work questions. | At least 6 of 10 paste a number or original link into a work document or message. |
| **2** | **"What we left out" footer** | Trust | 5, 5, 3, 3, 5 | **21** | Add the footer line and the list of skipped titles to a few issues. Test with 5 to 10 skeptical readers. | Readers stop opening the original newsletters to check what was skipped. |
| **3** | **Share a story or Story Arc** | Growth | 4, 5, 3, 5, 4 | **21** | Add a "Copy clean brief" button that copies the summary, checked numbers, original links, and a short credit line. | At least 20% of active readers share a brief within 14 days, and coworkers open the links. |
| **4** | **Source signal report** (who breaks news and who repeats it) | Intelligence | 4, 5, 5, 3, 4 | **21** | Run a Python script over 30 days of links and story groups for 5 readers. No AI model is needed. | At least 3 of 5 readers mute or drop a source after they read the report. |
| **5** | **Topic packs** (starter lists of feeds) | Growth | 4, 4, 3, 5, 4 | **20** | **Shipped:** five packs ([#91](https://github.com/naheed/broadsheet/pull/91), [#93](https://github.com/naheed/broadsheet/pull/93)). Still to do: compare them with adding feeds by hand. | Packs bring at least twice as many first-time readers to a finished issue. |
| **6** | **The 14-day hype filter** | Intelligence | 4, 5, 5, 4, 2 | **20** | Build one issue by hand from the past 30 days with `cli.py`, and send it to 15 to 20 senior engineers. | At least 50% ask for the next issue or forward it to a teammate. |
| **7** | **Who changed their mind** (reversals and promises) | Intelligence | 4, 5, 5, 3, 2 | **19** | Wait for the automatic Story Arcs in phase 3. Until then, collect 5 real reversals by hand to test interest. | Readers rate reversals higher than daily updates in blind tests. |
| **8** | **A "Read me calmly" link for publishers** | Growth | 3, 5, 2, 4, 2 | **16** | Ask 10 newsletter writers to link to Broadsheet for readers who feel overloaded. | At least 2 writers agree to test it in a welcome email or footer. |

## What we test next

This order is approved.

1. **"What we left out" footer:** Add it to a few issues, and share them with 5 to 10 skeptical readers.
2. **Ask your unread archive:** Run a small local script over 60 days of real newsletters and feeds, with real work questions.
3. **Share a story, and the source signal report:** Build both alongside phase 2 ([#3](https://github.com/naheed/broadsheet/issues/3)). Neither needs an AI model.
4. **The 14-day hype filter:** Build one issue by hand, and send it to 15 to 20 engineers. This can run at the same time as the others.

## Ideas we rejected

- **A public feed with likes and comments.** People come to Broadsheet to finish reading, not to scroll.
- **Reading streaks or unread badges.** They cause the guilt that makes readers quit.
- **Saving every link automatically.** People already have piles of links that they never open.
- **Dashboards for the AI filter.** They add clutter and don't show what was skipped.
