<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet Logo" width="84" height="84" />
  <h1>Broadsheet</h1>
  <p><strong>Turn newsletter overload into one calm, 3-minute morning magazine.</strong></p>
  <p>
    An open-source <a href="https://antigravity.google">Google Antigravity</a> plugin that turns cluttered inbox newsletters, RSS feeds, and daily digests into a print-inspired interactive reader — with zero repetition, key numbers pulled out, and direct primary sources.
  </p>
  <p>
    <a href="#get-started-in-30-seconds"><strong>Install in 30 Seconds</strong></a> &middot;
    <a href="#pick-your-reading-mood"><strong>Explore the 5 Themes</strong></a> &middot;
    <a href="CONTRIBUTING.md"><strong>Technical Docs &amp; Contributing</strong></a>
  </p>
</div>

---

![Broadsheet New Yorker Editorial Theme](assets/preview-new-yorker.png)

## Why Broadsheet?

You subscribed to great newsletters, blogs, and briefings because you want to stay sharp.

Instead, every morning looks the same: **20+ unread emails** covering the exact same three headlines, padded with sponsor blurbs, buried under tracking redirects, and written for everyone except you. You either spend 45 minutes skimming tabs or declare inbox bankruptcy and miss what actually mattered.

**Broadsheet gives you back your morning reading ritual.**

It reads across your newsletters, RSS feeds, or daily digests, merges overlapping coverage into crisp stories, strips out fluff and repetition, highlights what matters *for your specific role*, and typesets everything into a quiet, ad-free magazine you can scan in 90 seconds or savor over coffee.

### Before &amp; After

| Your Inbox Today | Your Morning Broadsheet |
| --- | --- |
| 15–30 scattered newsletters repeating the same news | **3–6 clustered stories** with zero repetition across sections |
| Walls of chatty prose and buried key facts | **By-the-Numbers stat cards**, bold TL;DRs, and crisp pull quotes |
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

### 1. Install in Antigravity

```bash
agy plugin install https://github.com/naheed/broadsheet
```

Broadsheet appears under **Plugins → Installed** and syncs across the Antigravity App and IDE.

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
