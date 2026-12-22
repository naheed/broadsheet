/* Broadsheet — New Yorker Editorial Theme Client Controller */

const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"];
const STORE_KEY = "broadsheet_ny_reader_v1";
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
  activeStoryFocus: 0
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
  const stickyParent = document.getElementById("stickyBg").parentElement;
  if (state.paper === "print") {
    document.body.setAttribute("data-paper", "print");
    stickyParent.style.background = "rgba(250, 247, 240, 0.94)";
  } else {
    document.body.removeAttribute("data-paper");
    stickyParent.style.background = "color-mix(in srgb, var(--background) 92%, transparent)";
  }
  const lbl = state.paper === "print" ? "Auto Theme" : "Print Paper";
  const pBtn = document.getElementById("paperToggleBtn");
  const mpBtn = document.getElementById("mobilePaperBtn");
  if (pBtn) pBtn.textContent = lbl;
  if (mpBtn) mpBtn.textContent = lbl;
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
    btn.style.background = active ? "color-mix(in srgb, currentColor 12%, transparent)" : "transparent";
    btn.style.fontWeight = active ? "600" : "400";
  });
  const badge = document.getElementById("savedCountBadge");
  if (badge) badge.textContent = String(state.bookmarks.size);
  const mBrief = document.getElementById("mobileBriefBtn");
  if (mBrief) mBrief.textContent = state.mode === "brief" ? "Full" : "Brief";
}

function renderStoryCard(edition, story, index, isLead, showIssueTag) {
  const sid = storyId(edition, story);
  const roman = ROMAN[story.number - 1] || String(story.number);
  const isBookmarked = state.bookmarks.has(sid);
  const isRead = state.readStories.has(sid);
  const briefCollapsed = state.mode === "brief" && !state.expandedInBrief.has(sid);
  const motifSvg = SPOT_SVGS[story.motif] || SPOT_SVGS.monocle || "";
  const lensLabel = MAGAZINE_DATA.reader_lens || "Strategic Lens";

  const figuresHtml = (story.key_figures || []).length
    ? `<div class="flex flex-wrap items-center ${isLead ? "justify-center" : "justify-start"} gap-2 mt-4">
        ${story.key_figures.map(fig => `
          <span class="font-mono-meta text-[11px] px-2.5 py-0.5 rounded-full border border-[var(--border)] paper-hairline text-[var(--muted-foreground)] paper-muted">
            ${escapeHtml(fig)}
          </span>`).join("")}
       </div>`
    : "";

  const sourcesDrawer = (story.links || []).length
    ? `<details class="mt-6 pt-4 border-t border-[var(--border)] paper-hairline group">
        <summary class="cursor-pointer list-none flex items-center justify-between font-kicker uppercase tracking-[0.16em] text-[11px] text-[var(--muted-foreground)] paper-muted hover:opacity-80">
          <span>Sources Cited in This Dispatch (${story.links.length})</span>
          <span class="group-open:rotate-180 transition-transform">&#9662;</span>
        </summary>
        <ul class="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
          ${story.links.map(lk => `
            <li class="flex items-baseline justify-between gap-2 py-1 border-b border-[var(--border)] paper-hairline" style="border-style: dotted;">
              <a href="${escapeHtml(lk.url)}" target="_blank" rel="noopener noreferrer" class="bs-link truncate font-editorial">${escapeHtml(lk.label)}</a>
              <span class="font-mono-meta text-[10px] text-[var(--muted-foreground)] paper-muted shrink-0">${escapeHtml(lk.domain)}</span>
            </li>`).join("")}
        </ul>
      </details>`
    : "";

  const divider = index > 0
    ? `<div class="flex items-center justify-center gap-4 my-2 opacity-60" aria-hidden="true">
        <span class="h-px flex-1 max-w-[140px]" style="background: color-mix(in srgb, currentColor 25%, transparent);"></span>
        <span class="font-serif text-lg bs-accent">&#10086;</span>
        <span class="h-px flex-1 max-w-[140px]" style="background: color-mix(in srgb, currentColor 25%, transparent);"></span>
       </div>`
    : "";

  return `
    ${divider}
    <article id="story-${edition.issue_number}-${story.number}" data-story-card class="scroll-mt-20 transition-opacity ${isRead ? "opacity-75" : ""}">
      <header class="${isLead ? "text-center max-w-3xl mx-auto mb-7" : "mb-6"}">
        <div class="flex flex-wrap items-center ${isLead ? "justify-center" : "justify-between"} gap-x-3 gap-y-1 mb-2.5">
          <div class="flex items-center gap-2 font-kicker uppercase tracking-[0.2em] text-[11px] bs-accent font-semibold">
            <span>${roman}</span>
            <span class="opacity-40">&middot;</span>
            <span>${escapeHtml(story.rubric)}</span>
            ${showIssueTag ? `<span class="opacity-40">&middot;</span><span class="text-[var(--muted-foreground)] paper-muted font-normal">NO. ${edition.issue_number} (${escapeHtml(edition.date_short)})</span>` : ""}
          </div>
          <div class="flex items-center gap-2 text-[11px] font-kicker uppercase tracking-wider text-[var(--muted-foreground)] paper-muted ${isLead ? "w-full justify-center mt-1" : ""}">
            <span>${story.read_minutes} min read</span>
            <span>&middot;</span>
            <button data-bookmark="${sid}" class="hover:opacity-100 cursor-pointer ${isBookmarked ? "bs-accent font-semibold" : "opacity-75"}">${isBookmarked ? "&#9733; Saved" : "&#9734; Save"}</button>
            <span>&middot;</span>
            <button data-mark-read="${sid}" class="hover:opacity-100 cursor-pointer ${isRead ? "font-semibold" : "opacity-75"}">${isRead ? "&#10003; Read" : "Mark Read"}</button>
          </div>
        </div>

        <h2 class="font-masthead font-normal tracking-tight leading-[1.12] ${isLead ? "text-3xl sm:text-5xl" : "text-2xl sm:text-[2.1rem]"}">
          ${escapeHtml(story.headline)}
        </h2>

        ${figuresHtml}
        ${isLead && motifSvg ? `<div class="mt-6 mb-2 opacity-85">${motifSvg}</div>` : ""}
      </header>

      <div class="article-prose font-editorial">
        <div class="${isLead ? "max-w-3xl mx-auto" : ""}">
          <div class="font-kicker uppercase tracking-[0.18em] text-[11px] text-[var(--muted-foreground)] paper-muted mb-2">
            The Brief &mdash; What&rsquo;s the TL;DR
          </div>
          <p class="bs-dropcap text-inherit leading-[1.78]">
            ${story.tldr_html}
          </p>
        </div>

        ${story.why_html ? `
        <aside class="${isLead ? "max-w-3xl mx-auto" : ""} my-7 px-5 sm:px-7 py-5 border-t-2 border-b border-[var(--border)] paper-hairline paper-surface relative" style="background: color-mix(in srgb, currentColor 3.5%, transparent);">
          <div class="flex items-center justify-between gap-2 mb-2">
            <span class="font-kicker uppercase tracking-[0.2em] text-[11px] bs-accent font-semibold">Why It Matters &middot; ${escapeHtml(lensLabel)}</span>
            ${!isLead && motifSvg ? `<span class="opacity-70 hidden sm:inline-block scale-75 origin-right">${motifSvg}</span>` : ""}
          </div>
          <p class="font-editorial italic text-[1.03em] leading-[1.72] text-inherit">
            ${story.why_html}
          </p>
        </aside>` : ""}

        ${story.details_html ? (briefCollapsed ? `
          <div class="${isLead ? "max-w-3xl mx-auto" : ""} mt-4">
            <button data-expand-brief="${sid}" class="font-kicker uppercase tracking-[0.16em] text-xs bs-accent hover:underline cursor-pointer">
              Read Full Dispatch &amp; Sources (${(story.links || []).length}) &#8594;
            </button>
          </div>
        ` : `
          <div class="mt-6">
            <div class="flex items-center justify-between mb-3">
              <span class="font-kicker uppercase tracking-[0.18em] text-[11px] text-[var(--muted-foreground)] paper-muted">In Depth &mdash; More Details</span>
              ${state.mode === "brief" ? `<button data-expand-brief="${sid}" class="font-kicker uppercase tracking-wider text-[11px] underline cursor-pointer text-[var(--muted-foreground)] paper-muted">Collapse</button>` : ""}
            </div>
            <div class="bs-columns text-inherit leading-[1.76]">
              ${story.details_html}
            </div>
            ${sourcesDrawer}
          </div>
        `) : ""}
      </div>
    </article>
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
  document.getElementById("pubWordmark").textContent = pub;
  document.getElementById("pubSubtitle").textContent = MAGAZINE_DATA.subtitle || "";
  document.getElementById("colophonBrand").textContent = `${pub} · NEW YORKER THEME`;
  document.getElementById("issueVolMeta").textContent = `VOL. I · NO. ${edition.issue_number}`;
  document.getElementById("issueDateMeta").textContent = edition.date_display;
  document.getElementById("issueReadMeta").textContent = `${edition.story_count} DISPATCHES · ${edition.total_read_minutes} MIN READ`;

  const nav = document.getElementById("sectionNav");
  nav.innerHTML = edition.stories.map(st => {
    const rom = ROMAN[st.number - 1] || st.number;
    return `<a href="#story-${edition.issue_number}-${st.number}" class="hover:opacity-100 opacity-80 transition-opacity"><span class="bs-accent mr-1">${rom}.</span>${escapeHtml(st.rubric)}</a>`;
  }).join("") + `<a href="#colophonSection" class="hover:opacity-100 opacity-70">Sources (${edition.source_count || 0})</a>`;

  const introWrap = document.getElementById("issueIntroWrap");
  if (edition.intro_html && !state.query && state.mode !== "saved") {
    introWrap.classList.remove("hidden");
    document.getElementById("issueIntroText").innerHTML = edition.intro_html;
  } else {
    introWrap.classList.add("hidden");
  }

  const container = document.getElementById("storiesContainer");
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

    if (!hits.length) {
      container.innerHTML = `<div class="text-center py-14 font-editorial italic text-[var(--muted-foreground)] paper-muted">No dispatches matched your search across the loaded archive.</div>`;
    } else {
      container.innerHTML = hits.map((h, i) => renderStoryCard(h.ed, h.st, i, false, true)).join("");
    }
  } else if (state.mode === "saved") {
    searchBanner.classList.add("hidden");
    const saved = [];
    editions.forEach(ed => {
      ed.stories.forEach(st => {
        if (state.bookmarks.has(storyId(ed, st))) saved.push({ ed, st });
      });
    });
    if (!saved.length) {
      container.innerHTML = `<div class="text-center py-14 max-w-md mx-auto">
        <div class="font-masthead text-2xl mb-2">Your Reading Clippings</div>
        <p class="font-editorial italic text-sm text-[var(--muted-foreground)] paper-muted">Click “Save” on any dispatch to clip it here for later review.</p>
      </div>`;
    } else {
      container.innerHTML = saved.map((h, i) => renderStoryCard(h.ed, h.st, i, false, true)).join("");
    }
  } else {
    searchBanner.classList.add("hidden");
    container.innerHTML = edition.stories
      .map((st, idx) => renderStoryCard(edition, st, idx, idx === 0, false))
      .join("");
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
        <span>Dispatch ${escapeHtml(src.story_number || "")}</span>
        <span class="font-mono-meta truncate max-w-[140px]">${escapeHtml(src.domain)}</span>
      </div>
      <div class="font-editorial text-sm leading-snug line-clamp-2">${escapeHtml(src.label)}</div>
    </a>
  `).join("");

  wireStoryButtons();
  updateScrollProgress();
}

function wireStoryButtons() {
  document.querySelectorAll("[data-bookmark]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.bookmark;
      if (state.bookmarks.has(id)) state.bookmarks.delete(id);
      else state.bookmarks.add(id);
      saveState();
      render();
    });
  });

  document.querySelectorAll("[data-mark-read]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.markRead;
      if (state.readStories.has(id)) state.readStories.delete(id);
      else state.readStories.add(id);
      saveState();
      render();
    });
  });

  document.querySelectorAll("[data-expand-brief]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.expandBrief;
      if (state.expandedInBrief.has(id)) state.expandedInBrief.delete(id);
      else state.expandedInBrief.add(id);
      render();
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
  state.query = "";
  document.getElementById("searchInput").value = "";
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});

document.getElementById("prevIssueBtn").addEventListener("click", () => {
  if (state.issueIdx < MAGAZINE_DATA.editions.length - 1) {
    state.issueIdx++;
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  }
});

document.getElementById("nextIssueBtn").addEventListener("click", () => {
  if (state.issueIdx > 0) {
    state.issueIdx--;
    window.scrollTo({ top: 0, behavior: "smooth" });
    render();
  }
});

document.querySelectorAll(".mode-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    state.mode = btn.dataset.mode;
    state.expandedInBrief.clear();
    render();
  });
});

document.getElementById("mobileBriefBtn").addEventListener("click", () => {
  state.mode = state.mode === "brief" ? "full" : "brief";
  state.expandedInBrief.clear();
  render();
});

document.getElementById("mobileToolsToggle").addEventListener("click", () => {
  document.getElementById("mobileToolsDrawer").classList.toggle("hidden");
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

function togglePaper() {
  state.paper = state.paper === "print" ? "auto" : "print";
  saveState();
  applyTypographyAndPaper();
}
document.getElementById("paperToggleBtn").addEventListener("click", togglePaper);
document.getElementById("mobilePaperBtn").addEventListener("click", togglePaper);

function openSearch() {
  const bar = document.getElementById("searchBar");
  bar.classList.remove("hidden");
  document.getElementById("searchInput").focus();
}

document.getElementById("searchToggleBtn").addEventListener("click", () => {
  const bar = document.getElementById("searchBar");
  if (bar.classList.contains("hidden")) openSearch();
  else {
    bar.classList.add("hidden");
    state.query = "";
    document.getElementById("searchInput").value = "";
    render();
  }
});

document.getElementById("searchClearBtn").addEventListener("click", () => {
  document.getElementById("searchBar").classList.add("hidden");
  state.query = "";
  document.getElementById("searchInput").value = "";
  render();
});

document.getElementById("exitSearchBtn").addEventListener("click", () => {
  state.query = "";
  document.getElementById("searchInput").value = "";
  document.getElementById("mobileSearchInput").value = "";
  document.getElementById("searchBar").classList.add("hidden");
  render();
});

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
      state.query = "";
      document.getElementById("searchBar").classList.add("hidden");
      render();
    }
    return;
  }
  if (e.key === "/") {
    e.preventDefault();
    openSearch();
  } else if (e.key === "b" || e.key === "B") {
    state.mode = state.mode === "brief" ? "full" : "brief";
    state.expandedInBrief.clear();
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
