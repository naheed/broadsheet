/* Broadsheet — Smart Brevity v1.3.0 Client Controller */

const STORE_KEY = "broadsheet_smart_brevity_v13";

function loadState() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const persisted = loadState();
const state = {
  issueIdx: 0,
  query: "",
  savedOnly: false,
  expanded: new Set(),
  bookmarks: new Set(Array.isArray(persisted.bookmarks) ? persisted.bookmarks : []),
  done: new Set(Array.isArray(persisted.done) ? persisted.done : [])
};

function saveState() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      bookmarks: [...state.bookmarks],
      done: [...state.done]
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

function countWords(stories) {
  let total = 0;
  stories.forEach(s => {
    const txt = `${s.headline} ${stripTags(s.tldr_html)} ${stripTags(s.why_html)}`;
    total += txt.trim().split(/\s+/).filter(Boolean).length;
  });
  return total;
}

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) return;
  const ed = editions[state.issueIdx];
  const lens = MAGAZINE_DATA.reader_lens || "Strategic Lens";

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">No. ${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("issueDate").textContent = `${ed.date_short} · Morning Brief`;
  document.getElementById("footerBrand").textContent = `${MAGAZINE_DATA.publication || "BROADSHEET"} · SMART BREVITY`;
  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
  const sBtn = document.getElementById("savedBtn");
  sBtn.setAttribute("aria-pressed", String(state.savedOnly));
  sBtn.style.borderColor = state.savedOnly ? "#2563eb" : "";

  const introEl = document.getElementById("issueIntro");
  if (ed.intro_html) {
    introEl.classList.remove("hidden");
    introEl.innerHTML = ed.intro_html;
  } else {
    introEl.classList.add("hidden");
  }

  const q = state.query.trim().toLowerCase();
  const visible = ed.stories.filter(st => {
    if (state.savedOnly && !state.bookmarks.has(sid(ed, st))) return false;
    if (q) {
      const hay = `${st.headline} ${st.rubric} ${stripTags(st.tldr_html)} ${stripTags(st.why_html)} ${stripTags(st.details_html)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const skimWords = countWords(visible);
  const skimMins = Math.max(1, Math.round(skimWords / 220));
  document.getElementById("wordTimerBadge").textContent = `${skimWords} words · ${skimMins} min skim`;
  document.getElementById("footerCount").textContent = `${visible.length} stories · ${(ed.sources || []).length} sources`;

  document.getElementById("jumpPills").innerHTML = visible.map(st => `
    <a href="#sb-${ed.issue_number}-${st.number}" class="text-xs px-2.5 py-1 rounded-full bg-[var(--card)] border border-[var(--border)] hover:opacity-80">
      <span class="font-bold sb-accent mr-1">${st.number}.</span>${esc(st.rubric)}
    </a>
  `).join("");

  const container = document.getElementById("storiesContainer");
  if (!visible.length) {
    container.innerHTML = `<div class="p-8 text-center rounded-xl border border-[var(--border)] bg-[var(--card)] text-sm text-[var(--muted-foreground)]">No dispatches match your filter.</div>`;
  } else {
    container.innerHTML = visible.map(st => {
      const id = sid(ed, st);
      const isOpen = state.expanded.has(id);
      const isSaved = state.bookmarks.has(id);
      const isDone = state.done.has(id);
      const marker = SPOT_SVGS[st.motif] || "◆";
      const stats = (st.stats && st.stats.length)
        ? st.stats
        : (st.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));

      return `
        <article id="sb-${ed.issue_number}-${st.number}" class="scroll-mt-16 rounded-xl border border-[var(--border)] bg-[var(--card)] p-5 transition-opacity ${isDone ? "opacity-65" : ""}">
          <!-- Beat Kicker + Quick Actions -->
          <div class="flex items-center justify-between gap-2 mb-2 text-xs">
            <span class="font-bold uppercase tracking-wider sb-accent">${marker} ${st.number} · ${esc(st.rubric)}</span>
            <div class="flex items-center gap-2.5 text-[var(--muted-foreground)]">
              <button data-bookmark="${id}" class="cursor-pointer ${isSaved ? "sb-accent font-semibold" : ""}">${isSaved ? "★ Saved" : "☆ Save"}</button>
              <button data-done="${id}" class="cursor-pointer">${isDone ? "✓ Done" : "Done"}</button>
            </div>
          </div>

          <!-- Bold Punchy Headline -->
          <h2 class="text-xl sm:text-[1.4rem] font-extrabold tracking-tight leading-snug mb-3.5">${esc(st.headline)}</h2>

          <!-- Smart Brevity Structured Bullets -->
          <ul class="space-y-3 text-[15px] leading-relaxed">
            <li class="flex gap-2.5">
              <span class="sb-accent font-bold shrink-0">•</span>
              <div><strong class="font-bold text-[var(--foreground)]">The big picture:</strong> ${st.tldr_html}</div>
            </li>

            ${st.why_html ? `
            <li class="flex gap-2.5">
              <span class="sb-accent font-bold shrink-0">•</span>
              <div><strong class="font-bold text-[var(--foreground)]">Why it matters (${esc(lens)}):</strong> ${st.why_html}</div>
            </li>` : ""}

            ${stats.length ? `
            <li class="flex gap-2.5">
              <span class="sb-accent font-bold shrink-0">•</span>
              <div class="w-full">
                <strong class="font-bold text-[var(--foreground)]">By the numbers:</strong>
                <div class="mt-2 grid grid-cols-1 sm:grid-cols-3 gap-2">
                  ${stats.map(s => `
                    <div class="px-3 py-2 rounded-lg bg-[var(--background)] border border-[var(--border)]">
                      <div class="text-base font-extrabold tracking-tight">${esc(s.value)}</div>
                      ${s.label ? `<div class="text-[11px] uppercase tracking-wider text-[var(--muted-foreground)] mt-0.5 leading-tight">${esc(s.label)}</div>` : ""}
                    </div>
                  `).join("")}
                </div>
              </div>
            </li>` : ""}
          </ul>

          <!-- 1-Tap Go Deeper Drawer -->
          ${st.details_html ? `
          <div class="mt-4 pt-3.5 border-t border-[var(--border)]">
            <button data-toggle="${id}" aria-expanded="${isOpen}" class="w-full flex items-center justify-between text-xs font-bold uppercase tracking-wider sb-accent cursor-pointer py-1">
              <span>${isOpen ? "Hide details" : `Go deeper (${st.read_minutes} min · ${(st.links || []).length} source${(st.links || []).length === 1 ? "" : "s"})`}</span>
              <span>${isOpen ? "▲" : "▼"}</span>
            </button>
            ${isOpen ? `
            <div class="mt-3 pt-3 border-t border-[var(--border)] sb-depth text-sm leading-relaxed">
              ${st.pull_quote ? `
              <blockquote class="mb-3 pl-3 border-l-2 border-[var(--link)] italic text-[var(--muted-foreground)]">
                &ldquo;${esc(st.pull_quote)}&rdquo;
              </blockquote>` : ""}
              ${st.details_html}
              ${(st.links || []).length ? `
              <div class="mt-3.5 pt-2.5 border-t border-[var(--border)] space-y-1.5 text-xs">
                ${st.links.map((l, i) => `
                  <a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" class="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[var(--background)] border border-[var(--border)] hover:opacity-85">
                    <span class="truncate"><span class="font-mono-meta sb-accent mr-1">[${l.index || (i + 1)}]</span><span class="bs-link font-medium">${esc(l.label)}</span></span>
                    <span class="flex items-center gap-1.5 shrink-0">
                      ${l.role ? `<span class="text-[10px] uppercase font-bold px-1.5 py-0.5 rounded ${/^(primary|paper)$/i.test(l.role) ? "sb-accent-bg text-white" : "border border-[var(--border)] text-[var(--muted-foreground)]"}">${esc(l.role)}</span>` : ""}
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

  const hk = document.getElementById("housekeepingBox");
  if (ed.housekeeping_html) {
    hk.classList.remove("hidden");
    hk.innerHTML = `<strong class="text-[var(--foreground)] mr-1.5">Housekeeping:</strong>${ed.housekeeping_html}`;
  } else {
    hk.classList.add("hidden");
  }

  wireEvents();
}

function wireEvents() {
  document.querySelectorAll("[data-toggle]").forEach(btn => btn.addEventListener("click", () => {
    const id = btn.dataset.toggle;
    state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
    render();
  }));
  document.querySelectorAll("[data-bookmark]").forEach(btn => btn.addEventListener("click", () => {
    const id = btn.dataset.bookmark;
    state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
    saveState(); render();
  }));
  document.querySelectorAll("[data-done]").forEach(btn => btn.addEventListener("click", () => {
    const id = btn.dataset.done;
    state.done.has(id) ? state.done.delete(id) : state.done.add(id);
    saveState(); render();
  }));
}

document.getElementById("issueSelect").addEventListener("change", e => {
  state.issueIdx = Number(e.target.value);
  state.expanded.clear();
  window.scrollTo({ top: 0, behavior: "smooth" });
  render();
});
document.getElementById("searchInput").addEventListener("input", e => {
  state.query = e.target.value;
  render();
});
document.getElementById("savedBtn").addEventListener("click", () => {
  state.savedOnly = !state.savedOnly;
  render();
});

render();
