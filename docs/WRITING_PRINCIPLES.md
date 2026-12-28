# Broadsheet writing principles

Use this guide for Broadsheet's docs, store listings, and skill instructions. For anything it doesn't cover, follow the [Google developer documentation style guide](https://developers.google.com/style/highlights).

## Keep it short

- **Write only what helps the reader finish the task.** Cut everything else.
- **Cover only what we support.** Leave out apps and services that don't work with Broadsheet.
- **Don't justify choices to the reader.**
- **Give each platform its own page.** Never mix steps for different apps.
- **Say each thing once,** and link to it from other pages.

## Start with the task

- Say what the page helps the reader do in the first two sentences.
- Put the shortest working example before the options.
- Explain a term the first time you use it.

## Write plainly

Use short sentences and common words. A 12-year-old should understand a product page on the first read.

| Guideline | Instead of | Write |
| --- | --- | --- |
| Address the reader as "you" | Users can configure their profile | You can set up a profile |
| Use the active voice | The issue is rendered by the CLI | The CLI renders the issue |
| Use the present tense | The server will return an error | The server returns an error |
| Put the condition first | Run `init-profile` if you want a custom title | To set a custom title, run `init-profile` |
| Give the number | Fast catch-ups | Catch-ups of three to five minutes |
| State the action | Handle missing Gmail gracefully | If Gmail isn't connected, offer RSS |

If a sentence needs two dashes or a pair of parentheses to hold together, split it.

## Cut filler and hype

| Avoid | Do this instead |
| --- | --- |
| `game-changing`, `revolutionize`, `transformative`, `cutting-edge`, `next-level` | Say what changed. |
| `seamless`, `frictionless`, `effortless`, `streamline` | Name the step that you removed. |
| `unlock`, `empower`, `leverage`, `supercharge`, `elevate` | Use a concrete verb: read, skip, save, find, check. |
| `robust`, `comprehensive`, `holistic`, `synergy`, `paradigm` | Give the limit, the count, or the behavior. |
| `delve`, `tapestry`, `nuanced`, `realm`, `foster`, `landscape`, `ever-evolving` | Say the exact thing. |
| `simply`, `just`, `easily`, `instantly` | Delete the word. |
| `100%`, `zero`, `strictly`, `fully` used for emphasis | Delete the word, unless it is a tested fact. |

## Replace jargon

| Avoid | Write |
| --- | --- |
| `lean-in` | Catch up on your own schedule |
| `MECE` | No duplicate stories |
| `provenance` | Where a fact came from |
| `triangulate` | Compare what different writers say |
| `progressive disclosure` | Hide details until you select them |
| `comprehension modes`, `cognitive jobs` | Reading modes |
| `longitudinal` | Over weeks and months |
| `dispatches` (for readers) | Stories |
| `wedge`, `moat` (for readers) | Why people try it, why they stay |

Keep a technical term when it names a real standard or control, such as `OAuth 2.1`, `SSRF`, or `RSS`.

## Make true claims

- **Check each claim against the code,** including limits, defaults, and file paths.
- **Run every command.** If you can't run one, tell the reviewer.
- **Say who does the work.** Your assistant checks numbers and merges stories. The Python scripts don't.
- **Put a limit next to the feature it affects.**
- **Describe what exists today.** Plans belong in the one-pager, the backlog, or GitHub issues.
- **Say what we keep.** Write "We keep the content you share with us to serve you", then list it. Don't lead with what we don't keep.
- **Never invent a quote, a number, or a customer.**

## Format for scanning

- **Headings:** Use sentence case. Start a task heading with a verb.
- **Lists:** Use numbers for steps, and bullets for everything else.
- **Tables:** Compare items that share attributes. Keep each cell to a sentence or two.
- **Code:** Use code font for commands, file names, fields, and values.
- **Bold:** Use it for UI labels and the first words of a list item.
- **Links:** Name the destination, never "here" or "this page".
- **Images:** Write alt text that says what the image shows.
- **Dates:** Write the month as a word, such as December 22, 2026.

## Write for agents

`SKILL.md`, `aggregation-guide.md`, and tool descriptions are instructions that an assistant follows.

1. **State the trigger.** Write "If Gmail isn't connected, offer RSS or pasted text."
2. **Keep exact names and limits,** such as `last_seen_at` and "up to 100 feeds".
3. **Say what the agent must never do.** Write "Never invent a number."
4. **State the effect.** Write "Safe to run twice without creating duplicates."

An edit to these instructions changes how Broadsheet behaves. Test it before you merge it.

## Keep product documents separate

| Document | Answers | Leave out |
| --- | --- | --- |
| Product one-pager | What are we trying to achieve, how do we decide, and what won't we build? | Press quotes, architecture, protocol names |
| Product narrative | What changes for a real person? | Roadmap dates, internal goals, implementation details |
| Technical docs | How does it work, and what are its limits? | Slogans and testimonials |

Use these terms exactly:

- **Goal:** The result that people want.
- **Constraint:** A limit that we accept, such as respecting paywalls.
- **Principle:** A choice between two reasonable options, written as "X over Y". Every feature must follow from a principle in the [product one-pager](PRODUCT_ONE_PAGER.md).
- **Use case:** Who the person is, what triggers the need, what goes wrong today, and what they get from Broadsheet.

## Before you publish

- [ ] Every command runs, and every link works.
- [ ] Every limit and default matches the code.
- [ ] No sentence repeats another.
- [ ] Headings make sense on their own.
