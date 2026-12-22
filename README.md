<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet (BS.) Logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>No BS. Just the signal.</strong></p>
  <p>
    Turns ~45 minutes of daily newsletters and feeds into a calm, <strong>3-minute executive magazine</strong> — saving <strong>3 to 5+ hours every week</strong> (~175–275 hours a year).
  </p>
  <p>
    An open-source plugin &amp; Agent Skill for <a href="https://antigravity.google">Google Antigravity</a>, <strong>Claude Code</strong>, and <strong>OpenAI Codex</strong> that compresses cluttered inbox newsletters, RSS feeds, and daily digests into a print-inspired interactive reader with zero repetition, role-tailored takeaways, and direct primary sources.
  </p>
  <p>
    <a href="#get-started-in-30-seconds"><strong>Install in 30 Seconds</strong></a> &middot;
    <a href="#reclaim-3-to-5-hours-every-week"><strong>See the Time-Savings Math</strong></a> &middot;
    <a href="#pick-your-reading-mood"><strong>Explore the 5 Themes</strong></a> &middot;
    <a href="CONTRIBUTING.md"><strong>Technical Docs &amp; Contributing</strong></a>
  </p>
</div>

---

![Broadsheet New Yorker Editorial Theme](assets/preview-new-yorker.png)

## Why Broadsheet?

You subscribed to great newsletters, blogs, and briefings because you want to stay sharp.

Instead, every morning looks the same: **10–25 unread emails** covering the exact same headlines, padded with sponsor blurbs, buried under tracking redirects, and written for everyone except you. You either burn an hour skimming tabs or declare inbox bankruptcy and miss what actually mattered.

**Broadsheet gives you back your morning reading ritual.**

It reads across your newsletters, RSS feeds, or daily digests, merges overlapping coverage into crisp dispatches, strips out fluff and repetition, highlights what matters *for your specific role*, and typesets everything into a quiet, ad-free magazine you can scan in 3 minutes or savor over coffee.

---

## Reclaim 3 to 5 Hours Every Week

In a real weekday benchmark of a typical **10-newsletter inbox** (daily briefings, deep-dive analyses, podcast summaries, housekeeping notes, and satire) compressed into **6 MECE dispatches (~1,400 words, 25+ cited sources)**:

| Reading Mode | Raw Inbox *(Est.)* | Broadsheet *(Measured @ 230 wpm)* | Saved / Day | Saved / Week | Saved / Year *(260 weekdays)* |
| --- | --- | --- | --- | --- | --- |
| **Executive scan** *(Headlines + TL;DR + Why It Matters)* | ~43 min | **~2.7 min** *(~610 words)* | **~40 min (94%)** | **3.4 hrs** | **175 hrs** |
| **Full edition** *(All sections + More Details + Sources)* | ~70 min | **~6.1 min** *(~1,400 words)* | **~64 min (91%)** | **5.3 hrs** | **277 hrs** |

<details>
<summary>How we modeled the raw inbox baseline (transparent methodology)</summary>

- **Executive scan baseline (~43 min):** ~3.5 minutes skimming each of 10 newsletters plus ~8 minutes of inbox triage and mental deduplication across overlapping headlines.
- **Full-depth baseline (~70 min):** ~18 min across three daily briefings, ~14 min across two mid-length analyses, ~20 min across two longform/podcast recaps, ~6 min opening and dismissing housekeeping/satire/promos, and ~12 min chasing primary outbound links through email redirects.
- **Broadsheet read time:** measured directly from rendered prose word counts at 230 words/min.

</details>

### Why Zero-Overlap Beats Generic AI Summarizers

Standard inbox summarizers still leave **20–30% wasted reading time** by summarizing each email one-by-one and repeating the same headline across every paragraph. Broadsheet compounds the savings with strict editorial discipline:

- **Cluster overlapping coverage once (MECE):** Five newsletters covering the same launch, policy vote, or earnings release merge into **one** unified dispatch with all primary sources attached—so you never read the same story twice.
- **Zero echo across sections:** Each block has one exclusive job—`TL;DR` gives facts, `Why It Matters` gives your role-specific lens, `By the Numbers` deduplicates metrics by numeric root, and `More Details` never opens by recapping the TL;DR.
- **Filter non-news noise automatically:** Promos, satire, subscription updates, and year-end notes collapse into a single-line *Housekeeping* footnote instead of cluttering your front page.
- **Delta-only ongoing stories:** Developing multi-day stories lead with what *changed today* instead of re-explaining background you already read earlier in the week.

### Before &amp; After

| Your Inbox Today | Your Morning Broadsheet |
| --- | --- |
| 10–25 scattered newsletters repeating the same news | **3–6 clustered MECE stories** with zero repetition across sections |
| Walls of chatty prose and buried key facts | **By-the-Numbers stat cards**, bold TL;DRs, and non-echoing pull quotes |
| Generic summaries written for nobody in particular | **Role-tailored takeaways** (*Product Leader*, *Engineer*, *Investor*, *Founder*) |
| Broken redirect links (`utm_source=...`) and vague citations | **Direct, clean primary sources** tagged `PRIMARY`, `PAPER`, `REPORTING`, or `ANALYSIS` |
| One stressful inbox view for every mood | **5 distinct reading themes** — from 90-second commuter briefs to Focus Mode |

---

## Pick Your Reading Mood

Different mornings call for different formats. Switch themes anytime without re-fetching your news.

### 1. New Yorker Editorial (`new-yorker`) — *Coffee &amp; Deep Reading*
Classic magazine typography with drop caps, an asymmetric reading column + sticky **Margin Rail** (By-the-Numbers cards &amp; hover-synced `[1]`/`[2]` citations), 30-second **Exec Brief** (`B`), distraction-free single-story **Focus Mode** (`F`), and an archival warm **Paper** toggle.

### 2. Smart Brevity (`smart-brevity`) — *The 90-Second Commute*
Built for speed. Shows an upfront word-count timer (`282 words · 1 min skim`), 1-tap jump pills, bold lead-in bullets (**The big picture:**, **Why it matters:**, **By the numbers:**), and collapsed **Go deeper** drawers so nothing slows your scan.

![Broadsheet Smart Brevity Theme](assets/preview-smart-brevity.png)

### 3. Salmon Broadsheet (`salmon-broadsheet`) — *Markets &amp; Macro Open*
Inspired by classic financial broadsheets: a clickable **Key Figures** ticker ribbon across the front page, Lead Dispatch + secondary column grid, Strategic Impact sidebar, and an optional warm `#FFF1E5` **Salmon** newsprint surface.

![Broadsheet Salmon Broadsheet Theme](assets/preview-salmon-broadsheet.png)

### 4. Minimal Brief (`minimal-brief`) — *Between Meetings*
High-density Swiss-grid briefing with a synchronized left table of contents, live beat filter chips, inline stat pills, and 1-click expandable deep dives.

![Broadsheet Minimal Brief Theme](assets/preview-minimal-brief.png)

### 5. Dev Digest (`dev-digest`) — *Engineering &amp; Primary Papers*
Keyboard-first technical changelog (`j`/`k` move, `Enter` toggle details, `s` save, `/` filter) with a numbered **Release Index** table and **`PRIMARY` / `PAPER` links pinned first** before the prose.

![Broadsheet Dev Digest Theme](assets/preview-dev-digest.png)

---

## Get Started in 30 Seconds

### 1. Install in Your Agent

#### Google Antigravity
```bash
agy plugin install https://github.com/naheed/broadsheet
```

#### Claude Code / Claude CLI
```bash
claude plugin marketplace add naheed/broadsheet
claude plugin install broadsheet@naheed-broadsheet
```
*(Or test locally without installing: `claude --plugin-dir ./broadsheet`)*

#### OpenAI Codex CLI &amp; ChatGPT Desktop
```bash
codex plugin marketplace add naheed/broadsheet
```
*(Then enable **Broadsheet** in the Plugins Directory or copy `skills/broadsheet/` into `~/.agents/skills/broadsheet/`)*

#### Any Agent or Terminal (Standalone Browser HTML)
```bash
git clone https://github.com/naheed/broadsheet.git
python3 broadsheet/skills/broadsheet/scripts/cli.py build \
  --from markdown broadsheet/examples/sample-digest.md \
  --theme new-yorker --target browser -o ./broadsheet.html
```

### 2. Just Tell Your Agent What You Want

No config files or CLI flags required — just talk to your agent in plain English:

- **Read your inbox newsletters:**
  > *"Turn my unread newsletters from the last 24 hours in Gmail into a morning Broadsheet."*
- **Make it yours (one-time personalization):**
  > *"Personalize Broadsheet: name it 'The Morning Dispatch', use the `new-yorker` theme, set my reader lens to 'Product Leader Lens', scan Gmail `label:Newsletters`, and mark read threads `_Broadsheet/Read`."*
- **Read RSS feeds instead of email:**
  > *"Build a Broadsheet issue from these RSS feeds using the `dev-digest` theme."*
- **Change your reading mood anytime:**
  > *"Re-render today's Broadsheet in `smart-brevity`."*

---

## Works With What You Already Use

Broadsheet doesn't lock you into a single tool or service. Use any combination of:

- **Gmail newsletters** — scan your own labels and automatically mark processed threads as read/digested.
- **RSS &amp; Atom feeds** — pull straight from blogs, engineering changelogs, and journals on the open web.
- **Public Gemini shared digests** — turn existing scheduled Gemini digests into a clean multi-issue archive.
- **Pasted notes or articles** — drop in raw text or Markdown and get a polished magazine issue offline.

## Private &amp; Calm by Design

- **Zero accounts or API keys** — runs completely locally inside Antigravity.
- **Your preferences stay yours** — personal Gmail labels, feeds, and masthead settings live only in a local profile on your machine (`~/.config/broadsheet/profile.json`), never inside the plugin repository.
- **No tracking links** — outbound links are automatically unwrapped and stripped of `utm_*` and redirect wrappers.
- **Built-in anti-repetition** — duplicate stats, echoing pull quotes, and recap filler are filtered out automatically before the issue hits the page.

---

## For Developers, Designers &amp; Contributors

Want to inspect the decoupled pipeline, run the zero-dependency CLI locally, author a new visual theme (no Python required!), or add a new content source?

- **[Technical Architecture &amp; Contributor Guide → `CONTRIBUTING.md`](CONTRIBUTING.md)**
- [Theme Authoring Guide](skills/broadsheet/references/theme-authoring.md)
- [Personalization Profile Reference](skills/broadsheet/references/personalization.md)
- [Editorial &amp; Zero-Overlap Spec](skills/broadsheet/references/aggregation-guide.md)

## License

MIT — see [LICENSE](LICENSE).
