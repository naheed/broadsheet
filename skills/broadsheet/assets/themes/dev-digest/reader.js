/* Broadsheet — Dev Digest v1.3.0 Client Controller */

const STORE_KEY = "broadsheet_dev_digest_v13";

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
  focusedIdx: 0,
  expanded: new Set(),
  bookmarks: new Set(Array.isArray(persisted.bookmarks) ? persisted.bookmarks : [])
};

function saveState() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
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
      const hay = `${st.headline} ${st.rubric} ${stripTags(st.tldr_html)} ${stripTags(st.why_html)} ${stripTags(st.details_html)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) return;
  const ed = editions[state.issueIdx];
  const lens = MAGAZINE_DATA.reader_lens || "Engineering Lens";

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">v${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  const pub = MAGAZINE_DATA.publication || "Broadsheet";
  document.getElementById("pubWordmark").textContent = pub.toLowerCase().replace(/\s+/g, "-");
  document.getElementById("issueHeading").textContent = `${pub} #${ed.issue_number} — ${ed.date_display}`;
  document.getElementById("footerBrand").textContent = `${pub.toLowerCase().replace(/\s+/g, "-")} :: dev-digest`;
  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
  const sBtn = document.getElementById("savedBtn");
  sBtn.setAttribute("aria-pressed", String(state.savedOnly));
  sBtn.style.borderColor = state.savedOnly ? "#4f46e5" : "";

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
    <button data-beat="${esc(b)}" class="dd-mono text-[11px] px-2 py-0.5 rounded border cursor-pointer ${state.beat === b ? "border-[#4f46e5] dd-accent font-semibold" : "border-[var(--border)] text-[var(--muted-foreground)]"}" style="${state.beat === b ? "background: color-mix(in srgb, #4f46e5 10%, transparent);" : ""}">${esc(b)}</button>
  `).join("");

  const visible = getVisibleStories(ed);
  if (state.focusedIdx >= visible.length) state.focusedIdx = Math.max(0, visible.length - 1);

  const primaryCount = visible.reduce((acc, st) => acc + (st.links || []).filter(l => isPrimaryRole(l.role)).length, 0);
  document.getElementById("indexSummary").textContent = `${visible.length} items · ${primaryCount} primary/paper links · ${ed.total_read_minutes}m`;
  document.getElementById("footerStats").textContent = `${visible.length}/${ed.stories.length} shown · ${(ed.sources || []).length} refs`;

  // Front-Page Index Table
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
        <button data-jump-idx="${idx}" class="w-full text-left px-3.5 py-2 flex items-center justify-between gap-3 hover:opacity-90 cursor-pointer ${focused ? "dd-row-focused" : ""}">
          <div class="flex items-center gap-2.5 min-w-0">
            <span class="dd-mono text-[11px] dd-accent font-bold shrink-0">#${pad2(st.number)}</span>
            <span class="dd-mono text-[10px] px-1.5 py-0.5 rounded shrink-0 ${primary.length ? "dd-primary-pill font-semibold" : "border border-[var(--border)] text-[var(--muted-foreground)]"}">${esc(topRole)}</span>
            <span class="font-medium text-xs sm:text-sm truncate">${esc(st.headline)}</span>
          </div>
          <div class="hidden md:flex items-center gap-1.5 shrink-0">
            ${topStats.map(s => `<span class="dd-mono text-[11px] px-1.5 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] text-[var(--muted-foreground)]">${esc(s.value)}</span>`).join("")}
          </div>
        </button>
      `;
    }).join("");
  }

  // Dispatch Cards with PRIMARY/PAPER Links Pinned First
  const container = document.getElementById("storiesContainer");
  if (!visible.length) {
    container.innerHTML = `<div class="p-8 text-center rounded-lg border border-[var(--border)] bg-[var(--card)] dd-mono text-xs text-[var(--muted-foreground)]">0 matching dispatches. Press Esc to reset.</div>`;
  } else {
    container.innerHTML = visible.map((st, idx) => {
      const id = sid(ed, st);
      const focused = idx === state.focusedIdx;
      const isOpen = state.expanded.has(id);
      const isSaved = state.bookmarks.has(id);
      const glyph = SPOT_SVGS[st.motif] || "◆";
      const { primary, secondary } = partitionLinks(st.links);
      const stats = (st.stats && st.stats.length)
        ? st.stats
        : (st.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));

      return `
        <article id="dd-${ed.issue_number}-${st.number}" data-story-idx="${idx}" class="scroll-mt-14 rounded-lg border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5 transition-colors ${focused ? "dd-focused" : ""}">
          <!-- Meta Header -->
          <div class="flex flex-wrap items-center justify-between gap-2 mb-2 text-[11px] dd-mono">
            <div class="flex items-center gap-2">
              <span class="dd-accent font-bold">#${pad2(st.number)}</span>
              <span class="text-[var(--muted-foreground)]">${glyph} ${esc(st.rubric)}</span>
              <span class="text-[var(--muted-foreground)]">· ${st.read_minutes}m</span>
            </div>
            <div class="flex items-center gap-2.5 text-[var(--muted-foreground)]">
              <button data-bookmark="${id}" class="cursor-pointer ${isSaved ? "dd-accent font-bold" : ""}">${isSaved ? "★ saved" : "☆ save"}</button>
              ${st.details_html ? `<button data-toggle="${id}" class="cursor-pointer dd-accent font-semibold">${isOpen ? "[-] collapse" : "[+] details"}</button>` : ""}
            </div>
          </div>

          <!-- Headline -->
          <h2 class="text-base sm:text-lg font-bold tracking-tight leading-snug mb-3">${esc(st.headline)}</h2>

          <!-- PINNED PRIMARY / PAPER SOURCES FIRST -->
          ${primary.length ? `
          <div class="mb-3.5 p-2.5 rounded-md bg-[var(--background)] border border-[var(--border)]">
            <div class="dd-mono text-[10px] uppercase tracking-wider text-[var(--muted-foreground)] mb-1.5">Primary Artifacts (Pinned First)</div>
            <div class="flex flex-wrap gap-1.5">
              ${primary.map(lk => `
                <a href="${esc(lk.url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs dd-primary-pill hover:opacity-85">
                  <span class="dd-mono text-[10px] font-bold uppercase">${esc(lk.role)}</span>
                  <span class="font-medium truncate max-w-[260px]">${esc(lk.label)}</span>
                  <span class="dd-mono text-[10px] opacity-75">↗ ${esc(lk.domain)}</span>
                </a>
              `).join("")}
            </div>
          </div>` : ""}

          <!-- Inline Metrics Strip -->
          ${stats.length ? `
          <div class="flex flex-wrap gap-2 mb-3">
            ${stats.map(s => `
              <div class="inline-flex items-baseline gap-1.5 px-2.5 py-1 rounded bg-[var(--background)] border border-[var(--border)]">
                <span class="dd-mono text-xs font-bold dd-accent">${esc(s.value)}</span>
                ${s.label ? `<span class="text-[11px] text-[var(--muted-foreground)]">${esc(s.label)}</span>` : ""}
              </div>
            `).join("")}
          </div>` : ""}

          <!-- Crisp Technical Summary -->
          <div class="text-[14px] leading-relaxed mb-3">${st.tldr_html}</div>

          ${st.why_html ? `
          <div class="px-3 py-2 rounded bg-[var(--background)] border-l-2 border-[#4f46e5] text-xs leading-relaxed text-[var(--muted-foreground)] mb-3">
            <span class="dd-mono uppercase tracking-wider text-[10px] font-bold dd-accent mr-1.5">${esc(lens)}:</span>
            ${st.why_html}
          </div>` : ""}

          <!-- Expandable Technical Details -->
          ${st.details_html && isOpen ? `
          <div class="mt-3 pt-3 border-t border-[var(--border)] dd-prose text-[13.5px] leading-relaxed">
            ${st.pull_quote ? `<blockquote class="mb-3 pl-3 border-l-2 border-[var(--border)] italic text-[var(--muted-foreground)]">&ldquo;${esc(st.pull_quote)}&rdquo;</blockquote>` : ""}
            ${st.details_html}
          </div>` : ""}

          <!-- Secondary Reporting / Analysis Links -->
          ${secondary.length ? `
          <div class="mt-3 pt-2.5 border-t border-[var(--border)] flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
            <span class="dd-mono uppercase text-[10px] text-[var(--muted-foreground)]">Coverage:</span>
            ${secondary.map(lk => `
              <a href="${esc(lk.url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 hover:underline">
                <span class="dd-mono text-[10px] dd-accent">[${lk._num}]</span>
                <span class="bs-link">${esc(lk.label)}</span>
                <span class="dd-mono text-[10px] text-[var(--muted-foreground)]">(${esc(lk.domain)})</span>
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
    hk.innerHTML = `<span class="dd-mono font-bold text-[var(--foreground)] mr-1.5">housekeeping:</span>${ed.housekeeping_html}`;
  } else {
    hk.classList.add("hidden");
  }

  // Update Expand All label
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
