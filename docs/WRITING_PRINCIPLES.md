# Broadsheet Writing Principles

These rules govern every product doc, strategy memo, and launch note for Broadsheet. Read them before drafting. Apply them ruthlessly during editing.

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
| `unlock`, `empower`, `leverage`, `supercharge`, `elevate` | Corporate verbs with no physical meaning. | Use concrete verbs: read, skip, save, find, verify, sort. |
| `delve`, `tapestry`, `holistic`, `nuanced`, `realm`, `foster` | Model-default filler vocabulary. | Say the exact thing directly. |
| `robust`, `comprehensive`, `synergy`, `paradigm`, `next-level` | Tells the reader nothing testable. | Give the specific bound, count, or constraint. |

### Before / After Rewrites

- **Bad:** *"In today's fast-paced information landscape, Broadsheet empowers knowledge workers to seamlessly unlock signal from noise."*
- **Good:** *"Most days, heavy readers open 25 newsletters that all cover the same five stories. Broadsheet merges the overlap into one three-minute catch-up."*

- **Bad:** *"Broadsheet leverages a holistic approach to reading that fosters deeper engagement."*
- **Good:** *"Broadsheet hides what you already saw, connects updates into ongoing story arcs, and keeps the original source link beside every claim."*

---

## 2. Outcomes vs. Constraints vs. Real Product Principles

Platitudes like *"make reading easy"* or *"be trustworthy"* cannot settle a product debate. Nobody argues for the opposite.

Keep three concepts strictly separate:

| Layer | Definition | Broadsheet Test |
| :--- | :--- | :--- |
| **User Outcome (Goal)** | The result the user actually hires us for. | *Understand what actually changed in the domains you care about—fast enough to act on it.* (Comprehension, not "easy reading.") |
| **Constraints** | Real-world boundaries we accept as given. | Start from sources and assistants people already use (email, feeds, existing assistants). Respect publisher paywalls and canonical links. |
| **Product Principles (`X over Y`)** | Falsifiable tie-breakers where a reasonable competitor would choose `Y`. | **Test:** If you cannot name a real product that picks the other side, it is not a principle. |

### Rule: Trace Every Proposal to a Principle
Every proposed feature, mode, count, or launch claim must trace directly to one of our product principles. **If a proposal does not serve a principle, cut it as junk—or earn it a real principle before keeping it.**

---

## 3. Separate Strategy, Narrative, and Implementation

Mixing business bets, press copy, and database design into one document makes every audience distrust it. Keep three tracks strictly separate:

| Document Type | Audience | Answers | Never Contains |
| :--- | :--- | :--- | :--- |
| **Product 1-Pager** *(Internal Strategy)* | Founders, collaborators, partners | What outcome, constraints, and `X over Y` principles govern us? Which bets build a moat? What are we refusing to build? | Press quotes, architecture diagrams, protocol names, database designs, tool names. |
| **Product Narrative** *(External, PR-Centric)* | Readers, reviewers, press, platform teams | What changes for a real person? How does every claim map back to a principle? What do readers and publishers ask? | Internal OKRs, roadmap quarters, backend stacks, security acronyms, implementation tradeoffs. |
| **Technical Design Doc** *(Engineering)* | Builders and security reviewers | How is it built, secured, scaled, tested, and versioned? | Marketing prose, positioning slogans, speculative testimonials. |

---

## 4. Write MECE Use Cases for Heavy Users

Design for heavy readers (20 to 50 sources, real stakes), not edge-case light users. Every use case set must be **mutually exclusive and collectively exhaustive (MECE)**—zero overlapping jobs disguised as separate stories.

**Format:** `[Who] + [When / Trigger] + [Current Friction] → [Outcome with Broadsheet]`

Rules:
- Each job occupies its own distinct axis (time horizon, depth, continuity, or retrieval).
- Quantify the friction (number of emails, days away, weeks since reading).
- Show the visible outcome without explaining backend plumbing.

---

## 5. Editorial Crispness Checklist

Before marking any product doc ready to share, run six checks:

1. **Active voice:** Subject performs the verb. Cut "is designed to be used by" and "can be enabled to".
2. **Short paragraphs:** Two to four lines maximum. One idea per paragraph.
3. **Specifics over adjectives:** Replace "fast" with "under three minutes" and "many" with "20 to 50".
4. **No arbitrary counts:** Never brag about a number ("5 styles") unless a principle justifies that exact count.
5. **Explicit non-goals:** Every strategy doc must state what the product refuses to become.
6. **Read aloud without wincing:** If a sentence sounds like a keynote teleprompter, rewrite it as you would explain it across a coffee table.
