/* Broadsheet — New Yorker Editorial Theme v1.1.0 Controller
 * Features: Asymmetric 8-col Reading Column + 4-col Margin Rail (By-the-Numbers + Synced [N] Citations),
 * Editorial Pull Quotes, True 30-Second Exec Brief Mode, explicit Theme|Paper toggle, Archive Search.
 */

const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];
const STORE_KEY = "broadsheet_ny_reader_v11";
const SCALES = ["reader-scale-sm", "reader-scale-md", "reader-scale-lg"];

function loadState() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const persisted = loadState();
const state = {
  issueIdx: 0,
  mode: "full",
  query: "",
  scaleIdx: typeof persisted.scaleIdx === "number" ? persisted.scaleIdx : 1,
  paper: persisted.paper === "print" ? "print" : "auto",
  bookmarks: new Set(Array.isArray(persisted.bookmarks) ? persisted.bookmarks : []),
  readStories: new Set(Array.isArray(persisted.readStories) ? persisted.readStories : []),
  expandedInBrief: new Set(),
  activeStoryFocus: 0,
  focusStoryIdx: 0
};

function saveState() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      scaleIdx: state.scaleIdx,
      paper: state.paper,
      bookmarks: [...state.bookmarks],
      readStories: [...state.readStories]
    }));
  } catch {}
}

function storyId(edition, story) {
  return `${edition.issue_number}:${story.number}`;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}

function applyTypographyAndPaper() {
  SCALES.forEach(cls => document.body.classList.remove(cls));
  document.body.classList.add(SCALES[state.scaleIdx]);
  if (state.paper === "print") {
    document.body.setAttribute("data-paper", "print");
  } else {
    document.body.removeAttribute("data-paper");
  }
  document.querySelectorAll(".paper-btn").forEach(btn => {
    const active = btn.dataset.paperChoice === state.paper;
    btn.style.background = active ? "color-mix(in srgb, currentColor 13%, transparent)" : "transparent";
    btn.style.fontWeight = active ? "600" : "400";
    btn.setAttribute("aria-pressed", String(active));
  });
}

function populateIssueSelector() {
  const sel = document.getElementById("issueSelect");
  sel.innerHTML = "";
  MAGAZINE_DATA.editions.forEach((ed, idx) => {
    const opt = document.createElement("option");
    opt.value = String(idx);
    opt.textContent = `No. ${ed.issue_number} · ${ed.date_short}`;
    sel.appendChild(opt);
  });
  sel.value = String(state.issueIdx);
  document.getElementById("prevIssueBtn").disabled = state.issueIdx >= MAGAZINE_DATA.editions.length - 1;
  document.getElementById("nextIssueBtn").disabled = state.issueIdx <= 0;
}

function updateModeButtons() {
  document.querySelectorAll(".mode-btn").forEach(btn => {
    const active = btn.dataset.mode === state.mode;
    btn.style.background = active ? "color-mix(in srgb, currentColor 13%, transparent)" : "transparent";
    btn.style.fontWeight = active ? "600" : "400";
    btn.setAttribute("aria-pressed", String(active));
  });
  const badge = document.getElementById("savedCountBadge");
  if (badge) badge.textContent = String(state.bookmarks.size);
  const mBrief = document.getElementById("mobileBriefBtn");
  if (mBrief) mBrief.textContent = state.mode === "brief" ? "Full" : "Brief";
}

function buildStatsBox(story) {
  const stats = (story.stats && story.stats.length)
    ? story.stats
    : (story.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "KEY FIGURE" }));
  if (!stats.length) return "";

  return `
    <div class="pt-3.5 pb-4 border-t-2 border-current paper-border">
      <div class="font-kicker uppercase tracking-[0.18em] text-[10px] bs-accent font-semibold mb-3.5">By the Numbers</div>
      <div class="space-y-3.5">
        ${stats.map(st => `
          <div class="pb-3 last:pb-0 border-b last:border-b-0 border-[var(--border)] paper-hairline" style="border-style: dotted;">
            <div class="font-masthead bs-stat-val text-[1.65rem] leading-none tracking-tight">${escapeHtml(st.value)}</div>
            <div class="font-kicker uppercase tracking-[0.12em] text-[10px] text-[var(--muted-foreground)] paper-muted mt-1.5">${escapeHtml(st.label)}</div>
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function roleBadgeHtml(role) {
  if (!role) return "";
  const isPrimary = /^(primary|paper)$/i.test(role);
  return isPrimary
    ? `<span class="font-kicker uppercase tracking-[0.1em] text-[9px] font-semibold bs-accent shrink-0">${escapeHtml(role)}</span>`
    : `<span class="font-kicker uppercase tracking-[0.1em] text-[9px] text-[var(--muted-foreground)] paper-muted shrink-0">${escapeHtml(role)}</span>`;
}

function buildMarginReferences(edition, story) {
  const links = story.links || [];
  if (!links.length) return "";
  const sid = storyId(edition, story);
  return `
    <div class="pt-4 border-t border-[var(--border)] paper-hairline">
      <div class="font-kicker uppercase tracking-[0.18em] text-[10px] text-[var(--muted-foreground)] paper-muted font-semibold mb-3">
        Sources (${links.length})
      </div>
      <ol class="divide-y divide-[var(--border)] paper-hairline text-xs">
        ${links.map((lk, i) => {
          const num = lk.index || (i + 1);
          const citeKey = `${sid}:${num}`;
          return `
            <li data-ref-card="${citeKey}" class="ref-card py-2.5 first:pt-1">
              <a href="${escapeHtml(lk.url)}" target="_blank" rel="noopener noreferrer" class="block group">
                <div class="flex items-baseline gap-2">
                  <span class="font-mono-meta text-[10px] font-semibold bs-accent shrink-0">${num}.</span>
                  <div class="min-w-0 flex-1">
                    <div class="font-editorial text-[13px] leading-snug group-hover:underline">${escapeHtml(lk.label)}</div>
                    <div class="flex items-center justify-between gap-2 mt-1">
                      <span class="font-mono-meta text-[10px] text-[var(--muted-foreground)] paper-muted truncate">${escapeHtml(lk.domain)}</span>
                      ${roleBadgeHtml(lk.role)}
                    </div>
                  </div>
                </div>
              </a>
            </li>
          `;
        }).join("")}
      </ol>
    </div>
  `;
}

function renderBriefStoryCard(edition, story, showIssueTag) {
  const sid = storyId(edition, story);
  const roman = ROMAN[story.number - 1] || String(story.number);
  const isBookmarked = state.bookmarks.has(sid);
  const isRead = state.readStories.has(sid);
  const expanded = state.expandedInBrief.has(sid);
  const lensLabel = MAGAZINE_DATA.reader_lens || "Strategic Lens";
  const stats = (story.stats && story.stats.length)
    ? story.stats
    : (story.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));

  return `
    <article id="story-${edition.issue_number}-${story.number}" data-story-card class="scroll-mt-16 pb-5 border-b border-[var(--border)] paper-hairline transition-opacity ${isRead ? "opacity-70" : ""}">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5 text-[11px] font-kicker uppercase tracking-[0.16em]">
        <div class="flex items-center gap-2 bs-accent font-semibold">
          <span>${roman}</span>
          <span class="opacity-40">&middot;</span>
          <span>${escapeHtml(story.rubric)}</span>
          ${showIssueTag ? `<span class="opacity-40">&middot;</span><span class="text-[var(--muted-foreground)] paper-muted font-normal">NO. ${edition.issue_number}</span>` : ""}
        </div>
        <div class="flex items-center gap-2 text-[var(--muted-foreground)] paper-muted">
          <span>${story.read_minutes} min</span>
          <span>&middot;</span>
          <button data-bookmark="${sid}" class="cursor-pointer ${isBookmarked ? "bs-accent font-semibold" : ""}">${isBookmarked ? "&#9733; Saved" : "&#9734; Save"}</button>
          <span>&middot;</span>
          <button data-mark-read="${sid}" class="cursor-pointer">${isRead ? "&#10003; Read" : "Read"}</button>
        </div>
      </div>

      <h2 class="font-masthead font-normal text-xl sm:text-2xl leading-snug mb-2">${escapeHtml(story.headline)}</h2>

      ${stats.length ? `
        <div class="flex flex-wrap items-center gap-2 mb-2.5">
          ${stats.map(st => `
            <span class="inline-flex items-baseline gap-1.5 px-2.5 py-0.5 rounded border border-[var(--border)] paper-card text-xs">
              <strong class="font-masthead text-sm">${escapeHtml(st.value)}</strong>
              ${st.label ? `<span class="font-kicker uppercase tracking-wider text-[10px] text-[var(--muted-foreground)] paper-muted">${escapeHtml(st.label)}</span>` : ""}
            </span>
          `).join("")}
        </div>
      ` : ""}

      <div class="grid grid-cols-1 md:grid-cols-12 gap-3 text-sm font-editorial">
        <div class="${story.why_html ? "md:col-span-7" : "md:col-span-12"} leading-relaxed">
          ${story.tldr_html}
        </div>
        ${story.why_html ? `
          <div class="md:col-span-5 pl-3.5 border-l-2 bs-accent-border text-[var(--muted-foreground)] paper-muted italic leading-relaxed">
            <span class="not-italic font-kicker uppercase tracking-[0.16em] text-[10px] bs-accent font-semibold block mb-0.5">Why It Matters · ${escapeHtml(lensLabel)}</span>
            ${story.why_html}
          </div>
        ` : ""}
      </div>

      ${story.details_html ? `
        <div class="mt-3">
          <button data-expand-brief="${sid}" aria-expanded="${expanded}" class="font-kicker uppercase tracking-[0.16em] text-[11px] bs-accent hover:underline cursor-pointer">
            ${expanded ? "Collapse full dispatch &#9652;" : `Read full dispatch &amp; ${(story.links || []).length} source${(story.links || []).length === 1 ? "" : "s"} &#8594;`}
          </button>
          ${expanded ? `
            <div class="mt-3 pt-3 border-t border-[var(--border)] paper-hairline bs-essay font-editorial text-sm leading-relaxed">
              ${story.details_html}
            </div>
          ` : ""}
        </div>
      ` : ""}
    </article>
  `;
}

function renderFullStorySpread(edition, story, index, isLead, showIssueTag) {
  const sid = storyId(edition, story);
  const roman = ROMAN[story.number - 1] || String(story.number);
  const isBookmarked = state.bookmarks.has(sid);
  const isRead = state.readStories.has(sid);
  const motifSvg = SPOT_SVGS[story.motif] || SPOT_SVGS.monocle || "";
  const lensLabel = MAGAZINE_DATA.reader_lens || "Strategic Lens";
  const stats = (story.stats && story.stats.length)
    ? story.stats
    : (story.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "KEY FIGURE" }));

  const divider = index > 0
    ? `<div class="flex items-center justify-center gap-4 my-1 opacity-65" aria-hidden="true">
        <span class="h-px flex-1 max-w-[160px]" style="background: color-mix(in srgb, currentColor 25%, transparent);"></span>
        <span class="font-serif text-base bs-accent">&#10086;</span>
        <span class="h-px flex-1 max-w-[160px]" style="background: color-mix(in srgb, currentColor 25%, transparent);"></span>
       </div>`
    : "";

  // Compact mobile-only Sources drawer (desktop displays References right in the Margin Rail!)
  const mobileSources = (story.links || []).length
    ? `<details class="lg:hidden mt-6 pt-4 border-t border-[var(--border)] paper-hairline group">
        <summary class="cursor-pointer list-none flex items-center justify-between font-kicker uppercase tracking-[0.16em] text-[11px] text-[var(--muted-foreground)] paper-muted hover:opacity-80">
          <span>References Cited (${story.links.length})</span>
          <span class="group-open:rotate-180 transition-transform">&#9662;</span>
        </summary>
        <ol class="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-2.5 text-xs">
          ${story.links.map((lk, i) => `
            <li class="flex items-baseline justify-between gap-3 py-1 border-b border-[var(--border)] paper-hairline" style="border-style: dotted;">
              <a href="${escapeHtml(lk.url)}" target="_blank" rel="noopener noreferrer" class="bs-link truncate font-editorial"><span class="font-mono-meta text-[10px] bs-accent mr-1">[${lk.index || (i + 1)}]</span>${escapeHtml(lk.label)}</a>
              <span class="flex items-center gap-1.5 shrink-0">${roleBadgeHtml(lk.role)}<span class="font-mono-meta text-[10px] text-[var(--muted-foreground)] paper-muted">${escapeHtml(lk.domain)}</span></span>
            </li>`).join("")}
        </ol>
      </details>`
    : "";

  // Compact mobile-only By-the-Numbers strip
  const mobileStats = stats.length
    ? `<div class="lg:hidden grid grid-cols-2 sm:grid-cols-3 gap-2.5 my-5">
        ${stats.map(st => `
          <div class="p-3 border border-[var(--border)] paper-card text-center">
            <div class="font-masthead text-xl leading-none">${escapeHtml(st.value)}</div>
            <div class="font-kicker uppercase tracking-wider text-[10px] text-[var(--muted-foreground)] paper-muted mt-1">${escapeHtml(st.label)}</div>
          </div>`).join("")}
      </div>`
    : "";

  const pullQuoteHtml = story.pull_quote
    ? `<blockquote class="bs-pullquote my-6 py-4 px-1">
        <p class="font-masthead italic text-xl sm:text-2xl leading-snug tracking-tight text-inherit">
          &ldquo;${escapeHtml(story.pull_quote)}&rdquo;
        </p>
      </blockquote>`
    : "";

  return `
    ${divider}
    <article id="story-${edition.issue_number}-${story.number}" data-story-card class="scroll-mt-16 transition-opacity ${isRead ? "opacity-75" : ""}">
      <!-- Story Header -->
      <header class="mb-5 pb-4 border-b border-[var(--border)] paper-hairline">
        <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 mb-2">
          <div class="flex items-center gap-2 font-kicker uppercase tracking-[0.2em] text-[11px] bs-accent font-semibold">
            <span>${roman}</span>
            <span class="opacity-40">&middot;</span>
            <span>${escapeHtml(story.rubric)}</span>
            ${showIssueTag ? `<span class="opacity-40">&middot;</span><span class="text-[var(--muted-foreground)] paper-muted font-normal">NO. ${edition.issue_number} (${escapeHtml(edition.date_short)})</span>` : ""}
          </div>
          <div class="flex items-center gap-2 text-[11px] font-kicker uppercase tracking-wider text-[var(--muted-foreground)] paper-muted">
            <span>${story.read_minutes} min read</span>
            <span>&middot;</span>
            <button data-bookmark="${sid}" class="hover:opacity-100 cursor-pointer ${isBookmarked ? "bs-accent font-semibold" : "opacity-80"}">${isBookmarked ? "&#9733; Saved" : "&#9734; Save"}</button>
            <span>&middot;</span>
            <button data-mark-read="${sid}" class="hover:opacity-100 cursor-pointer ${isRead ? "font-semibold" : "opacity-80"}">${isRead ? "&#10003; Read" : "Mark Read"}</button>
          </div>
        </div>

        <div class="flex items-end justify-between gap-6">
          <h2 class="font-masthead font-normal tracking-tight leading-[1.1] ${isLead ? "text-3xl sm:text-[2.65rem]" : "text-2xl sm:text-[2.1rem]"} max-w-4xl">
            ${escapeHtml(story.headline)}
          </h2>
          ${motifSvg ? `<div class="hidden md:block shrink-0 opacity-85 pb-1">${motifSvg}</div>` : ""}
        </div>
      </header>

      <!-- Asymmetric 8-Col Reading Measure + 4-Col Magazine Margin Rail -->
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-10 items-start">
        <!-- Main Reading Column (~64ch optimal measure) -->
        <div class="lg:col-span-8 min-w-0 article-prose font-editorial">
          <!-- Act I: The Brief -->
          <div>
            <div class="font-kicker uppercase tracking-[0.18em] text-[11px] text-[var(--muted-foreground)] paper-muted mb-1.5">
              The Brief &mdash; What&rsquo;s the TL;DR
            </div>
            <p class="bs-dropcap text-inherit leading-[1.76]">
              ${story.tldr_html}
            </p>
          </div>

          ${mobileStats}

          <!-- Act II: Why It Matters Editorial Inset (open left-hairline craft) -->
          ${story.why_html ? `
          <aside class="my-7 pl-5 py-1 border-l-2 bs-accent-border">
            <div class="font-kicker uppercase tracking-[0.18em] text-[10px] bs-accent font-semibold mb-1.5">
              Why It Matters &middot; ${escapeHtml(lensLabel)}
            </div>
            <p class="font-editorial italic text-[1.02em] leading-[1.72] text-inherit opacity-95">
              ${story.why_html}
            </p>
          </aside>` : ""}

          ${pullQuoteHtml}

          <!-- Act III: In Depth (Cleanly chunked breathable paragraphs) -->
          ${story.details_html ? `
          <div class="mt-5">
            <div class="font-kicker uppercase tracking-[0.18em] text-[11px] text-[var(--muted-foreground)] paper-muted mb-2.5">
              In Depth &mdash; More Details
            </div>
            <div class="bs-essay text-inherit leading-[1.76]">
              ${story.details_html}
            </div>
          </div>` : ""}

          ${mobileSources}
        </div>

        <!-- Desktop Magazine Margin Rail: By the Numbers + Synced Numbered References -->
        <aside class="hidden lg:block lg:col-span-4 space-y-5 lg:sticky lg:top-16">
          ${buildStatsBox(story)}
          ${buildMarginReferences(edition, story)}
        </aside>
      </div>
    </article>
  `;
}

function renderFocusStory(edition, stories) {
  if (!stories.length) return `<p class="text-center font-editorial italic py-12">No dispatches in this edition.</p>`;
  const idx = Math.max(0, Math.min(stories.length - 1, state.focusStoryIdx));
  state.focusStoryIdx = idx;
  const story = stories[idx];
  const sid = storyId(edition, story);
  const roman = ROMAN[story.number - 1] || String(story.number);
  const isBookmarked = state.bookmarks.has(sid);
  const isRead = state.readStories.has(sid);
  const lensLabel = MAGAZINE_DATA.reader_lens || "Strategic Lens";
  const stats = (story.stats && story.stats.length)
    ? story.stats
    : (story.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "KEY FIGURE" }));
  const links = story.links || [];

  const pager = `
    <nav aria-label="Story pagination" class="flex items-center justify-between gap-3 py-3 border-y border-[var(--border)] paper-hairline text-xs font-kicker uppercase tracking-[0.16em]">
      <button data-focus-nav="prev" ${idx === 0 ? "disabled" : ""} class="px-3 py-1.5 rounded border border-[var(--border)] paper-hairline cursor-pointer hover:opacity-80 disabled:opacity-30 disabled:cursor-default">&#8592; Prev Story</button>
      <div class="flex items-center gap-1.5">
        <span class="text-[var(--muted-foreground)] paper-muted mr-1">Story ${idx + 1} of ${stories.length}</span>
        ${stories.map((_, i) => `
          <button data-focus-jump="${i}" aria-label="Story ${i + 1}" class="w-6 h-6 rounded-full text-[10px] font-mono-meta cursor-pointer border ${i === idx ? "bs-accent-bg text-white border-transparent font-bold" : "border-[var(--border)] paper-hairline text-[var(--muted-foreground)] paper-muted hover:opacity-80"}">${i + 1}</button>
        `).join("")}
      </div>
      <button data-focus-nav="next" ${idx >= stories.length - 1 ? "disabled" : ""} class="px-3 py-1.5 rounded border border-[var(--border)] paper-hairline cursor-pointer hover:opacity-80 disabled:opacity-30 disabled:cursor-default">Next Story &#8594;</button>
    </nav>
  `;

  return `
    <div class="max-w-3xl mx-auto">
      ${pager}

      <article id="story-${edition.issue_number}-${story.number}" data-story-card class="py-8">
        <header class="mb-6 text-center">
          <div class="flex items-center justify-center gap-2 font-kicker uppercase tracking-[0.2em] text-[11px] bs-accent font-semibold mb-2.5">
            <span>${roman}</span>
            <span class="opacity-40">&middot;</span>
            <span>${escapeHtml(story.rubric)}</span>
            <span class="opacity-40">&middot;</span>
            <span class="text-[var(--muted-foreground)] paper-muted font-normal">${story.read_minutes} min read</span>
          </div>

          <h2 class="font-masthead font-normal tracking-tight leading-[1.12] text-3xl sm:text-[2.6rem] mb-4">
            ${escapeHtml(story.headline)}
          </h2>

          <div class="flex items-center justify-center gap-3 text-[11px] font-kicker uppercase tracking-wider text-[var(--muted-foreground)] paper-muted">
            <button data-bookmark="${sid}" class="hover:opacity-100 cursor-pointer ${isBookmarked ? "bs-accent font-semibold" : "opacity-80"}">${isBookmarked ? "&#9733; Saved" : "&#9734; Save"}</button>
            <span>&middot;</span>
            <button data-mark-read="${sid}" class="hover:opacity-100 cursor-pointer ${isRead ? "font-semibold" : "opacity-80"}">${isRead ? "&#10003; Read" : "Mark Read"}</button>
          </div>
        </header>

        ${stats.length ? `
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-3 my-6 py-4 border-y border-[var(--border)] paper-hairline">
            ${stats.map(st => `
              <div class="text-center px-2">
                <div class="font-masthead text-2xl leading-none">${escapeHtml(st.value)}</div>
                <div class="font-kicker uppercase tracking-[0.14em] text-[10px] text-[var(--muted-foreground)] paper-muted mt-1">${escapeHtml(st.label)}</div>
              </div>
            `).join("")}
          </div>
        ` : ""}

        <div class="article-prose font-editorial">
          <p class="bs-dropcap text-inherit leading-[1.82]">
            ${story.tldr_html}
          </p>

          ${story.why_html ? `
          <aside class="my-7 px-6 py-4 border-l-[3px] bs-accent-border border-y border-r border-[var(--border)] paper-hairline paper-surface" style="background: color-mix(in srgb, currentColor 3.5%, transparent);">
            <div class="font-kicker uppercase tracking-[0.2em] text-[11px] bs-accent font-semibold mb-1.5">
              Why It Matters &middot; ${escapeHtml(lensLabel)}
            </div>
            <p class="font-editorial italic text-[1.01em] leading-[1.72] text-inherit">
              ${story.why_html}
            </p>
          </aside>` : ""}

          ${story.pull_quote ? `
          <blockquote class="bs-pullquote my-7 py-4 px-1 text-center">
            <p class="font-masthead italic text-2xl leading-snug tracking-tight text-inherit">
              &ldquo;${escapeHtml(story.pull_quote)}&rdquo;
            </p>
          </blockquote>` : ""}

          ${story.details_html ? `
          <div class="bs-essay text-inherit leading-[1.82] mt-6">
            ${story.details_html}
          </div>` : ""}
        </div>

        ${links.length ? `
        <section class="mt-8 pt-5 border-t border-[var(--border)] paper-hairline">
          <div class="font-kicker uppercase tracking-[0.2em] text-[10px] text-[var(--muted-foreground)] paper-muted font-semibold mb-3">
            References Cited (${links.length})
          </div>
          <ol class="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
            ${links.map((lk, i) => {
              const num = lk.index || (i + 1);
              return `
                <li data-ref-card="${sid}:${num}" class="ref-card p-2.5 rounded border border-[var(--border)] paper-card">
                  <a href="${escapeHtml(lk.url)}" target="_blank" rel="noopener noreferrer" class="block group">
                    <div class="flex items-start gap-2">
                      <span class="font-mono-meta text-[10px] font-semibold px-1.5 py-0.5 rounded bs-accent shrink-0" style="background: color-mix(in srgb, currentColor 8%, transparent);">[${num}]</span>
                      <div class="min-w-0 flex-1">
                        <div class="font-editorial text-xs leading-snug group-hover:underline">${escapeHtml(lk.label)}</div>
                        <div class="flex items-center justify-between gap-2 mt-1">
                          <span class="font-mono-meta text-[10px] text-[var(--muted-foreground)] paper-muted truncate">${escapeHtml(lk.domain)}</span>
                          ${roleBadgeHtml(lk.role)}
                        </div>
                      </div>
                    </div>
                  </a>
                </li>
              `;
            }).join("")}
          </ol>
        </section>` : ""}
      </article>

      ${pager}
    </div>
  `;
}

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) {
    document.getElementById("storiesContainer").innerHTML = `<p class="text-center font-editorial italic py-12">No editions loaded.</p>`;
    return;
  }

  const edition = editions[state.issueIdx];
  populateIssueSelector();
  updateModeButtons();
  applyTypographyAndPaper();

  const pub = MAGAZINE_DATA.publication || "BROADSHEET";
  const isBrief = state.mode === "brief" && !state.query;
  const isFocus = state.mode === "focus" && !state.query;
  const isCompactMasthead = isBrief || isFocus;

  document.getElementById("mastheadFull").classList.toggle("hidden", isCompactMasthead);
  document.getElementById("mastheadCompact").classList.toggle("hidden", !isCompactMasthead);
  document.getElementById("colophonSection").classList.toggle("hidden", isFocus);

  const modeBadge = document.getElementById("compactModeLabel");
  if (modeBadge) modeBadge.textContent = isFocus ? "Focus Mode" : "Executive Brief";

  document.getElementById("pubWordmark").textContent = pub;
  document.getElementById("pubWordmarkCompact").textContent = pub;
  document.getElementById("pubSubtitle").textContent = MAGAZINE_DATA.subtitle || "";
  document.getElementById("colophonBrand").textContent = `${pub} · NEW YORKER EDITORIAL`;
  document.getElementById("issueVolMeta").textContent = `VOL. I · NO. ${edition.issue_number}`;
  document.getElementById("issueDateMeta").textContent = edition.date_display;
  document.getElementById("issueReadMeta").textContent = `${edition.story_count} DISPATCHES · ${edition.total_read_minutes} MIN READ`;
  document.getElementById("compactDateline").textContent = isFocus
    ? `NO. ${edition.issue_number} · ${edition.date_short.toUpperCase()} · DISTRACTION-FREE READING`
    : `NO. ${edition.issue_number} · ${edition.date_short.toUpperCase()} · ${edition.story_count} DISPATCHES · ~${Math.max(1, Math.round(edition.total_read_minutes / 3))} MIN SKIM`;

  const nav = document.getElementById("sectionNav");
  nav.innerHTML = edition.stories.map(st => {
    const rom = ROMAN[st.number - 1] || st.number;
    return `<a href="#story-${edition.issue_number}-${st.number}" class="hover:opacity-100 opacity-85 transition-opacity"><span class="bs-accent font-semibold mr-1">${rom}.</span>${escapeHtml(st.rubric)}</a>`;
  }).join("") + `<a href="#colophonSection" class="hover:opacity-100 opacity-75">Sources (${edition.source_count || 0})</a>`;

  const introWrap = document.getElementById("issueIntroWrap");
  if (edition.intro_html && !state.query && state.mode === "full") {
    introWrap.classList.remove("hidden");
    document.getElementById("issueIntroText").innerHTML = edition.intro_html;
  } else {
    introWrap.classList.add("hidden");
  }

  const container = document.getElementById("storiesContainer");
  container.className = isBrief ? "space-y-5" : (isFocus ? "space-y-0" : "space-y-12 sm:space-y-14");
  const searchBanner = document.getElementById("searchBanner");
  const q = state.query.trim().toLowerCase();

  if (q) {
    const strip = s => String(s || "").replace(/<[^>]+>/g, " ");
    const hits = [];
    editions.forEach(ed => {
      ed.stories.forEach(st => {
        const hay = `${st.headline} ${st.rubric} ${strip(st.tldr_html)} ${strip(st.why_html)} ${strip(st.details_html)}`.toLowerCase();
        if (hay.includes(q)) hits.push({ ed, st });
      });
    });
    searchBanner.classList.remove("hidden");
    document.getElementById("searchBannerText").textContent = `Found ${hits.length} dispatch${hits.length === 1 ? "" : "es"} matching “${state.query.trim()}” across ${editions.length} issue${editions.length === 1 ? "" : "s"}.`;
    document.getElementById("searchStatus").textContent = `${hits.length} match${hits.length === 1 ? "" : "es"}`;

    container.innerHTML = hits.length
      ? hits.map((h, i) => renderFullStorySpread(h.ed, h.st, i, false, true)).join("")
      : `<div class="text-center py-14 font-editorial italic text-[var(--muted-foreground)] paper-muted">No dispatches matched your search across the loaded archive.</div>`;
  } else if (state.mode === "saved") {
    searchBanner.classList.add("hidden");
    const saved = [];
    editions.forEach(ed => {
      ed.stories.forEach(st => {
        if (state.bookmarks.has(storyId(ed, st))) saved.push({ ed, st });
      });
    });
    container.innerHTML = saved.length
      ? saved.map((h, i) => renderFullStorySpread(h.ed, h.st, i, false, true)).join("")
      : `<div class="text-center py-14 max-w-md mx-auto">
          <div class="font-masthead text-2xl mb-2">Your Reading Clippings</div>
          <p class="font-editorial italic text-sm text-[var(--muted-foreground)] paper-muted">Click “Save” on any dispatch to clip it here for later review.</p>
        </div>`;
  } else if (isFocus) {
    searchBanner.classList.add("hidden");
    container.innerHTML = renderFocusStory(edition, edition.stories || []);
  } else if (isBrief) {
    searchBanner.classList.add("hidden");
    container.innerHTML = edition.stories.map(st => renderBriefStoryCard(edition, st, false)).join("");
  } else {
    searchBanner.classList.add("hidden");
    container.innerHTML = edition.stories.map((st, idx) => renderFullStorySpread(edition, st, idx, idx === 0, false)).join("");
  }

  const hkBox = document.getElementById("housekeepingBox");
  if (edition.housekeeping_html) {
    hkBox.classList.remove("hidden");
    document.getElementById("housekeepingContent").innerHTML = edition.housekeeping_html;
  } else {
    hkBox.classList.add("hidden");
  }

  const srcGrid = document.getElementById("sourceIndexGrid");
  const sources = edition.sources || [];
  document.getElementById("sourceIndexCount").textContent = `${sources.length} VERIFIED LINK${sources.length === 1 ? "" : "S"}`;
  srcGrid.innerHTML = sources.map(src => `
    <a href="${escapeHtml(src.url)}" target="_blank" rel="noopener noreferrer" class="block p-3 border border-[var(--border)] paper-card hover:opacity-90 transition-opacity">
      <div class="flex items-center justify-between gap-2 mb-1 font-kicker uppercase tracking-wider text-[10px] text-[var(--muted-foreground)] paper-muted">
        <span>Dispatch ${escapeHtml(src.story_number || "")}${src.index ? ` · [${src.index}]` : ""}</span>
        ${roleBadgeHtml(src.role)}
      </div>
      <div class="font-editorial text-sm leading-snug line-clamp-2">${escapeHtml(src.label)}</div>
      <div class="font-mono-meta text-[10px] text-[var(--muted-foreground)] paper-muted truncate mt-1">${escapeHtml(src.domain)}</div>
    </a>
  `).join("");

  wireInteractiveElements();
  updateScrollProgress();
}

function wireInteractiveElements() {
  document.querySelectorAll("[data-bookmark]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.bookmark;
      state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
      saveState();
      render();
    });
  });

  document.querySelectorAll("[data-mark-read]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.markRead;
      state.readStories.has(id) ? state.readStories.delete(id) : state.readStories.add(id);
      saveState();
      render();
    });
  });

  document.querySelectorAll("[data-expand-brief]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.expandBrief;
      state.expandedInBrief.has(id) ? state.expandedInBrief.delete(id) : state.expandedInBrief.add(id);
      render();
    });
  });

  document.querySelectorAll("[data-focus-nav]").forEach(btn => {
    btn.addEventListener("click", () => {
      const ed = (MAGAZINE_DATA.editions || [])[state.issueIdx];
      const count = ed ? (ed.stories || []).length : 0;
      if (!count) return;
      if (btn.dataset.focusNav === "prev") state.focusStoryIdx = Math.max(0, state.focusStoryIdx - 1);
      else state.focusStoryIdx = Math.min(count - 1, state.focusStoryIdx + 1);
      window.scrollTo({ top: 0, behavior: "smooth" });
      render();
    });
  });

  document.querySelectorAll("[data-focus-jump]").forEach(btn => {
    btn.addEventListener("click", () => {
      state.focusStoryIdx = Number(btn.dataset.focusJump);
      window.scrollTo({ top: 0, behavior: "smooth" });
      render();
    });
  });

  // Cross-highlight inline [N] superscripts <-> Margin Rail reference cards
  document.querySelectorAll("[data-cite-ref]").forEach(sup => {
    const key = sup.dataset.citeRef;
    const toggleHighlight = on => {
      sup.classList.toggle("is-active", on);
      document.querySelectorAll(`[data-ref-card="${key}"]`).forEach(card => {
        card.classList.toggle("is-highlighted", on);
      });
    };
    sup.addEventListener("mouseenter", () => toggleHighlight(true));
    sup.addEventListener("mouseleave", () => toggleHighlight(false));
    sup.addEventListener("click", e => {
      e.preventDefault();
      const card = document.querySelector(`[data-ref-card="${key}"]`);
      if (card) {
        toggleHighlight(true);
        card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        setTimeout(() => toggleHighlight(false), 1800);
      }
    });
  });

  document.querySelectorAll("[data-ref-card]").forEach(card => {
    const key = card.dataset.refCard;
    card.addEventListener("mouseenter", () => {
      card.classList.add("is-highlighted");
      document.querySelectorAll(`[data-cite-ref="${key}"]`).forEach(s => s.classList.add("is-active"));
    });
    card.addEventListener("mouseleave", () => {
      card.classList.remove("is-highlighted");
      document.querySelectorAll(`[data-cite-ref="${key}"]`).forEach(s => s.classList.remove("is-active"));
    });
  });
}

function updateScrollProgress() {
  const docH = document.documentElement.scrollHeight - window.innerHeight;
  const pct = docH > 0 ? Math.min(100, Math.max(0, (window.scrollY / docH) * 100)) : 0;
  document.getElementById("readProgress").style.width = `${pct.toFixed(1)}%`;
}

document.getElementById("issueSelect").addEventListener("change", e => {
  state.issueIdx = Number(e.target.value);
  state.focusStoryIdx = 0;
  state.query = "";
  document.getElementById("searchInput").value = "";
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});

document.getElementById("prevIssueBtn").addEventListener("click", () => {
  if (state.issueIdx < MAGAZINE_DATA.editions.length - 1) {
    state.issueIdx++;
    state.focusStoryIdx = 0;
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  }
});

document.getElementById("nextIssueBtn").addEventListener("click", () => {
  if (state.issueIdx > 0) {
    state.issueIdx--;
    state.focusStoryIdx = 0;
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  }
});

document.querySelectorAll(".mode-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    state.mode = btn.dataset.mode;
    state.expandedInBrief.clear();
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  });
});

document.getElementById("mobileBriefBtn").addEventListener("click", () => {
  state.mode = state.mode === "brief" ? "full" : "brief";
  state.expandedInBrief.clear();
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});

const appearanceBtn = document.getElementById("appearanceToggleBtn");
const appearancePop = document.getElementById("appearancePopover");
if (appearanceBtn && appearancePop) {
  appearanceBtn.addEventListener("click", e => {
    e.stopPropagation();
    const open = appearancePop.classList.toggle("hidden") === false;
    appearanceBtn.setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("click", e => {
    if (!appearancePop.classList.contains("hidden") && !appearancePop.contains(e.target) && e.target !== appearanceBtn) {
      appearancePop.classList.add("hidden");
      appearanceBtn.setAttribute("aria-expanded", "false");
    }
  });
}

document.getElementById("mobileToolsToggle").addEventListener("click", e => {
  const drawer = document.getElementById("mobileToolsDrawer");
  const open = drawer.classList.toggle("hidden") === false;
  e.currentTarget.setAttribute("aria-expanded", String(open));
});

document.getElementById("fontDownBtn").addEventListener("click", () => {
  state.scaleIdx = Math.max(0, state.scaleIdx - 1);
  saveState();
  applyTypographyAndPaper();
});

document.getElementById("fontUpBtn").addEventListener("click", () => {
  state.scaleIdx = Math.min(SCALES.length - 1, state.scaleIdx + 1);
  saveState();
  applyTypographyAndPaper();
});

document.getElementById("mobileFontBtn").addEventListener("click", () => {
  state.scaleIdx = (state.scaleIdx + 1) % SCALES.length;
  saveState();
  applyTypographyAndPaper();
});

document.querySelectorAll(".paper-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    state.paper = btn.dataset.paperChoice;
    saveState();
    applyTypographyAndPaper();
  });
});

function openSearch() {
  const bar = document.getElementById("searchBar");
  bar.classList.remove("hidden");
  document.getElementById("searchToggleBtn").setAttribute("aria-expanded", "true");
  document.getElementById("searchInput").focus();
}

function closeSearch() {
  document.getElementById("searchBar").classList.add("hidden");
  document.getElementById("searchToggleBtn").setAttribute("aria-expanded", "false");
  state.query = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("mobileSearchInput").value = "";
  render();
}

document.getElementById("searchToggleBtn").addEventListener("click", () => {
  const bar = document.getElementById("searchBar");
  if (bar.classList.contains("hidden")) openSearch();
  else closeSearch();
});
document.getElementById("searchClearBtn").addEventListener("click", closeSearch);
document.getElementById("exitSearchBtn").addEventListener("click", closeSearch);

document.getElementById("searchInput").addEventListener("input", e => {
  state.query = e.target.value;
  render();
});
document.getElementById("mobileSearchInput").addEventListener("input", e => {
  state.query = e.target.value;
  render();
});

document.addEventListener("keydown", e => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
    if (e.key === "Escape") {
      document.activeElement.blur();
      closeSearch();
    }
    return;
  }
  if (e.key === "/") {
    e.preventDefault();
    openSearch();
  } else if (e.key === "b" || e.key === "B") {
    state.mode = state.mode === "brief" ? "full" : "brief";
    state.expandedInBrief.clear();
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  } else if (e.key === "f" || e.key === "F") {
    state.mode = state.mode === "focus" ? "full" : "focus";
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  } else if (state.mode === "focus" && !state.query && (e.key === "ArrowRight" || e.key === "ArrowLeft" || e.key === "j" || e.key === "k")) {
    const ed = (MAGAZINE_DATA.editions || [])[state.issueIdx];
    const count = ed ? (ed.stories || []).length : 0;
    if (!count) return;
    e.preventDefault();
    if (e.key === "ArrowRight" || e.key === "j") {
      state.focusStoryIdx = Math.min(count - 1, state.focusStoryIdx + 1);
    } else {
      state.focusStoryIdx = Math.max(0, state.focusStoryIdx - 1);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  } else if (e.key === "j" || e.key === "k") {
    const cards = [...document.querySelectorAll("[data-story-card]")];
    if (!cards.length) return;
    state.activeStoryFocus = e.key === "j"
      ? Math.min(cards.length - 1, state.activeStoryFocus + 1)
      : Math.max(0, state.activeStoryFocus - 1);
    cards[state.activeStoryFocus].scrollIntoView({ behavior: "smooth", block: "start" });
  }
});

window.addEventListener("scroll", updateScrollProgress, { passive: true });
window.addEventListener("themechange", applyTypographyAndPaper);

render();
