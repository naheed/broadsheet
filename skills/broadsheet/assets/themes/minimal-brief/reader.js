/* Broadsheet — Minimal Brief v1.1.0 Client Controller
 * Fixes beat-filter sync across TOC, header item counter, footer source index, and scroll reset.
 */

const STORE_KEY = "broadsheet_minimal_brief_v11";

function loadState() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const persisted = loadState();
const state = {
  issueIdx: 0,
  query: "",
  rubric: "ALL",
  savedOnly: false,
  expandAll: false,
  expanded: new Set(),
  bookmarks: new Set(Array.isArray(persisted.bookmarks) ? persisted.bookmarks : []),
  read: new Set(Array.isArray(persisted.read) ? persisted.read : [])
};

function saveState() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      bookmarks: [...state.bookmarks],
      read: [...state.read]
    }));
  } catch {}
}

function sid(ed, st) { return `${ed.issue_number}:${st.number}`; }

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

function stripTags(s) { return String(s || "").replace(/<[^>]+>/g, " "); }

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) return;
  const ed = editions[state.issueIdx];
  const lens = MAGAZINE_DATA.reader_lens || "Strategic Lens";

  // Filter stories first so TOC, header counter, and source footer all stay 100% in sync!
  const q = state.query.trim().toLowerCase();
  const visible = ed.stories.filter(st => {
    if (state.savedOnly && !state.bookmarks.has(sid(ed, st))) return false;
    if (state.rubric !== "ALL" && st.rubric !== state.rubric) return false;
    if (q) {
      const hay = `${st.headline} ${st.rubric} ${stripTags(st.tldr_html)} ${stripTags(st.why_html)} ${stripTags(st.details_html)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const isFiltered = state.rubric !== "ALL" || state.savedOnly || Boolean(q);
  const visMinutes = Math.max(0, visible.reduce((sum, s) => sum + (s.read_minutes || 1), 0));

  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("pubSubtitle").textContent = MAGAZINE_DATA.subtitle || "";
  document.getElementById("issueDateline").textContent = isFiltered
    ? `NO. ${ed.issue_number} · ${ed.date_short.toUpperCase()} · ${visible.length} OF ${ed.story_count} ITEMS · ${visMinutes} MIN`
    : `NO. ${ed.issue_number} · ${ed.date_short.toUpperCase()} · ${ed.story_count} ITEMS · ${ed.total_read_minutes} MIN`;

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">No. ${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
  const savedBtn = document.getElementById("savedOnlyBtn");
  savedBtn.style.borderColor = state.savedOnly ? "var(--primary)" : "";
  savedBtn.setAttribute("aria-pressed", String(state.savedOnly));

  const expAllBtn = document.getElementById("toggleAllDetails");
  expAllBtn.textContent = state.expandAll ? "Collapse All" : "Expand All";
  expAllBtn.setAttribute("aria-pressed", String(state.expandAll));

  // Beat filter chips
  const rubrics = ["ALL", ...new Set(ed.stories.map(s => s.rubric))];
  const chipHtml = rubrics.map(r => {
    const active = state.rubric === r;
    return `<button data-rubric="${esc(r)}" aria-pressed="${active}" class="px-2 py-1 rounded text-[11px] font-medium border cursor-pointer ${active ? "bg-[var(--primary)] text-[var(--primary-foreground)] border-transparent" : "bg-[var(--card)] text-[var(--muted-foreground)] border-[var(--border)]"}">${esc(r)}</button>`;
  }).join("");
  document.getElementById("rubricFilters").innerHTML = chipHtml;
  document.getElementById("mobileRubricFilters").innerHTML = chipHtml;

  // Synchronized Sidebar TOC (only visible stories)
  document.getElementById("tocCount").textContent = isFiltered ? `${visible.length}/${ed.story_count}` : `${ed.story_count}`;
  document.getElementById("sidebarToc").innerHTML = visible.length
    ? visible.map(st => `
        <a href="#brief-${ed.issue_number}-${st.number}" class="block py-1 text-[var(--muted-foreground)] hover:text-[var(--foreground)] transition-colors leading-snug">
          <span class="font-mono-meta opacity-60 mr-1">${String(st.number).padStart(2, "0")}</span>
          ${esc(st.headline)}
        </a>
      `).join("")
    : `<div class="text-[var(--muted-foreground)] italic">No matching stories</div>`;

  // Intro
  const introEl = document.getElementById("issueIntroWrap");
  if (ed.intro_html && !isFiltered) {
    introEl.classList.remove("hidden");
    introEl.innerHTML = `<span class="font-semibold uppercase tracking-wider text-[10px] mr-2 text-[var(--foreground)]">Editor&rsquo;s Note</span>${ed.intro_html}`;
  } else {
    introEl.classList.add("hidden");
  }

  // Main Story Cards
  const container = document.getElementById("storiesContainer");
  if (!visible.length) {
    container.innerHTML = `<div class="p-8 text-center rounded-lg border border-[var(--border)] bg-[var(--card)] text-sm text-[var(--muted-foreground)]">
      No stories match the active filter.
      <button id="resetFiltersBtn" class="ml-2 underline text-[var(--foreground)] cursor-pointer">Reset filters</button>
    </div>`;
  } else {
    container.innerHTML = visible.map(st => {
      const id = sid(ed, st);
      const isOpen = state.expandAll || state.expanded.has(id);
      const isSaved = state.bookmarks.has(id);
      const isRead = state.read.has(id);
      const icon = SPOT_SVGS[st.motif] || SPOT_SVGS.monocle || "";
      const stats = (st.stats && st.stats.length)
        ? st.stats
        : (st.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));

      return `
        <article id="brief-${ed.issue_number}-${st.number}" class="scroll-mt-20 rounded-lg border border-[var(--border)] bg-[var(--card)] p-5 transition-opacity ${isRead ? "opacity-70" : ""}">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-2 text-xs">
            <div class="flex items-center gap-2 text-[var(--primary)] font-semibold uppercase tracking-wider text-[11px]">
              ${icon}
              <span>${String(st.number).padStart(2, "0")} · ${esc(st.rubric)}</span>
            </div>
            <div class="flex items-center gap-2.5 text-[var(--muted-foreground)] text-xs">
              <span class="font-mono-meta">${st.read_minutes}m</span>
              <button data-bookmark="${id}" class="cursor-pointer hover:text-[var(--foreground)] ${isSaved ? "text-[var(--primary)] font-semibold" : ""}">${isSaved ? "★ Saved" : "☆ Save"}</button>
              <button data-read="${id}" class="cursor-pointer hover:text-[var(--foreground)]">${isRead ? "✓ Read" : "Done"}</button>
            </div>
          </div>

          <h2 class="text-lg sm:text-xl font-bold tracking-tight leading-snug mb-2.5">${esc(st.headline)}</h2>

          ${stats.length ? `
          <div class="flex flex-wrap gap-2 mb-3">
            ${stats.map(s => `
              <span class="inline-flex items-baseline gap-1.5 px-2.5 py-1 rounded bg-[var(--background)] border border-[var(--border)] text-xs">
                <strong class="font-mono-meta font-semibold text-[var(--foreground)]">${esc(s.value)}</strong>
                ${s.label ? `<span class="text-[10px] uppercase tracking-wider text-[var(--muted-foreground)]">${esc(s.label)}</span>` : ""}
              </span>
            `).join("")}
          </div>` : ""}

          <div class="brief-prose text-sm text-[var(--foreground)] leading-relaxed">
            <p>${st.tldr_html}</p>
          </div>

          ${st.why_html ? `
          <div class="mt-3.5 pl-3.5 border-l-2 border-[var(--primary)] py-1 text-sm text-[var(--muted-foreground)]">
            <div class="text-[11px] font-semibold uppercase tracking-wider text-[var(--primary)] mb-1">Why It Matters · ${esc(lens)}</div>
            <p class="leading-relaxed">${st.why_html}</p>
          </div>` : ""}

          ${st.details_html ? `
          <div class="mt-4 pt-3 border-t border-[var(--border)]">
            <button data-toggle-detail="${id}" aria-expanded="${isOpen}" class="text-xs font-medium text-[var(--primary)] hover:underline cursor-pointer">
              ${isOpen ? "Hide full details ▲" : `Read in depth & ${(st.links || []).length} source${(st.links || []).length === 1 ? "" : "s"} ▼`}
            </button>
            ${isOpen ? `
            <div class="mt-3 brief-prose text-sm leading-relaxed text-[var(--foreground)]">
              ${st.pull_quote ? `
              <blockquote class="my-3 px-3.5 py-2.5 rounded bg-[var(--background)] border-l-2 border-[var(--link)] italic text-sm">
                &ldquo;${esc(st.pull_quote)}&rdquo;
              </blockquote>` : ""}
              ${st.details_html}
              ${(st.links || []).length ? `
              <div class="mt-3.5 pt-2.5 border-t border-[var(--border)] grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                ${st.links.map((l, i) => `
                  <a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[var(--background)] border border-[var(--border)] hover:opacity-85">
                    <span class="truncate"><span class="font-mono-meta text-[10px] text-[var(--link)] mr-1">[${l.index || (i + 1)}]</span><span class="bs-link">${esc(l.label)}</span></span>
                    <span class="flex items-center gap-1.5 shrink-0">
                      ${l.role ? `<span class="text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded font-semibold ${/^(primary|paper)$/i.test(l.role) ? "bg-[var(--primary)] text-[var(--primary-foreground)]" : "border border-[var(--border)] text-[var(--muted-foreground)]"}">${esc(l.role)}</span>` : ""}
                      <span class="font-mono-meta text-[10px] text-[var(--muted-foreground)]">${esc(l.domain)}</span>
                    </span>
                  </a>
                `).join("")}
              </div>` : ""}
            </div>` : ""}
          </div>` : ""}
        </article>
      `;
    }).join("");
  }

  // Housekeeping & Synchronized Footer Sources (filtered to visible stories!)
  const hk = document.getElementById("housekeepingBox");
  if (ed.housekeeping_html && !isFiltered) {
    hk.classList.remove("hidden");
    hk.innerHTML = `<strong class="uppercase tracking-wider text-[10px] mr-2 text-[var(--foreground)]">Notes</strong>${ed.housekeeping_html}`;
  } else {
    hk.classList.add("hidden");
  }

  const visibleNums = new Set(visible.map(s => String(s.number)));
  const visibleSources = (ed.sources || []).filter(s => !isFiltered || visibleNums.has(String(s.story_number)));
  document.getElementById("sourceCount").textContent = isFiltered
    ? `${visibleSources.length} of ${(ed.sources || []).length} links`
    : `${visibleSources.length} links`;
  document.getElementById("sourceGrid").innerHTML = visibleSources.map(s => {
    const sn = Number.parseInt(s.story_number, 10);
    const snText = Number.isFinite(sn) && sn >= 0 ? String(sn).padStart(2, "0") : "";
    const idx = Number.parseInt(s.index, 10);
    const idxText = Number.isFinite(idx) && idx > 0 ? `[${idx}]` : "";
    return `
    <a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between gap-2 p-2.5 rounded border border-[var(--border)] bg-[var(--card)] hover:opacity-85">
      <span class="truncate font-medium">
        <span class="font-mono-meta text-[10px] text-[var(--muted-foreground)] mr-1.5">${snText}${idxText}</span>
        ${esc(s.label)}
      </span>`;
  }).map((prefix, i) => {
    const s = visibleSources[i];
    return `${prefix}
      <span class="flex items-center gap-1.5 shrink-0">
        ${s.role ? `<span class="text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded font-semibold ${/^(primary|paper)$/i.test(s.role) ? "bg-[var(--primary)] text-[var(--primary-foreground)]" : "border border-[var(--border)] text-[var(--muted-foreground)]"}">${esc(s.role)}</span>` : ""}
        <span class="font-mono-meta text-[11px] text-[var(--muted-foreground)]">${esc(s.domain)}</span>
      </span>
    </a>
  `;
  }).join("");

  wireEvents();
}

function wireEvents() {
  document.querySelectorAll("[data-rubric]").forEach(btn => {
    btn.addEventListener("click", () => {
      state.rubric = btn.dataset.rubric;
      window.scrollTo({ top: 0, behavior: "smooth" });
      render();
    });
  });
  document.querySelectorAll("[data-bookmark]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.bookmark;
      state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
      saveState();
      render();
    });
  });
  document.querySelectorAll("[data-read]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.read;
      state.read.has(id) ? state.read.delete(id) : state.read.add(id);
      saveState();
      render();
    });
  });
  document.querySelectorAll("[data-toggle-detail]").forEach(btn => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.toggleDetail;
      if (state.expandAll) {
        state.expandAll = false;
        state.expanded.clear();
      } else {
        state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
      }
      render();
    });
  });
  const resetBtn = document.getElementById("resetFiltersBtn");
  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      state.rubric = "ALL";
      state.savedOnly = false;
      state.query = "";
      document.getElementById("searchInput").value = "";
      render();
    });
  }
}

document.getElementById("issueSelect").addEventListener("change", e => {
  state.issueIdx = Number(e.target.value);
  state.rubric = "ALL";
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});
document.getElementById("searchInput").addEventListener("input", e => {
  state.query = e.target.value;
  render();
});
document.getElementById("toggleAllDetails").addEventListener("click", () => {
  state.expandAll = !state.expandAll;
  if (!state.expandAll) state.expanded.clear();
  render();
});
document.getElementById("savedOnlyBtn").addEventListener("click", () => {
  state.savedOnly = !state.savedOnly;
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});

render();
