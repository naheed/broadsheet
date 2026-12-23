# Broadsheet Writing Principles

These rules govern every product doc, strategy memo, launch note, README, and skill guide for Broadsheet. Read them before drafting. Apply them ruthlessly during editing.

---

## 1. No AI Slop

If a sentence could sit unchanged inside a pitch deck for any startup on earth, cut it.

### Hard Bans
Never use these words or openings in product docs:

| Banned Word / Phrase | Why It Fails | What to Do Instead |
| :--- | :--- | :--- |
| `in today's fast-paced world`, `ever-evolving`, `landscape` | Throat-clearing filler. | Start with the specific morning moment or failure. |
| `game-changing`, `revolutionize`, `transformative`, `cutting-edge` | Empty hype that weakens credibility. | State what changed in plain numbers or behavior. |
| `seamless`, `frictionless`, `effortless`, `streamline` | Hides how the experience actually works. | Name the removed step (e.g., "skip 12 duplicate emails"). |
| `unlock`, `empower`, `leverage`, `supercharge`, `elevate` | Corporate verbs with no physical meaning. | Use concrete verbs: read, skip, save, find, check, sort. |
| `delve`, `tapestry`, `holistic`, `nuanced`, `realm`, `foster` | Model-default filler vocabulary. | Say the exact thing directly. |
| `robust`, `comprehensive`, `synergy`, `paradigm`, `next-level` | Tells the reader nothing testable. | Give the specific bound, count, or constraint. |

### Before / After Rewrites

- **Bad:** *"In today's fast-paced information landscape, Broadsheet empowers knowledge workers to seamlessly unlock signal from noise."*
- **Good:** *"Most days, heavy readers open 25 newsletters that all cover the same five stories. Broadsheet merges the repeats into one three-minute catch-up."*

- **Bad:** *"Broadsheet leverages a holistic approach to reading that fosters deeper engagement."*
- **Good:** *"Broadsheet hides what you already saw, connects updates into ongoing story timelines, and keeps the original source link beside every claim."*

---

## 2. Plain English (The Middle-School Test)

We are building a consumer product. Our thinking underneath can be deep and layered, but every sentence people read must be simple enough for a 12-year-old to understand on the first read.

If a reader has to stop and ask *"what does that phrase mean?"*, rewrite it. Avoid consulting jargon, product-manager buzzwords, and clever punch words.

### Jargon -> Plain English

| Never Use (Jargon / Punch Words) | Use This Instead (Plain English) |
| :--- | :--- |
| `lean-in` / `Catch Up on Lean-In` | `Catch up on your own schedule` / `Catch up whenever you check in` / `Catch up after missing a few days` |
| `MECE` | `No duplicate stories` / `Four clear ways people use Broadsheet` |
| `amnesiac snapshots` | `Starting from zero every day` / `Forgetting what you read yesterday` |
| `opaque synthesis` | `Black-box summaries` / `Answers without sources` |
| `provenance` | `Where a fact came from` / `Original sources` |
| `triangulate` / `triangulation` | `Compare what different writers say` / `Check what really happened` |
| `progressive disclosure` | `Hide extra details until you click` |
| `comprehension modes` / `cognitive jobs` | `Three reading modes` / `Three ways to read` |
| `longitudinal` | `Over weeks and months` |
| `zeitgeist` / `commoditization` | `Today's headlines` / `Basic daily summaries will soon be built into every app` |
| `anti-repetition guardrails` | `No repeating the same point twice` |
| `dispatches` *(in consumer copy)* | `Stories` / `Saved stories` |
| `wedge` / `moat` *(in consumer copy)* | `Why people try it on day one` / `Why they stay after a month` |

---

## 3. Writing for Humans vs. Writing for Agents

**Core rule: Plain English for ideas, exact contracts for behavior.**

| Audience | Files | Writing Standard |
| :--- | :--- | :--- |
| **Humans (Story & Strategy)** | `README.md`, `PRODUCT_ONE_PAGER.md`, `PRODUCT_NARRATIVE.md`, store listings | Passes the middle-school test. Everyday words, short sentences, zero jargon or consulting terms. |
| **Agents & Builders (Execution)** | `SKILL.md`, `aggregation-guide.md`, `mcp_server.py`, technical specs | Still plain English—zero buzzwords—plus four hard rules so an agent never has to guess. |

### Four Rules for Agent Instructions (Still Readable by Humans)

1. **State exact triggers:** Say *"If Gmail is not connected, offer RSS or pasted text"* — never *"handle gracefully when needed."*
2. **Keep hard bounds and exact names:** Keep exact limits (`≤ 45 words`, `3–6 stories`, `24h–14d`), exact command and field names (`catchup-window`, `last_seen_at`), and exact tags (`Primary | Paper | Reporting | Analysis`).
3. **Write explicit "Never" rules:** Tell the agent what not to do (*"Never invent a number"*, *"Never edit Gmail labels without asking first"*, *"Never repeat TL;DR facts in More Details"*).
4. **Use technical terms only when they name a real spec:** Terms like `OAuth 2.1`, `SSRF`, `ISO-8601`, and `RSS/Atom` are fine when they refer to a real standard. When a behavior matters (like idempotency), state the plain-English effect (*"safe to run twice without duplicates"*). Never use prestige jargon (`MECE`, `zeitgeist`, `lean-in`).

---

## 4. Outcomes vs. Constraints vs. Real Product Principles

Platitudes like *"make reading easy"* or *"be trustworthy"* cannot settle a product debate. Nobody argues for the opposite.

Keep three concepts strictly separate:

| Layer | Definition | Broadsheet Test |
| :--- | :--- | :--- |
| **User Outcome (Goal)** | The result the user actually hires us for. | *Understand what actually changed in the topics you care about—fast enough to use it.* (Understanding, not just "easy reading.") |
| **Constraints** | Real-world boundaries we accept as given. | Start from sources and assistants people already use (email, feeds, existing assistants). Respect publisher paywalls and original links. |
| **Product Principles (`X over Y`)** | Clear tie-breakers where a real competitor would choose `Y`. | **Test:** If you cannot name a real product that picks the other side, it is not a principle. |

### Rule: Trace Every Proposal to a Principle
Every proposed feature, mode, count, or launch claim must trace back to one of our product principles. **If a proposal does not serve a principle, cut it—or give it a real principle before keeping it.**

---

## 5. Separate Strategy, Narrative, and Engineering Docs

Mixing business bets, launch copy, and database design into one document makes every audience distrust it. Keep three tracks strictly separate:

| Document Type | Audience | Answers | Never Contains |
| :--- | :--- | :--- | :--- |
| **Product One-Pager** *(Internal Strategy)* | Founders, collaborators, partners | What outcome, constraints, and `X over Y` principles guide us? What keeps people coming back? What are we refusing to build? | Press quotes, architecture diagrams, protocol names, database designs, tool names. |
| **Product Narrative** *(External, Launch Story)* | Readers, reviewers, press, platform teams | What changes for a real person? How does every claim trace back to a principle? What do readers and publishers ask? | Internal OKRs, roadmap quarters, backend stacks, security acronyms, implementation tradeoffs. |
| **Technical Design Doc** *(Engineering)* | Builders and security reviewers | How is it built, secured, scaled, tested, and versioned? | Marketing prose, slogans, speculative testimonials. |

---

## 6. Write Clear Use Cases for Heavy Readers

Design for heavy readers (20 to 50 sources, real stakes), not edge-case light users. Every set of use cases should be **distinct and complete**—no overlapping jobs disguised as separate stories.

**Format:** `[Who] + [When / Trigger] + [Current Problem] -> [Result with Broadsheet]`

Rules:
- Each job covers its own clear need (time span, depth, following a topic over weeks, or finding something later).
- Quantify the problem (number of emails, days away, weeks since reading).
- Show the visible result without explaining backend code.

---

## 7. Editing Checklist

Before marking any product doc ready to share, run seven checks:

1. **Passes the middle-school test:** Would a 12-year-old understand every sentence on the first read without looking up a word?
2. **Active voice:** The subject does the verb. Cut "is designed to be used by" and "can be enabled to".
3. **Short paragraphs:** Two to four lines maximum. One idea per paragraph.
4. **Specifics over adjectives:** Replace "fast" with "under three minutes" and "many" with "20 to 50".
5. **No arbitrary counts:** Never brag about a number ("5 styles") unless a principle explains that exact count.
6. **Explicit non-goals:** Every strategy doc must state what the product refuses to become.
7. **Read aloud without wincing:** If a sentence sounds like a keynote teleprompter, rewrite it as you would say it across a coffee table.
