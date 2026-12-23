/* Broadsheet — In-Depth Mode v2.0.0 Client Controller */

const STORE_KEY = "broadsheet_indepth_v19";

function loadState() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const persisted = loadState();
const state = {
  issueIdx: 0,
  beat: "ALL",
  query: "",
  savedOnly: false,
  paper: persisted.paper === "print" ? "print" : "auto",
  focusedIdx: 0,
  expanded: new Set(),
  bookmarks: new Set(Array.isArray(persisted.bookmarks) ? persisted.bookmarks : [])
};

function saveState() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      paper: state.paper,
      bookmarks: [...state.bookmarks]
    }));
  } catch {}
}

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

function stripTags(s) { return String(s || "").replace(/<[^>]+>/g, " "); }
function sid(ed, st) { return `${ed.issue_number}:${st.number}`; }
function pad2(n) { return String(n).padStart(2, "0"); }
function isPrimaryRole(role) { return /^(primary|paper)$/i.test(String(role || "")); }

function applyPaper() {
  if (state.paper === "print") document.body.setAttribute("data-paper", "print");
  else document.body.removeAttribute("data-paper");
  const pBtn = document.getElementById("paperBtn");
  if (pBtn) pBtn.setAttribute("aria-pressed", String(state.paper === "print"));
}

function partitionLinks(links) {
  const list = links || [];
  const primary = [];
  const secondary = [];
  list.forEach((lk, i) => {
    const item = { ...lk, _num: lk.index || (i + 1) };
    if (isPrimaryRole(lk.role)) primary.push(item);
    else secondary.push(item);
  });
  return { primary, secondary };
}

function getVisibleStories(ed) {
  const q = state.query.trim().toLowerCase();
  return ed.stories.filter(st => {
    if (state.savedOnly && !state.bookmarks.has(sid(ed, st))) return false;
    if (state.beat !== "ALL" && st.rubric !== state.beat) return false;
    if (q) {
      const hay = `${st.headline} ${st.rubric} ${st.arc || ""} ${stripTags(st.tldr_html)} ${stripTags(st.why_html)} ${stripTags(st.details_html)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) return;
  const ed = editions[state.issueIdx];
  const lens = MAGAZINE_DATA.reader_lens || "Strategic Lens";

  applyPaper();

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">No. ${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  const pub = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("pubWordmark").textContent = pub;
  document.getElementById("issueMeta").textContent = `NO. ${ed.issue_number} · ${ed.date_display} · IN-DEPTH`;
  document.getElementById("issueHeading").textContent = pub;
  document.getElementById("footerBrand").textContent = `${pub} · IN-DEPTH`;
  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
  const sBtn = document.getElementById("savedBtn");
  sBtn.setAttribute("aria-pressed", String(state.savedOnly));
  sBtn.classList.toggle("dd-active-chip", state.savedOnly);

  const introEl = document.getElementById("issueIntro");
  if (ed.intro_html) {
    introEl.classList.remove("hidden");
    introEl.innerHTML = ed.intro_html;
  } else {
    introEl.classList.add("hidden");
  }

  // Beat filter bar
  const beats = ["ALL", ...new Set(ed.stories.map(s => s.rubric))];
  if (!beats.includes(state.beat)) state.beat = "ALL";
  document.getElementById("beatFilterBar").innerHTML = beats.map(b => `
    <button data-beat="${esc(b)}" class="dd-mono text-[11px] px-2.5 py-0.5 rounded border cursor-pointer ${state.beat === b ? "dd-active-chip font-semibold" : "border-[var(--border)] paper-hairline text-[var(--muted-foreground)] paper-muted"}">${esc(b)}</button>
  `).join("");

  const visible = getVisibleStories(ed);
  if (state.focusedIdx >= visible.length) state.focusedIdx = Math.max(0, visible.length - 1);

  const primaryCount = visible.reduce((acc, st) => acc + (st.links || []).filter(l => isPrimaryRole(l.role)).length, 0);
  document.getElementById("indexSummary").textContent = `${visible.length} stories · ${primaryCount} primary/paper links · ${ed.total_read_minutes}m`;
  document.getElementById("footerStats").textContent = `${visible.length}/${ed.stories.length} shown · ${(ed.sources || []).length} sources`;

  // Front-Page Story Index
  const idxWrap = document.getElementById("indexTableWrap");
  const idxRows = document.getElementById("indexTableRows");
  if (!visible.length) {
    idxWrap.classList.add("hidden");
  } else {
    idxWrap.classList.remove("hidden");
    idxRows.innerHTML = visible.map((st, idx) => {
      const { primary } = partitionLinks(st.links);
      const topRole = primary.length ? primary[0].role.toUpperCase() : ((st.links && st.links[0] && st.links[0].role) ? st.links[0].role.toUpperCase() : "BRIEF");
      const topStats = (st.stats && st.stats.length ? st.stats : (st.key_figures || []).map(v => ({ value: v }))).slice(0, 2);
      const focused = idx === state.focusedIdx;
      return `
        <button data-jump-idx="${idx}" class="w-full text-left px-3.5 py-2.5 flex items-center justify-between gap-3 hover:opacity-90 cursor-pointer ${focused ? "dd-row-focused" : ""}">
          <div class="flex items-center gap-2.5 min-w-0">
            <span class="dd-mono text-[11px] dd-accent font-bold shrink-0">#${pad2(st.number)}</span>
            <span class="dd-mono text-[10px] px-1.5 py-0.5 rounded shrink-0 ${primary.length ? "dd-primary-pill font-semibold" : "border border-[var(--border)] paper-hairline text-[var(--muted-foreground)] paper-muted"}">${esc(topRole)}</span>
            <span class="font-editorial font-semibold text-sm sm:text-[15px] truncate">${esc(st.headline)}</span>
          </div>
          <div class="hidden md:flex items-center gap-1.5 shrink-0">
            ${topStats.map(s => `<span class="dd-mono text-[11px] px-1.5 py-0.5 rounded bg-[var(--background)] paper-surface border border-[var(--border)] paper-hairline text-[var(--muted-foreground)] paper-muted">${esc(s.value)}</span>`).join("")}
          </div>
        </button>
      `;
    }).join("");
  }

  // Dispatch Cards with PRIMARY/PAPER Original Sources Pinned First
  const container = document.getElementById("storiesContainer");
  if (!visible.length) {
    container.innerHTML = `<div class="p-8 text-center rounded-lg border border-[var(--border)] paper-hairline bg-[var(--card)] paper-card font-editorial italic text-sm text-[var(--muted-foreground)] paper-muted">0 matching stories. Press Esc to reset.</div>`;
  } else {
    container.innerHTML = visible.map((st, idx) => {
      const id = sid(ed, st);
      const detailsId = `dd-details-${ed.issue_number}-${st.number}`;
      const focused = idx === state.focusedIdx;
      const isOpen = state.expanded.has(id);
      const isSaved = state.bookmarks.has(id);
      const glyph = SPOT_SVGS[st.motif] || "◆";
      const { primary, secondary } = partitionLinks(st.links);
      const stats = (st.stats && st.stats.length)
        ? st.stats
        : (st.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));

      return `
        <article id="dd-${ed.issue_number}-${st.number}" data-story-idx="${idx}" class="scroll-mt-14 rounded-lg border border-[var(--border)] paper-hairline bg-[var(--card)] paper-card p-5 sm:p-6 transition-colors ${focused ? "dd-focused" : ""}">
          <!-- Meta Header -->
          <div class="flex flex-wrap items-center justify-between gap-2 mb-2.5 text-[11px] dd-mono">
            <div class="flex flex-wrap items-center gap-2">
              <span class="dd-accent font-bold">#${pad2(st.number)}</span>
              <span class="text-[var(--muted-foreground)] paper-muted">${glyph} ${esc(st.rubric)}</span>
              ${st.arc ? `<span class="px-1.5 py-0.5 rounded border border-[var(--border)] paper-hairline text-[10px] dd-accent font-semibold">ARC · ${esc(st.arc)}</span>` : ""}
              <span class="text-[var(--muted-foreground)] paper-muted">· ${st.read_minutes} min</span>
            </div>
            <div class="flex items-center gap-3 text-[var(--muted-foreground)] paper-muted">
              <button data-bookmark="${id}" aria-pressed="${isSaved}" class="cursor-pointer ${isSaved ? "dd-accent font-bold" : ""}">${isSaved ? "★ Saved" : "☆ Save"}</button>
              ${st.details_html ? `<button data-toggle="${id}" aria-expanded="${isOpen}" aria-controls="${detailsId}" class="cursor-pointer dd-accent font-semibold">${isOpen ? "Hide details ▲" : "Go deeper ▼"}</button>` : ""}
            </div>
          </div>

          <!-- Headline -->
          <h2 class="font-masthead text-xl sm:text-2xl font-bold tracking-tight leading-snug mb-3.5">${esc(st.headline)}</h2>

          <!-- PINNED ORIGINAL SOURCES FIRST -->
          ${primary.length ? `
          <div class="mb-4 p-3 rounded-md bg-[var(--background)] paper-surface border border-[var(--border)] paper-hairline">
            <div class="dd-mono text-[10px] uppercase tracking-wider text-[var(--muted-foreground)] paper-muted mb-1.5">Original Sources (Pinned First)</div>
            <div class="flex flex-wrap gap-1.5">
              ${primary.map(lk => `
                <a href="${esc(lk.url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs dd-primary-pill hover:opacity-85">
                  <span class="dd-mono text-[10px] font-bold uppercase shrink-0">${esc(lk.role)}</span>
                  <span class="font-medium min-w-0 break-words">${esc(lk.label)}</span>
                  <span class="dd-mono text-[10px] opacity-75 shrink-0">↗ ${esc(lk.domain)}</span>
                </a>
              `).join("")}
            </div>
          </div>` : ""}

          <!-- Inline Metrics Strip -->
          ${stats.length ? `
          <div class="flex flex-wrap gap-2 mb-3.5">
            ${stats.map(s => `
              <div class="inline-flex items-baseline gap-1.5 px-2.5 py-1 rounded bg-[var(--background)] paper-surface border border-[var(--border)] paper-hairline">
                <span class="dd-mono text-xs font-bold dd-accent">${esc(s.value)}</span>
                ${s.label ? `<span class="text-[11px] text-[var(--muted-foreground)] paper-muted">${esc(s.label)}</span>` : ""}
              </div>
            `).join("")}
          </div>` : ""}

          <!-- Summary -->
          <div class="font-editorial text-[15.5px] leading-relaxed mb-3.5">${st.tldr_html}</div>

          ${st.why_html ? `
          <div class="px-3.5 py-2.5 rounded bg-[var(--background)] paper-surface border-l-2 dd-accent-border font-editorial italic text-[14px] leading-relaxed text-[var(--muted-foreground)] paper-muted mb-3.5">
            <span class="dd-mono not-italic uppercase tracking-wider text-[10px] font-bold dd-accent mr-1.5">Why It Matters · ${esc(lens)}:</span>
            ${st.why_html}
          </div>` : ""}

          <!-- In-Depth Details -->
          ${st.details_html && isOpen ? `
          <div id="${detailsId}" class="mt-3.5 pt-3.5 border-t border-[var(--border)] paper-hairline dd-prose font-editorial text-[15px] leading-relaxed">
            ${st.pull_quote ? `<blockquote class="mb-3 pl-3.5 border-l-2 dd-accent-border font-masthead italic text-[16.5px] leading-snug">&ldquo;${esc(st.pull_quote)}&rdquo;</blockquote>` : ""}
            ${st.details_html}
          </div>` : ""}

          <!-- Secondary Reporting / Analysis Links -->
          ${secondary.length ? `
          <div class="mt-3.5 pt-2.5 border-t border-[var(--border)] paper-hairline flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px]">
            <span class="dd-mono uppercase text-[10px] text-[var(--muted-foreground)] paper-muted">Also cited:</span>
            ${secondary.map(lk => `
              <a href="${esc(lk.url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 hover:underline">
                <span class="dd-mono text-[10px] dd-accent">[${lk._num}]</span>
                <span class="bs-link">${esc(lk.label)}</span>
                <span class="dd-mono text-[10px] text-[var(--muted-foreground)] paper-muted">(${esc(lk.domain)})</span>
              </a>
            `).join("")}
          </div>` : ""}
        </article>
      `;
    }).join("");
  }

  const hk = document.getElementById("housekeepingBox");
  if (ed.housekeeping_html) {
    hk.classList.remove("hidden");
    hk.innerHTML = `<span class="dd-mono font-bold text-[var(--foreground)] mr-1.5">Note:</span>${ed.housekeeping_html}`;
  } else {
    hk.classList.add("hidden");
  }

  const allExpanded = visible.length > 0 && visible.every(st => !st.details_html || state.expanded.has(sid(ed, st)));
  document.getElementById("expandAllBtn").textContent = allExpanded ? "Collapse All" : "Expand All";

  wireEvents(ed, visible);
}

function wireEvents(ed, visible) {
  document.querySelectorAll("[data-beat]").forEach(btn => btn.addEventListener("click", () => {
    state.beat = btn.dataset.beat;
    state.focusedIdx = 0;
    render();
  }));
  document.querySelectorAll("[data-jump-idx]").forEach(btn => btn.addEventListener("click", () => {
    const idx = Number(btn.dataset.jumpIdx);
    state.focusedIdx = idx;
    const st = visible[idx];
    render();
    if (st) {
      const el = document.getElementById(`dd-${ed.issue_number}-${st.number}`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }));
  document.querySelectorAll("[data-story-idx]").forEach(el => el.addEventListener("click", () => {
    const idx = Number(el.dataset.storyIdx);
    if (state.focusedIdx !== idx) {
      state.focusedIdx = idx;
      render();
    }
  }));
  document.querySelectorAll("[data-toggle]").forEach(btn => btn.addEventListener("click", e => {
    e.stopPropagation();
    const id = btn.dataset.toggle;
    state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
    render();
  }));
  document.querySelectorAll("[data-bookmark]").forEach(btn => btn.addEventListener("click", e => {
    e.stopPropagation();
    const id = btn.dataset.bookmark;
    state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
    saveState();
    render();
  }));
}

document.getElementById("issueSelect").addEventListener("change", e => {
  state.issueIdx = Number(e.target.value);
  state.beat = "ALL";
  state.focusedIdx = 0;
  state.expanded.clear();
  render();
});
document.getElementById("searchInput").addEventListener("input", e => {
  state.query = e.target.value;
  state.focusedIdx = 0;
  render();
});
document.getElementById("savedBtn").addEventListener("click", () => {
  state.savedOnly = !state.savedOnly;
  state.focusedIdx = 0;
  render();
});
document.getElementById("paperBtn").addEventListener("click", () => {
  state.paper = state.paper === "print" ? "auto" : "print";
  saveState();
  applyPaper();
});
document.getElementById("expandAllBtn").addEventListener("click", () => {
  const ed = (MAGAZINE_DATA.editions || [])[state.issueIdx];
  if (!ed) return;
  const visible = getVisibleStories(ed);
  const allExpanded = visible.every(st => !st.details_html || state.expanded.has(sid(ed, st)));
  if (allExpanded) state.expanded.clear();
  else visible.forEach(st => { if (st.details_html) state.expanded.add(sid(ed, st)); });
  render();
});

document.addEventListener("keydown", e => {
  const tag = document.activeElement?.tagName;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
    if (e.key === "Escape") {
      document.activeElement.blur();
      state.query = "";
      document.getElementById("searchInput").value = "";
      render();
    }
    return;
  }
  const ed = (MAGAZINE_DATA.editions || [])[state.issueIdx];
  if (!ed) return;
  const visible = getVisibleStories(ed);

  if (e.key === "/") {
    e.preventDefault();
    document.getElementById("searchInput").focus();
  } else if (e.key === "j" && visible.length) {
    e.preventDefault();
    state.focusedIdx = Math.min(visible.length - 1, state.focusedIdx + 1);
    render();
    const st = visible[state.focusedIdx];
    document.getElementById(`dd-${ed.issue_number}-${st.number}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else if (e.key === "k" && visible.length) {
    e.preventDefault();
    state.focusedIdx = Math.max(0, state.focusedIdx - 1);
    render();
    const st = visible[state.focusedIdx];
    document.getElementById(`dd-${ed.issue_number}-${st.number}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } else if ((e.key === "Enter" || e.key === "e") && visible[state.focusedIdx]) {
    const st = visible[state.focusedIdx];
    if (st.details_html) {
      e.preventDefault();
      const id = sid(ed, st);
      state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
      render();
    }
  } else if (e.key === "s" && visible[state.focusedIdx]) {
    e.preventDefault();
    const id = sid(ed, visible[state.focusedIdx]);
    state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
    saveState();
    render();
  } else if (e.key === "Escape") {
    state.query = "";
    state.beat = "ALL";
    state.savedOnly = false;
    document.getElementById("searchInput").value = "";
    render();
  }
});

render();
