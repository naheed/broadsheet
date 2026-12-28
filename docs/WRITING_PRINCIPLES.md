# Broadsheet writing principles

Use this guide to write and edit Broadsheet's docs, store listings, and skill instructions. It adapts the [Google developer documentation style guide](https://developers.google.com/style/highlights) to this project. When this guide doesn't answer a question, follow Google's.

## Start with the reader's task

Before you write, finish this sentence: "After reading this page, the reader can ___." If a section doesn't help with that, move it or cut it.

- **Lead with the result.** Say what the page or section helps the reader do. Put background after it, or link to it.
- **Get the reader to a working result early.** Put the shortest complete example before the options.
- **Cover one job per page.** Setup steps, reference tables, and product strategy belong on separate pages that link to each other.
- **Explain a term the first time you use it.** For example: "A Story Arc links related updates over weeks."

## Write plainly

People read these docs quickly, and many don't have English as a first language. Use short sentences and common words. Product pages should make sense to a 12-year-old on the first read.

| Guideline | Instead of | Write |
| --- | --- | --- |
| Address the reader as "you" | Users can configure their profile | You can set up a profile |
| Use the active voice | The issue is rendered by the CLI | The CLI renders the issue |
| Use the present tense | The server will return an error | The server returns an error |
| Put the condition first | Run `init-profile` if you want a custom title | To set a custom title, run `init-profile` |
| Give the number | Fast catch-ups | Catch-ups of three to five minutes |
| State the action | Handle missing Gmail gracefully | If Gmail isn't connected, offer RSS |

Keep each paragraph to one idea. If a sentence needs two dashes or a pair of parentheses to hold together, split it.

## Cut filler and hype

If a sentence could appear unchanged in another company's pitch deck, cut it.

| Avoid | Do this instead |
| --- | --- |
| `game-changing`, `revolutionize`, `transformative`, `cutting-edge`, `next-level` | Say what changed. |
| `seamless`, `frictionless`, `effortless`, `streamline` | Name the step that you removed. |
| `unlock`, `empower`, `leverage`, `supercharge`, `elevate` | Use a concrete verb: read, skip, save, find, check. |
| `robust`, `comprehensive`, `holistic`, `synergy`, `paradigm` | Give the limit, the count, or the behavior. |
| `delve`, `tapestry`, `nuanced`, `realm`, `foster`, `landscape`, `ever-evolving` | Say the exact thing. |
| `simply`, `just`, `easily`, `instantly` | Delete the word. |
| `100%`, `zero`, `strictly`, `fully` used for emphasis | Delete the word, unless it is a tested fact. |

For example:

> **Before:** In today's fast-paced information landscape, Broadsheet empowers knowledge workers to seamlessly unlock signal from noise.
>
> **After:** Heavy readers often open 25 newsletters that cover the same five stories. Broadsheet merges the repeats into one short issue.

## Replace jargon

| Avoid | Write |
| --- | --- |
| `lean-in`, `Catch Up on Lean-In` | Catch up on your own schedule |
| `MECE` | No duplicate stories |
| `amnesiac snapshots` | Starting from zero every day |
| `opaque synthesis` | Answers without sources |
| `provenance` | Where a fact came from |
| `triangulate` | Compare what different writers say |
| `progressive disclosure` | Hide details until you select them |
| `comprehension modes`, `cognitive jobs` | Reading modes |
| `longitudinal` | Over weeks and months |
| `zeitgeist` | Today's headlines |
| `commoditization` | Daily summaries will soon be built into every app |
| `anti-repetition guardrails` | Rules against repeating a point |
| `dispatches` (for readers) | Stories |
| `wedge`, `moat` (for readers) | Why people try it, why they stay |

Keep a technical term when it names a real standard or control, such as `OAuth 2.1`, `SSRF`, or `RSS`. Spell out an abbreviation the first time you use it on a page.

## Make true, testable claims

A wrong claim costs more trust than a missing one.

- **Check each claim against the code.** Confirm limits, defaults, file paths, and network behavior before you publish them.
- **Run every command.** Copy it from the page into a clean shell. If you can't run it, tell the reviewer.
- **Say who does the work.** Your assistant checks numbers and merges stories. The Python scripts don't.
- **State limits next to the feature.** If something doesn't work on the hosted server, say so where the reader chooses the hosted server.
- **Describe what exists today.** Keep plans in the one-pager, the backlog, or GitHub issues.
- **Never invent a quote, a number, or a customer.**

## Format for scanning

- **Headings:** Use sentence case. Start task headings with a verb ("Deploy the server") and reference headings with a noun ("Environment variables"). Don't number headings.
- **Lists:** Use numbered lists for steps that happen in order, and bullets for everything else. Start each step with a verb.
- **Tables:** Use a table to compare items that share attributes. Keep each cell to a sentence or two.
- **Code:** Use code font for commands, file names, fields, and values. Say what the reader sees when a command works.
- **Bold:** Use bold for UI labels and for the first words of a list item. Don't bold whole sentences.
- **Links:** Use link text that names the destination, never "here" or "this page".
- **Images:** Write alt text that says what the image shows.
- **Dates:** Write the month as a word, such as December 22, 2026.

## Write for people and for agents

| Audience | Files | Standard |
| --- | --- | --- |
| Readers | `README.md`, setup and personalization guides, store listings | Everyday words and short steps. |
| Developers | `CONTRIBUTING.md`, `SECURITY.md`, `DEPLOYMENT.md`, `schema.md` | Plain sentences with exact names, limits, and defaults. |
| AI agents | `SKILL.md`, `aggregation-guide.md`, tool descriptions | Plain sentences that leave nothing to guess. |

When you write instructions for an agent:

1. **State the trigger.** Write "If Gmail isn't connected, offer RSS or pasted text."
2. **Keep exact names and limits.** Write `catchup-window`, `last_seen_at`, "25 words or fewer", and "up to 6 stories".
3. **Say what the agent must never do.** Write "Never invent a number" or "Never change Gmail labels without asking first."
4. **State the effect of a behavior.** Write "Safe to run twice without creating duplicates."

Treat an edit to agent instructions as a change in behavior. Test it before you merge it.

## Keep product documents separate

Business decisions, launch copy, and system design have different readers. Keep them in separate documents.

| Document | Reader | Answers | Leave out |
| --- | --- | --- | --- |
| Product one-pager | Team, advisors, partners | What are we trying to achieve, how do we decide, and what won't we build? | Press quotes, architecture, protocol names |
| Product narrative | Readers, press, reviewers | What changes for a real person? | Roadmap dates, internal goals, implementation details |
| Technical docs | Developers and security reviewers | How does it work, and what are its limits? | Slogans and testimonials |

### Goals, constraints, and principles

Product documents use three terms. Don't mix them.

- **Goal:** The result that people want. Ours is to understand what changed in the topics you care about, fast enough to use it.
- **Constraint:** A limit that we accept, such as respecting publisher paywalls.
- **Principle:** A choice between two reasonable options, written as "X over Y". If no real product chooses Y, it isn't a principle.

Every proposed feature must follow from a principle in the [product one-pager](PRODUCT_ONE_PAGER.md). If it doesn't, cut it.

### Use cases

Write use cases for people who follow 20 to 50 sources. Say who the person is, what triggers the need, what goes wrong today, and what they get from Broadsheet. Each use case must cover a different need.

## Edit before you publish

Read the page aloud once, then check each item:

- [ ] The first two sentences say what the page is for.
- [ ] Every command runs, and every link works.
- [ ] Every limit and default matches the code.
- [ ] Each sentence has a clear subject that does the action.
- [ ] No sentence repeats another one on the page.
- [ ] Headings make sense when you read them on their own.
- [ ] Counts such as "three modes" matter to the reader.
- [ ] Strategy documents say what we won't build.
