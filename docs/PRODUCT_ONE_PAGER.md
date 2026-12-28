# Broadsheet product one-pager

**Status:** Internal strategy draft
**Audience:** Core team, advisors, and platform partners

This page says what Broadsheet is for, how we decide, and what we won't build.

## Goal

**Help busy people who love to read keep up with everything they follow, in the few minutes they have.**

Our promise to readers: **follow everything you care about, and spend time only on what matters.** Someone who goes from 50 sources to 100 should still catch up in about the same time.

We accept three constraints:

- We start from the emails, feeds, and links that people already follow. We don't publish news.
- We respect paywalls and link to the original source.
- We read the public article itself, not only what an assistant says about it.

## The problem

Founders, engineers, researchers, and analysts often follow 30 or more newsletters, blogs, and feeds. They enjoy reading, but they can't get through it all, and they worry about missing something important. Many of those sources cover the same few stories each day.

- **Inboxes and feed readers** keep every message and count what you haven't read. After a few days away, people face a backlog and give up.
- **Chat summaries** cover today and then forget it.

## Product principles

If a feature doesn't follow from one of these, we cut it.

| We choose | Over | What that means |
| --- | --- | --- |
| **Catch up on your own schedule** | Unread counts and streaks | Cover the time since your last visit, however long it was. Say so when little has changed. |
| **Work where you already read** | A separate reading app | Run inside the AI assistants that people already use. |
| **Deliver the first stories fast** | Everything at once | Show the most important story as soon as it's ready, and add the rest as they arrive. Never hold a finished story back to wait for another one. |
| **Say what we covered** | "You're all caught up" | Say what we checked, what failed, and what we left out. Call an issue complete only when it is. |
| **Point to the best originals** | Replacing the reading | Summaries help people choose. Send them to the original when it's worth their time. |
| **Cut the noise** | Showing everything | Merge repeat coverage into one story. Keep details hidden until you ask for them. |
| **Show the source** | Answers you can't check | Put papers, filings, and official posts above commentary. When sources disagree, give each figure and who reported it. Drop any number without a source. |
| **Remember the whole story** | Starting from zero every day | Skip what you've read, and link follow-up news into a timeline called a **Story Arc**. |

## Who it's for

We design for people who follow 30 or more sources and have a few minutes at a time.

| Need | Problem today | With Broadsheet |
| --- | --- | --- |
| **Catch up after time away** | Dozens of emails repeat the same few stories. | One short issue covers what changed. |
| **Check what happened** | Newsletters describe the same event differently and bury the original link. | The original source comes first, then where writers agree and disagree. |
| **Follow a story for weeks** | Each update explains the background again. | A Story Arc shows each step in order. |
| **Find something you read** | The number you need is somewhere in old email. | You ask in plain English and get the saved story and its link. |

## The product today

Each story opens in place:

1. **Summary:** a headline, a one-sentence summary, a "Why it matters" note, and the sources.
2. **Keep reading:** the full reporting, with key numbers and a quote when the sources have them.
3. **Go deeper:** original documents, later updates, and past steps in the Story Arc.

There are two ways to run it. You can move your history between them.

- **Hosted:** Connect Claude, ChatGPT, Gemini, or Muse, and sign in with Google. Your history follows you across devices.
- **Local:** Install the plugin for Antigravity, Claude Code, or Codex. Your history stays in a file on your computer.

## Why people try it and why they stay

People try Broadsheet for a short catch-up. That alone won't keep them, because every assistant will soon summarize the day's news.

They stay for memory. After a month, Broadsheet knows what you've read, what you've saved, and how each story developed. A new chat doesn't.

So memory comes before better daily summaries, and the page has to show it: what changed, where sources disagree, and what we left out.

## What we won't build

- **A social feed or trending tab.** No likes or comments.
- **A breaking-news ticker.**
- **Unread counts, badges, or streaks.**
- **A way around paywalls.**
- **A store for every link.** People save the stories they want to find later.
- **A dashboard for sources or saved stories.** People ask for changes in chat.

## Roadmap

| Phase | Status | What it covers |
| --- | --- | --- |
| **1. Clean catch-up** | Shipped | Merged stories, original sources first, clean links, and three levels of detail. |
| **2. Personal desk** ([#3](https://github.com/naheed/broadsheet/issues/3)) | Mostly shipped | **Shipped:** history across devices, catch-up since your last visit, saved-story search, and starter topic packs. **Next:** scheduled feed updates and merging repeats before they reach the assistant. |
| **Version 2.1: a catch-up you can trust** ([#204](https://github.com/naheed/broadsheet/issues/204)) | Next | An ending that says what was checked and left out, up to 100 saved feeds, shorter issues when you're short on time, what changed in a story you follow, and where sources differ. |
| **After 2.1** | Planned | One original worth reading in full, an issue made from saved stories, and sources that are always covered. |
| **3. Automatic Story Arcs** ([#4](https://github.com/naheed/broadsheet/issues/4)) | Planned | Today your assistant links updates while it writes an issue. Next, Broadsheet groups them in the background. |

We still need to [launch in ChatGPT and Gemini](https://github.com/naheed/broadsheet/issues/5). We submit version 2.1 to OpenAI. During its review, we plan to watch [five readers](https://github.com/naheed/broadsheet/issues/51) use it for two weeks.

## How we measure success

The main measure is whether readers can **move on without checking their sources**. We don't count any of these across readers yet. Until about 50 people read each week, we talk to readers instead of setting targets.

| Measure | What we look for |
| --- | --- |
| **Can move on** | Readers say that they didn't need to check their sources after an issue. We ask which ones they still checked, and why. |
| **Return visits** | The share of readers who come back within four weeks without an alert. |
| **Time to the first story** | The wait from asking for an issue to reading its first story, with a goal of 15 seconds. We also track the first 5 and the first 10. |
| **Time to catch up** | Most catch-ups take five minutes or less, even after a few days away. |
| **Wrong merges** | The share of merged stories that join two unrelated events. We start by checking 50 by hand. |
| **Noise removed** | The share of incoming items that we merge or skip. |
| **Use of sources** | How often readers open original sources compared with commentary. |
| **Use of memory** | The share of active readers who open a Story Arc or find a saved story within 30 days. |

## Risks

| Risk | Our response |
| --- | --- |
| **Assistants add free daily summaries.** | Focus on memory, Story Arcs, and comparing writers. |
| **The first issue is empty**, because a new reader hasn't connected any sources. | Offer five starter topic packs and a demo issue. |
| **We build for ourselves**, because almost nobody else has used it yet. | Watch five readers before we build past version 2.1. |
| **A number or claim is wrong**, and the reader stops trusting us. | Drop any number without a source, and link the source beside each story. |
