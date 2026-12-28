# Broadsheet product one-pager

**Status:** Internal strategy draft
**Audience:** Core team, advisors, and platform partners

This page says what Broadsheet is for, how we make decisions, and what we won't build. For the launch story, see the [product narrative](PRODUCT_NARRATIVE.md). For how it works, see the [contributor guide](../CONTRIBUTING.md).

## Goal

**Help people understand what changed in the topics they care about, fast enough to use it.**

We accept two constraints:

- We don't publish news. We start from the emails, feeds, and links that people already follow.
- We respect paywalls and link to the original source.
- We read the public article itself, not only what an assistant says about it.

## The problem

Founders, engineers, researchers, and analysts often follow 20 to 50 newsletters, blogs, and feeds. Many of those sources cover the same few stories each day.

- **Inboxes and feed readers** keep every message and count what you haven't read. After a few days away, people face a backlog and give up.
- **Chat summaries** cover today and then forget it.

## Product principles

Each principle is a choice between two reasonable options. If a feature doesn't follow from one of them, we cut it.

| We choose | Over | What that means |
| --- | --- | --- |
| **Catch up on your own schedule** | Unread counts and streaks | Cover the time since your last visit, however long it was. Say so when little has changed. |
| **Work where you already read** | A separate reading app | Run inside the AI assistants that people already use. |
| **Deliver the first stories fast** | Everything at once | Show the most important story as soon as it's ready, and add the rest as they arrive. Never hold a finished story back to wait for another one. |
| **Cut the noise** | Showing everything | Merge repeat coverage into one story. Keep details hidden until you ask for them. |
| **Show the source** | Answers you can't check | Put papers, filings, and official posts above commentary. Drop any number without a source. |
| **Remember the whole story** | Starting from zero every day | Skip what you've read, and link follow-up news into a timeline called a **Story Arc**. |

## Who it's for

We design for people who follow 20 to 50 sources. They come to Broadsheet for four needs:

| Need | Problem today | With Broadsheet |
| --- | --- | --- |
| **Catch up after time away** | Dozens of emails repeat the same few stories. | One short issue covers what changed. |
| **Check what happened** | Newsletters describe the same event differently and bury the original link. | The original source comes first, then where writers agree and disagree. |
| **Follow a story for weeks** | Each update explains the background again. | A Story Arc shows each step in order. |
| **Find something you read** | The number you need is somewhere in old email. | You ask in plain English and get the saved story and its link. |

## The product today

**One issue.** Each story opens in place, so you never read the same thing twice:

1. **Summary:** a headline, a one-sentence summary, a "Why it matters" note, and the sources.
2. **Keep reading:** the full reporting, with key numbers and a quote when the sources have them.
3. **Go deeper:** original documents, later updates, and past steps in the Story Arc. Broadsheet prepares this for the top one or two stories. For the others, it runs when you ask and can take up to a minute.

**Two ways to run it.** Both remember what you've read, and you can move your history between them.

- **Hosted:** Connect ChatGPT, Claude, Gemini, or Muse, and sign in with Google. Your history follows you across devices.
- **Local:** Install the plugin for Antigravity, Claude Code, or Codex. Your history stays in a file on your computer.

## Why people try it and why they stay

People try Broadsheet for a short catch-up. That alone won't keep them, because every assistant will soon summarize the day's news.

They stay for memory. After a month, Broadsheet knows what you've read, what you've saved, and how each story developed. A new chat doesn't.

When we decide what to build, memory comes before better daily summaries.

## What we won't build

- **A social feed or trending tab.** No likes or comments.
- **A breaking-news ticker.**
- **Unread counts, badges, or streaks.**
- **A way around paywalls.**
- **A store for every link.** People save the stories they want to find later.

## Roadmap

| Phase | Status | What it covers |
| --- | --- | --- |
| **1. Clean catch-up** | Shipped | Merged stories, original sources first, clean links, and three levels of detail. |
| **2. Personal desk** ([#3](https://github.com/naheed/broadsheet/issues/3)) | Mostly shipped | **Shipped:** history across devices, catch-up since your last visit, saved-story search, and starter topic packs. **Next:** scheduled feed updates and merging repeats before they reach the assistant. |
| **3. Automatic Story Arcs** ([#4](https://github.com/naheed/broadsheet/issues/4)) | Planned | Today your assistant links updates while it writes an issue. Next, Broadsheet groups them in the background. |

We still need to [launch in ChatGPT and Gemini](https://github.com/naheed/broadsheet/issues/5).

## How we measure success

| Measure | What we look for |
| --- | --- |
| **Time to the first story** | The wait from asking for an issue to reading its first story. We also track the first 5 and the first 10. |
| **Time to catch up** | Most catch-ups take three to five minutes, even after a few days away. |
| **Return visits** | The share of readers who come back within 7 days without an alert. |
| **Noise removed** | The share of incoming items that we merge or skip. |
| **Use of sources** | How often readers open original sources compared with commentary. |
| **Use of memory** | The share of active readers who open a Story Arc or find a saved story within 30 days. |

## Risks

| Risk | Our response |
| --- | --- |
| **Assistants add free daily summaries.** | Focus on memory, Story Arcs, and comparing writers. |
| **The first issue is empty**, because a new reader hasn't connected any sources. | Offer five starter topic packs and a demo issue. |
| **A number or claim is wrong**, and the reader stops trusting us. | Drop any number without a source, and link the source beside each story. |
