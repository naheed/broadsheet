/* Broadsheet — Salmon Broadsheet v1.3.0 Client Controller */

const STORE_KEY = "broadsheet_salmon_v13";

function loadState() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const persisted = loadState();
const state = {
  issueIdx: 0,
  mode: "broadsheet", // broadsheet | brief | saved
  paper: persisted.paper === "salmon" ? "salmon" : "auto",
  query: "",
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

function applyPaperAndControls() {
  if (state.paper === "salmon") {
    document.body.setAttribute("data-paper", "salmon");
  } else {
    document.body.removeAttribute("data-paper");
  }
  document.querySelectorAll(".paper-btn").forEach(btn => {
    const active = btn.dataset.paperChoice === state.paper;
    btn.style.background = active ? "color-mix(in srgb, currentColor 14%, transparent)" : "transparent";
    btn.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll(".mode-btn").forEach(btn => {
    const active = btn.dataset.mode === state.mode;
    btn.style.background = active ? "color-mix(in srgb, currentColor 14%, transparent)" : "transparent";
    btn.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("savedBadge").textContent = String(state.bookmarks.size);
}

function roleBadge(role) {
  if (!role) return "";
  const primary = /^(primary|paper)$/i.test(role);
  return primary
    ? `<span class="ft-sans text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded ft-claret-bg shrink-0">${esc(role)}</span>`
    : `<span class="ft-sans text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded border border-[var(--border)] ft-hairline text-[var(--muted-foreground)] ft-muted shrink-0">${esc(role)}</span>`;
}

function buildTickerPills(ed, stories) {
  const tickerSec = document.getElementById("kpiTickerSection");
  const tickerWrap = document.getElementById("kpiTickerItems");
  const pills = [];

  // Take 1 flagship stat per story (up to 5 stories); pad only if fewer than 3 stories
  stories.forEach(st => {
    const stats = (st.stats && st.stats.length)
      ? st.stats
      : (st.key_figures || []).slice(0, 1).map(v => ({ value: v, label: st.rubric }));
    if (stats.length) {
      pills.push({ storyNum: st.number, rubric: st.rubric, value: stats[0].value, label: stats[0].label || st.rubric });
    }
  });
  if (pills.length < 3) {
    stories.forEach(st => {
      const stats = st.stats || [];
      if (stats.length > 1 && pills.length < 3) {
        pills.push({ storyNum: st.number, rubric: st.rubric, value: stats[1].value, label: stats[1].label || st.rubric });
      }
    });
  }

  const topPills = pills.slice(0, 5);
  if (!topPills.length) {
    tickerSec.classList.add("hidden");
    return;
  }
  tickerSec.classList.remove("hidden");
  tickerWrap.innerHTML = topPills.map(p => `
    <a href="#ft-${ed.issue_number}-${p.storyNum}" class="inline-flex items-baseline gap-1.5 px-2.5 py-1 rounded border border-[var(--border)] ft-card bg-[var(--card)] hover:opacity-85 whitespace-nowrap shrink-0">
      <span class="ft-mono text-xs font-bold ft-oxford">${esc(p.value)}</span>
      <span class="ft-sans text-[10px] uppercase tracking-wider text-[var(--muted-foreground)] ft-muted">${esc(p.label)}</span>
    </a>
  `).join("");
}

function renderStatsStrip(st) {
  const stats = (st.stats && st.stats.length)
    ? st.stats
    : (st.key_figures || []).slice(0, 3).map(v => ({ value: v, label: "" }));
  if (!stats.length) return "";
  return `
    <div class="grid grid-cols-1 sm:grid-cols-3 gap-2 my-3.5">
      ${stats.map(s => `
        <div class="px-3 py-2 border-t-2 ft-claret-border border-x border-b border-[var(--border)] ft-card bg-[var(--card)]">
          <div class="ft-mono text-lg font-bold leading-tight ft-oxford">${esc(s.value)}</div>
          ${s.label ? `<div class="ft-sans text-[10px] uppercase tracking-wider text-[var(--muted-foreground)] ft-muted mt-0.5 leading-snug">${esc(s.label)}</div>` : ""}
        </div>
      `).join("")}
    </div>
  `;
}

function renderStorySources(st) {
  const links = st.links || [];
  if (!links.length) return "";
  return `
    <div class="mt-4 pt-3 border-t border-[var(--border)] ft-hairline">
      <div class="ft-sans text-[10px] font-bold uppercase tracking-[0.16em] text-[var(--muted-foreground)] ft-muted mb-2">Sources Cited (${links.length})</div>
      <ul class="space-y-1.5 text-xs">
        ${links.map((l, i) => `
          <li class="flex items-center justify-between gap-2">
            <a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" class="bs-link truncate ft-serif">
              <span class="ft-mono text-[10px] ft-claret mr-1">[${l.index || (i + 1)}]</span>${esc(l.label)}
            </a>
            <span class="flex items-center gap-1.5 shrink-0">
              ${roleBadge(l.role)}
              <span class="ft-mono text-[10px] text-[var(--muted-foreground)] ft-muted">${esc(l.domain)}</span>
            </span>
          </li>
        `).join("")}
      </ul>
    </div>
  `;
}

function normText(s) {
  return stripTags(s).toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

function renderLeadArticle(ed, st, lens) {
  const id = sid(ed, st);
  const detailsId = `ft-details-${ed.issue_number}-${st.number}`;
  const isSaved = state.bookmarks.has(id);
  const isBrief = state.mode === "brief";
  const isOpen = !isBrief || state.expanded.has(id);
  const icon = SPOT_SVGS[st.motif] || "";
  const nHead = normText(st.headline);
  const nTldr = normText(st.tldr_html);
  const nDet = normText(st.details_html);
  const hasTldr = Boolean(nTldr && nTldr !== nHead);
  const hasDetails = Boolean(nDet && nDet !== nHead && (!hasTldr || (nDet !== nTldr && !nTldr.includes(nDet))));

  return `
    <article id="ft-${ed.issue_number}-${st.number}" class="scroll-mt-14 pb-7 mb-7 border-b-2 border-current ft-rule">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-2 text-[11px] ft-sans uppercase tracking-[0.16em]">
        <div class="flex items-center gap-2 ft-claret font-bold">
          <span>${icon}</span>
          <span>Lead Dispatch · ${esc(st.rubric)}</span>
        </div>
        <div class="flex items-center gap-3 text-[var(--muted-foreground)] ft-muted">
          <span class="ft-mono">${st.read_minutes} min</span>
          <button data-bookmark="${id}" type="button" aria-pressed="${isSaved}" aria-label="${isSaved ? "Remove bookmark" : "Save dispatch"}" class="cursor-pointer ${isSaved ? "ft-claret font-bold" : ""}">${isSaved ? "★ Saved" : "☆ Save"}</button>
        </div>
      </div>

      <h2 class="ft-masthead font-bold text-2xl sm:text-4xl leading-[1.12] tracking-tight mb-4">${esc(st.headline)}</h2>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div class="lg:col-span-8 ft-serif">
          ${hasTldr
            ? `<p class="text-[17px] leading-relaxed font-medium mb-4">${st.tldr_html}</p>`
            : `<p class="text-sm italic text-[var(--muted-foreground)] ft-muted mb-4">Feed-only entry — open source below for the full article.</p>`}
          ${renderStatsStrip(st)}
          ${st.pull_quote ? `
            <blockquote class="my-4 pl-4 border-l-2 ft-claret-border ft-masthead italic text-lg sm:text-xl leading-snug">
              &ldquo;${esc(st.pull_quote)}&rdquo;
            </blockquote>
          ` : ""}
          ${hasDetails ? (isOpen ? `
            <div id="${detailsId}" class="ft-prose text-[15px] leading-relaxed mt-3">${st.details_html}</div>
            ${isBrief ? `<button data-toggle="${id}" type="button" aria-expanded="true" aria-controls="${detailsId}" class="mt-3 ft-sans text-[11px] uppercase tracking-wider font-bold ft-claret cursor-pointer">Collapse dispatch ▲</button>` : ""}
          ` : `
            <button data-toggle="${id}" type="button" aria-expanded="false" aria-controls="${detailsId}" class="mt-2 ft-sans text-[11px] uppercase tracking-wider font-bold ft-claret cursor-pointer hover:underline">Read full dispatch &amp; ${(st.links || []).length} sources →</button>
          `) : ""}
        </div>

        <aside class="lg:col-span-4 space-y-4 lg:pl-5 lg:border-l ft-column-rule">
          ${st.why_html ? `
            <div class="p-4 border border-[var(--border)] ft-surface bg-[var(--card)]">
              <div class="ft-sans text-[10px] font-bold uppercase tracking-[0.18em] ft-claret mb-1.5">Strategic Impact · ${esc(lens)}</div>
              <p class="ft-serif text-sm leading-relaxed">${st.why_html}</p>
            </div>
          ` : ""}
          ${renderStorySources(st)}
        </aside>
      </div>
    </article>
  `;
}

function renderSecondaryArticle(ed, st, lens) {
  const id = sid(ed, st);
  const detailsId = `ft-details-${ed.issue_number}-${st.number}`;
  const isSaved = state.bookmarks.has(id);
  const isBrief = state.mode === "brief";
  const isOpen = !isBrief || state.expanded.has(id);
  const nHead = normText(st.headline);
  const nTldr = normText(st.tldr_html);
  const nDet = normText(st.details_html);
  const hasTldr = Boolean(nTldr && nTldr !== nHead);
  const hasDetails = Boolean(nDet && nDet !== nHead && (!hasTldr || (nDet !== nTldr && !nTldr.includes(nDet))));

  return `
    <article id="ft-${ed.issue_number}-${st.number}" class="scroll-mt-14 flex flex-col justify-between p-5 border border-[var(--border)] ft-card bg-[var(--card)]">
      <div>
        <div class="flex items-center justify-between gap-2 mb-1.5 text-[10px] ft-sans uppercase tracking-[0.16em]">
          <span class="ft-claret font-bold">${st.number} · ${esc(st.rubric)}</span>
          <div class="flex items-center gap-2 text-[var(--muted-foreground)] ft-muted">
            <span class="ft-mono">${st.read_minutes}m</span>
            <button data-bookmark="${id}" type="button" aria-pressed="${isSaved}" aria-label="${isSaved ? "Remove bookmark" : "Save dispatch"}" class="cursor-pointer ${isSaved ? "ft-claret font-bold" : ""}">${isSaved ? "★" : "☆"}</button>
          </div>
        </div>

        <h3 class="ft-masthead font-bold text-xl leading-snug mb-2.5">${esc(st.headline)}</h3>
        ${hasTldr
          ? `<p class="ft-serif text-sm leading-relaxed mb-3">${st.tldr_html}</p>`
          : `<p class="ft-serif italic text-xs text-[var(--muted-foreground)] ft-muted mb-3">Feed-only entry — open source below for the full article.</p>`}

        ${(st.stats && st.stats.length) ? `
          <div class="flex flex-wrap gap-1.5 mb-3">
            ${st.stats.map(s => `
              <span class="inline-flex items-baseline gap-1 px-2 py-0.5 rounded border border-[var(--border)] ft-hairline text-xs">
                <strong class="ft-mono ft-oxford">${esc(s.value)}</strong>
                ${s.label ? `<span class="ft-sans text-[10px] uppercase text-[var(--muted-foreground)] ft-muted">${esc(s.label)}</span>` : ""}
              </span>
            `).join("")}
          </div>
        ` : ""}

        ${st.why_html ? `
          <div class="my-3 pl-3 border-l-2 ft-claret-border text-xs ft-serif text-[var(--muted-foreground)] ft-muted leading-relaxed">
            <span class="ft-sans uppercase tracking-wider text-[10px] font-bold ft-claret block mb-0.5">${esc(lens)}</span>
            ${st.why_html}
          </div>
        ` : ""}

        ${hasDetails ? (isOpen ? `
          <div id="${detailsId}" class="mt-3 pt-3 border-t border-[var(--border)] ft-hairline ft-prose ft-serif text-sm leading-relaxed">
            ${st.pull_quote ? `<blockquote class="mb-2.5 italic font-medium ft-masthead">&ldquo;${esc(st.pull_quote)}&rdquo;</blockquote>` : ""}
            ${st.details_html}
          </div>
          ${isBrief ? `<button data-toggle="${id}" type="button" aria-expanded="true" aria-controls="${detailsId}" class="mt-2 ft-sans text-[10px] uppercase tracking-wider font-bold ft-claret cursor-pointer">Hide details ▲</button>` : ""}
        ` : `
          <button data-toggle="${id}" type="button" aria-expanded="false" aria-controls="${detailsId}" class="mt-2 ft-sans text-[10px] uppercase tracking-wider font-bold ft-claret cursor-pointer hover:underline">Read full dispatch →</button>
        `) : ""}
      </div>

      ${renderStorySources(st)}
    </article>
  `;
}

function render() {
  const editions = MAGAZINE_DATA.editions || [];
  if (!editions.length) return;
  const ed = editions[state.issueIdx];
  const lens = MAGAZINE_DATA.reader_lens || "Strategic Lens";

  const sel = document.getElementById("issueSelect");
  sel.innerHTML = editions.map((e, i) => `<option value="${i}">No. ${e.issue_number} · ${esc(e.date_short)}</option>`).join("");
  sel.value = String(state.issueIdx);

  applyPaperAndControls();

  const pub = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("pubWordmark").textContent = pub;
  document.getElementById("pubSubtitle").textContent = MAGAZINE_DATA.subtitle || "";
  document.getElementById("footerBrand").textContent = `${pub} · SALMON BROADSHEET`;
  document.getElementById("metaEdition").textContent = `NO. ${ed.issue_number} · GLOBAL EDITION`;
  document.getElementById("metaDate").textContent = ed.date_display;
  document.getElementById("metaStats").textContent = `${ed.story_count} DISPATCHES · ${ed.total_read_minutes} MIN`;

  const introWrap = document.getElementById("issueIntroWrap");
  if (ed.intro_html && !state.query) {
    introWrap.classList.remove("hidden");
    document.getElementById("issueIntroText").innerHTML = ed.intro_html;
  } else {
    introWrap.classList.add("hidden");
  }

  const q = state.query.trim().toLowerCase();
  const visible = ed.stories.filter(st => {
    if (state.mode === "saved" && !state.bookmarks.has(sid(ed, st))) return false;
    if (q) {
      const hay = `${st.headline} ${st.rubric} ${stripTags(st.tldr_html)} ${stripTags(st.why_html)} ${stripTags(st.details_html)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const liveEl = document.getElementById("liveStatus");
  if (liveEl) {
    liveEl.textContent = `Showing ${visible.length} of ${ed.stories.length} dispatches${q ? ` matching ${state.query.trim()}` : ""}.`;
  }

  buildTickerPills(ed, visible);

  const root = document.getElementById("frontPageRoot");
  if (!visible.length) {
    const emptyMsg = state.mode === "saved" && !q
      ? "No saved dispatches yet — click ☆ Save on any story to bookmark it."
      : q
        ? `No dispatches match "${esc(state.query.trim())}" — try a different keyword.`
        : "No dispatches match your current view.";
    root.innerHTML = `<div class="p-10 text-center border border-[var(--border)] ft-card bg-[var(--card)] ft-serif italic text-sm text-[var(--muted-foreground)] ft-muted">${emptyMsg}</div>`;
  } else {
    const lead = visible[0];
    const rest = visible.slice(1);
    root.innerHTML = renderLeadArticle(ed, lead, lens) + (rest.length
      ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-6">${rest.map(st => renderSecondaryArticle(ed, st, lens)).join("")}</div>`
      : "");
  }

  const hk = document.getElementById("housekeepingBox");
  if (ed.housekeeping_html) {
    hk.classList.remove("hidden");
    hk.innerHTML = `<strong class="ft-sans uppercase tracking-wider text-[10px] ft-claret mr-2">Notes &amp; Housekeeping</strong>${ed.housekeeping_html}`;
  } else {
    hk.classList.add("hidden");
  }

  const sources = ed.sources || [];
  document.getElementById("sourceCount").textContent = `${sources.length} VERIFIED LINK${sources.length === 1 ? "" : "S"}`;
  document.getElementById("sourceLedger").innerHTML = sources.map(src => `
    <a href="${esc(src.url)}" target="_blank" rel="noopener noreferrer" class="block p-3 border border-[var(--border)] ft-card bg-[var(--card)] hover:opacity-85">
      <div class="flex items-center justify-between gap-2 mb-1">
        <span class="ft-mono text-[10px] text-[var(--muted-foreground)] ft-muted">Dispatch ${esc(src.story_number || "")}${src.index ? ` · [${src.index}]` : ""}</span>
        ${roleBadge(src.role)}
      </div>
      <div class="ft-serif text-xs font-medium leading-snug line-clamp-2">${esc(src.label)}</div>
      <div class="ft-mono text-[10px] text-[var(--muted-foreground)] ft-muted truncate mt-1">${esc(src.domain)}</div>
    </a>
  `).join("");

  wireEvents();
}

function wireEvents() {
  document.querySelectorAll("[data-bookmark]").forEach(btn => btn.addEventListener("click", () => {
    const id = btn.dataset.bookmark;
    state.bookmarks.has(id) ? state.bookmarks.delete(id) : state.bookmarks.add(id);
    saveState(); render();
  }));
  document.querySelectorAll("[data-toggle]").forEach(btn => btn.addEventListener("click", () => {
    const id = btn.dataset.toggle;
    state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
    render();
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
document.querySelectorAll(".mode-btn").forEach(btn => btn.addEventListener("click", () => {
  state.mode = btn.dataset.mode;
  state.expanded.clear();
  render();
}));
document.querySelectorAll(".paper-btn").forEach(btn => btn.addEventListener("click", () => {
  state.paper = btn.dataset.paperChoice;
  saveState();
  applyPaperAndControls();
}));

render();
