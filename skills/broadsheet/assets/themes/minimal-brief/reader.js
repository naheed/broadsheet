/* Broadsheet — Minimal Brief Client Controller */

const STORE_KEY = "broadsheet_minimal_brief_v1";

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

  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("pubSubtitle").textContent = MAGAZINE_DATA.subtitle || "";
  document.getElementById("issueDateline").textContent = `NO. ${ed.issue_number} · ${ed.date_short.toUpperCase()} · ${ed.story_count} ITEMS · ${ed.total_read_minutes} MIN`;

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">No. ${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
  document.getElementById("savedOnlyBtn").style.borderColor = state.savedOnly ? "var(--primary)" : "";
  document.getElementById("toggleAllDetails").textContent = state.expandAll ? "Collapse All" : "Expand All";

  // Rubric chips
  const rubrics = ["ALL", ...new Set(ed.stories.map(s => s.rubric))];
  const chipHtml = rubrics.map(r => {
    const active = state.rubric === r;
    return `<button data-rubric="${esc(r)}" class="px-2 py-1 rounded text-[11px] font-medium border cursor-pointer ${active ? "bg-[var(--primary)] text-[var(--primary-foreground)] border-transparent" : "bg-[var(--card)] text-[var(--muted-foreground)] border-[var(--border)]"}">${esc(r)}</button>`;
  }).join("");
  document.getElementById("rubricFilters").innerHTML = chipHtml;
  document.getElementById("mobileRubricFilters").innerHTML = chipHtml;

  // Sidebar TOC
  document.getElementById("sidebarToc").innerHTML = ed.stories.map(st => `
    <a href="#brief-${ed.issue_number}-${st.number}" class="block py-1 text-[var(--muted-foreground)] hover:text-[var(--foreground)] transition-colors leading-snug">
      <span class="font-mono-meta opacity-60 mr-1">${String(st.number).padStart(2, "0")}</span>
      ${esc(st.headline)}
    </a>
  `).join("");

  // Intro
  const introEl = document.getElementById("issueIntroWrap");
  if (ed.intro_html) {
    introEl.classList.remove("hidden");
    introEl.innerHTML = ed.intro_html;
  } else {
    introEl.classList.add("hidden");
  }

  // Filter stories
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

  const container = document.getElementById("storiesContainer");
  if (!visible.length) {
    container.innerHTML = `<div class="p-8 text-center rounded-lg border border-[var(--border)] bg-[var(--card)] text-sm text-[var(--muted-foreground)]">No stories match the active filter.</div>`;
  } else {
    container.innerHTML = visible.map(st => {
      const id = sid(ed, st);
      const isOpen = state.expandAll || state.expanded.has(id);
      const isSaved = state.bookmarks.has(id);
      const isRead = state.read.has(id);
      const icon = SPOT_SVGS[st.motif] || SPOT_SVGS.monocle || "";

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

          ${(st.key_figures || []).length ? `
          <div class="flex flex-wrap gap-1.5 mb-3">
            ${st.key_figures.map(f => `<span class="font-mono-meta text-[11px] px-2 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] text-[var(--foreground)]">${esc(f)}</span>`).join("")}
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
            <button data-toggle-detail="${id}" class="text-xs font-medium text-[var(--primary)] hover:underline cursor-pointer">
              ${isOpen ? "Hide full details ▲" : `Read in depth & ${(st.links || []).length} source${(st.links || []).length === 1 ? "" : "s"} ▼`}
            </button>
            ${isOpen ? `
            <div class="mt-3 brief-prose text-sm leading-relaxed text-[var(--foreground)]">
              ${st.details_html}
              ${(st.links || []).length ? `
              <div class="mt-3 pt-2 border-t border-[var(--border)] flex flex-wrap gap-2 text-xs">
                ${st.links.map(l => `<a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" class="px-2 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] bs-link">${esc(l.label)}</a>`).join("")}
              </div>` : ""}
            </div>` : ""}
          </div>` : ""}
        </article>
      `;
    }).join("");
  }

  // Housekeeping & Sources
  const hk = document.getElementById("housekeepingBox");
  if (ed.housekeeping_html) {
    hk.classList.remove("hidden");
    hk.innerHTML = ed.housekeeping_html;
  } else {
    hk.classList.add("hidden");
  }

  const srcs = ed.sources || [];
  document.getElementById("sourceCount").textContent = `${srcs.length} links`;
  document.getElementById("sourceGrid").innerHTML = srcs.map(s => `
    <a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between gap-2 p-2.5 rounded border border-[var(--border)] bg-[var(--card)] hover:opacity-85">
      <span class="truncate font-medium">${esc(s.label)}</span>
      <span class="font-mono-meta text-[11px] text-[var(--muted-foreground)] shrink-0">${esc(s.domain)}</span>
    </a>
  `).join("");

  wireEvents();
}

function wireEvents() {
  document.querySelectorAll("[data-rubric]").forEach(btn => {
    btn.addEventListener("click", () => {
      state.rubric = btn.dataset.rubric;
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
}

document.getElementById("issueSelect").addEventListener("change", e => {
  state.issueIdx = Number(e.target.value);
  state.rubric = "ALL";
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
  render();
});

render();
