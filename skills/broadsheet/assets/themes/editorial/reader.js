/* Broadsheet — Calm Single-Column Layered Reader (v2.1)
 * Minimalist left-rail progressive disclosure:
 * Summary -> Keep reading -> Go deeper, plus inline Story Arc timelines
 * and automatic multi-day rollup (Developing this week / Also this week).
 */

const STORE_KEY = "broadsheet_reader_v2";
const SIZES = ["sm", "md", "lg"];
const THEMES = ["auto", "light", "dark"];
const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function loadPrefs() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

function loadUrlState() {
  try {
    const params = new URLSearchParams(window.location.search);
    const view = params.get("view") === "saved" ? "saved" : "issue";
    const query = params.get("q") || "";
    return { view, query };
  } catch {
    return { view: "issue", query: "" };
  }
}

function syncUrlState() {
  try {
    const url = new URL(window.location.href);
    if (state.view === "saved") url.searchParams.set("view", "saved");
    else url.searchParams.delete("view");
    const q = state.query.trim();
    if (q) url.searchParams.set("q", q);
    else url.searchParams.delete("q");
    history.replaceState(null, "", url.toString());
  } catch {}
}

const prefs = loadPrefs();
const urlState = loadUrlState();
const state = {
  view: urlState.view, // "issue" | "saved"
  query: urlState.query,
  searchOpen: Boolean(urlState.query),
  aaOpen: false,
  inBriefExpanded: false,
  size: SIZES.includes(prefs.size) ? prefs.size : "md",
  theme: THEMES.includes(prefs.theme) ? prefs.theme : "auto",
  saved: new Set(Array.isArray(prefs.saved) ? prefs.saved : []),
  depth: {}, // storyKey -> 0 (summary) | 1 (keep reading) | 2 (go deeper)
  arcOpen: {}, // storyKey -> boolean
  promptNotice: {} // storyKey -> { message, prompt }
};

function savePrefs() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({
      size: state.size,
      theme: state.theme,
      saved: [...state.saved]
    }));
  } catch {}
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
}

function slugifyArc(raw) {
  return String(raw || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
}

function keyFor(edition, story) {
  return `${edition.issue_number}:${story.number}`;
}

function parseIsoDate(raw) {
  const s = String(raw || "").trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  return { y, mo, d };
}

function shortDateForEdition(edition) {
  if (!edition) return "";
  const parsed = parseIsoDate(edition.date_iso);
  if (parsed) {
    return `${SHORT_MONTHS[parsed.mo - 1]} ${parsed.d}`;
  }
  const raw = String(edition.date_short || "").trim();
  return raw.replace(/,\s*\d{4}$/, "").trim();
}

function formatEditionRange(editions) {
  if (!editions.length) return "";
  if (editions.length === 1) {
    return editions[0].date_short || editions[0].date_display || shortDateForEdition(editions[0]);
  }
  const parsedList = editions
    .map(ed => parseIsoDate(ed.date_iso))
    .filter(Boolean)
    .sort((a, b) => (a.y - b.y) || (a.mo - b.mo) || (a.d - b.d));
  if (parsedList.length >= 2) {
    const first = parsedList[0];
    const last = parsedList[parsedList.length - 1];
    if (first.y === last.y && first.mo === last.mo && first.d === last.d) {
      return `${SHORT_MONTHS[last.mo - 1]} ${last.d}, ${last.y}`;
    }
    if (first.y === last.y && first.mo === last.mo) {
      return `${SHORT_MONTHS[first.mo - 1]} ${first.d}\u2013${last.d}, ${last.y}`;
    }
    return `${SHORT_MONTHS[first.mo - 1]} ${first.d}\u2013${SHORT_MONTHS[last.mo - 1]} ${last.d}, ${last.y}`;
  }
  return editions[0].date_short || editions[0].date_display || "";
}

function orderedEditions() {
  const list = Array.isArray(MAGAZINE_DATA.editions) ? [...MAGAZINE_DATA.editions] : [];
  list.sort((a, b) => {
    const da = String((a && a.date_iso) || "");
    const db = String((b && b.date_iso) || "");
    if (da !== db) return db.localeCompare(da);
    return Number((b && b.issue_number) || 0) - Number((a && a.issue_number) || 0);
  });
  return list;
}

function resolveArcForStory(story) {
  const arcs = MAGAZINE_DATA.arcs;
  if (!arcs || typeof arcs !== "object" || !story) return null;
  const directId = String(story.arc_id || "").trim();
  if (directId && arcs[directId] && Array.isArray(arcs[directId].milestones) && arcs[directId].milestones.length) {
    return arcs[directId];
  }
  const rawArc = String(story.arc || "").trim();
  if (!rawArc) return null;
  const slug = slugifyArc(rawArc);
  if (slug && arcs[slug] && Array.isArray(arcs[slug].milestones) && arcs[slug].milestones.length) {
    return arcs[slug];
  }
  const low = rawArc.toLowerCase();
  for (const key of Object.keys(arcs)) {
    const item = arcs[key];
    if (item && String(item.title || "").trim().toLowerCase() === low && Array.isArray(item.milestones) && item.milestones.length) {
      return item;
    }
  }
  return null;
}

function applyPrefs() {
  document.body.setAttribute("data-size", state.size);
  if (state.theme === "auto") {
    document.body.removeAttribute("data-theme");
  } else {
    document.body.setAttribute("data-theme", state.theme);
  }
  document.querySelectorAll("#sizeSeg button").forEach(btn => {
    const active = btn.dataset.size === state.size;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("#themeSeg button").forEach(btn => {
    const active = btn.dataset.theme === state.theme;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
}

function formatBeat(rubric) {
  let raw = String(rubric || "").trim();
  if (!raw) return "";
  raw = raw
    .replace(/^(?:RISK|WATCH|SHIP)\s*[\u00b7|\u2014:-]\s*/i, "")
    .replace(/^Ongoing\s*[\u00b7|\u2014:-]\s*/i, "")
    .trim();
  if (/^(?:RISK|WATCH|SHIP)$/i.test(raw)) return "";
  return raw;
}

function stripLeadingUpdate(htmlText, hasArc) {
  if (!hasArc || !htmlText) return htmlText || "";
  return String(htmlText).replace(
    /^(\s*(?:<p[^>]*>\s*)?(?:<strong>)?\s*)Update:\s*(?:<\/strong>\s*)?/i,
    "$1"
  );
}

function splitPullQuote(rawQuote) {
  const cleaned = String(rawQuote || "").trim().replace(/^[“"]+/, "").trim();
  if (!cleaned) return { text: "", attr: "" };
  const match = cleaned.match(/^(.*?)\s+[—–]\s+(.+)$/);
  if (match) {
    return {
      text: match[1].replace(/[”"]+$/, "").trim(),
      attr: match[2].trim()
    };
  }
  return { text: cleaned.replace(/[”"]+$/, "").trim(), attr: "" };
}

function buildLiveSearchPrompt(story) {
  return `Go deeper with live search on Broadsheet story #${story.number} ("${story.headline}"): search the web for the latest updates, open original sources, and check past Story Arc history.`;
}

function hasExpandableContent(story) {
  return Boolean(
    (story.details_html && story.details_html.trim()) ||
    (Array.isArray(story.stats) && story.stats.length > 0) ||
    (story.pull_quote && story.pull_quote.trim()) ||
    (story.deeper_html && story.deeper_html.trim())
  );
}

function buildRolledEntries(editions) {
  const isMultiDay = editions.length > 1;
  if (!isMultiDay) {
    const only = editions[0];
    const all = only ? (only.stories || []).map(st => ({ edition: only, story: st })) : [];
    return { isMultiDay: false, all, developing: [], also: [] };
  }

  const seenArcIds = new Set();
  const developing = [];
  const also = [];

  editions.forEach(ed => {
    (ed.stories || []).forEach(st => {
      const arc = resolveArcForStory(st);
      const dedupKey = (arc && arc.arc_id) || String(st.arc_id || "").trim() || (st.arc ? slugifyArc(st.arc) : "");
      if (dedupKey) {
        if (seenArcIds.has(dedupKey)) return;
        seenArcIds.add(dedupKey);
      }
      const entry = { edition: ed, story: st, arc };
      if (arc) {
        developing.push(entry);
      } else {
        also.push(entry);
      }
    });
  });

  return {
    isMultiDay: true,
    all: [...developing, ...also],
    developing,
    also
  };
}

function entryMatchesQuery(entry, q) {
  const { edition, story } = entry;
  const arc = resolveArcForStory(story);
  const arcHay = arc
    ? [arc.title, arc.question, ...(arc.milestones || []).map(m => `${m.date || ""} ${m.text || ""}`)].join(" ")
    : "";
  const hay = [
    edition.date_short,
    shortDateForEdition(edition),
    story.rubric,
    story.arc,
    story.headline,
    story.tldr_html,
    story.why_html,
    story.details_html,
    story.deeper_html,
    story.pull_quote,
    arcHay
  ].join(" ").replace(/<[^>]+>/g, " ").toLowerCase();
  return hay.includes(q);
}

function visibleEntries(rolled) {
  const q = state.query.trim().toLowerCase();
  let pool = rolled.all;

  if (state.view === "saved") {
    pool = pool.filter(({ edition, story }) => state.saved.has(keyFor(edition, story)));
  }

  if (!q) return pool;
  return pool.filter(entry => entryMatchesQuery(entry, q));
}

function renderSourceStrip(links) {
  if (!links.length) return "";
  const items = links.map(lk => {
    const shortLabel = lk.short_name || lk.domain || lk.label || "Source";
    const fullTitle = lk.label || shortLabel;
    return `<a href="${esc(lk.url)}" title="${esc(fullTitle)}" target="_blank" rel="noopener noreferrer">${esc(shortLabel)}</a>`;
  }).join("");
  return `<p class="source-line">${items}</p>`;
}

function renderBookmarkIcon(saved) {
  if (saved) {
    return `<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M3.5 2A1.5 1.5 0 0 1 5 0.5h6A1.5 1.5 0 0 1 12.5 2v13.2a.4.4 0 0 1-.63.33L8 12.8l-3.87 2.73a.4.4 0 0 1-.63-.33V2Z"/></svg>`;
  }
  return `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" aria-hidden="true"><path d="M4 2.2A1.2 1.2 0 0 1 5.2 1h5.6A1.2 1.2 0 0 1 12 2.2v12.1l-4-2.75-4 2.75V2.2Z"/></svg>`;
}

function renderIssueNav(editions) {
  return `<span class="issue-date-pill">${esc(formatEditionRange(editions))}</span>`;
}

function depthFor(k, story) {
  if (Object.prototype.hasOwnProperty.call(state.depth, k)) {
    return state.depth[k];
  }
  const init = Number(MAGAZINE_DATA.initial_depth || 0);
  if (init >= 1 && hasExpandableContent(story)) {
    return 1;
  }
  return 0;
}

function renderArcPanel(k, arc) {
  if (!arc || !state.arcOpen[k]) return "";
  const rows = (arc.milestones || []).map(m => `
    <li class="timeline-row">
      <span class="tl-date">${esc(m.date || "")}</span>
      <span class="tl-text">${esc(m.text || "")}</span>
    </li>
  `).join("");
  const questionHtml = arc.question
    ? `<p class="arc-question">${esc(arc.question)}</p>`
    : "";
  return `
    <div class="arc-panel" data-arc-panel="${esc(k)}">
      <ol class="timeline">${rows}</ol>
      ${questionHtml}
    </div>
  `;
}

function renderStory(edition, st, sectionClass) {
  const k = keyFor(edition, st);
  const lvl = depthFor(k, st);
  const isSaved = state.saved.has(k);
  const arc = resolveArcForStory(st);
  const isArcOpen = Boolean(arc && state.arcOpen[k]);
  const links = Array.isArray(st.links) ? st.links : [];
  const baseLinks = links.filter(lk => !lk.is_deeper);
  const deeperLinks = links.filter(lk => lk.is_deeper);
  const stats = Array.isArray(st.stats) ? st.stats : [];
  const hasStats = stats.length > 0;
  const quote = splitPullQuote(st.pull_quote);
  const hasDeeper = Boolean(st.deeper_html && st.deeper_html.trim());
  const canExpand = hasExpandableContent(st);
  const leadHtml = stripLeadingUpdate(st.tldr_html, Boolean(st.arc || arc));
  const notice = state.promptNotice[k];

  const beatText = formatBeat(st.rubric);
  const storyDate = shortDateForEdition(edition);
  const kickerTokens = [
    beatText ? `<span>${esc(beatText)}</span>` : "",
    storyDate ? `<span class="kicker-date">${esc(storyDate)}</span>` : ""
  ].filter(Boolean).join("");

  const numbersHtml = hasStats ? `
    <div class="numbers-strip">
      ${stats.map(item => `
        <div class="num-item">
          <div class="num-val">${esc(item.value)}</div>
          <div class="num-lbl">${esc(item.label)}</div>
        </div>
      `).join("")}
    </div>` : "";

  const quoteHtml = quote.text ? `
    <blockquote class="pullquote">
      &ldquo;${esc(quote.text)}&rdquo;
      ${quote.attr ? `<cite>&mdash; ${esc(quote.attr)}</cite>` : ""}
    </blockquote>` : "";

  const railButtons = [];
  if (canExpand && lvl === 0) {
    const hint = st.keep_reading_hint
      ? ` <span class="unpack-hint">&mdash; ${esc(st.keep_reading_hint)}</span>`
      : "";
    railButtons.push(`
      <button type="button" class="unpack-btn" data-depth-key="${esc(k)}" data-depth="1" aria-expanded="false">
        <span class="cta-primary">Keep reading</span>${hint}<span class="unpack-arrow" aria-hidden="true">&darr;</span>
      </button>`);
  }
  if (arc && arc.label) {
    railButtons.push(`
      <button type="button" class="unpack-btn arc-trigger" data-arc-toggle="${esc(k)}" aria-expanded="${isArcOpen}">
        <span class="cta-primary">${esc(arc.label)}</span><span class="unpack-arrow" aria-hidden="true">${isArcOpen ? "&uarr;" : "&darr;"}</span>
      </button>`);
  }

  const controlsHtml = railButtons.length
    ? `<div class="action-rail">${railButtons.join("")}</div>`
    : "";
  const arcPanelHtml = renderArcPanel(k, arc);

  let expandedHtml = "";
  if (canExpand && lvl >= 1) {
    let footerPrimary = "";
    let noticeHtml = "";

    if (lvl === 1) {
      if (hasDeeper) {
        const hint = st.go_deeper_hint
          ? ` <span class="unpack-hint">&mdash; From the web: ${esc(st.go_deeper_hint)}</span>`
          : "";
        footerPrimary = `
          <button type="button" class="unpack-btn deeper" data-depth-key="${esc(k)}" data-depth="2" aria-expanded="false">
            <span class="cta-primary">Go deeper</span>${hint}<span class="unpack-arrow" aria-hidden="true">&darr;</span>
          </button>`;
      } else {
        footerPrimary = `
          <button type="button" class="unpack-btn deeper" data-prompt-story="${esc(k)}" aria-expanded="false">
            <span class="cta-primary">Go deeper with live search</span> <span class="unpack-hint">&mdash; Runs a new web search for the latest &amp; original sources (up to 1 min)</span>
          </button>`;
        if (notice) {
          noticeHtml = `
            <div class="prompt-notice" role="status" aria-live="polite">
              <p class="prompt-notice-text">${esc(notice.message)}</p>
              <textarea class="prompt-box" rows="2" readonly aria-label="Prompt for live search">${esc(notice.prompt)}</textarea>
            </div>`;
        }
      }
    }

    const deeperHtml = (lvl >= 2 && hasDeeper) ? `
      <div class="unpacked">
        <p class="deeper-kicker">${(st.arc || arc) ? "From the web &amp; past issues" : "From the web"}</p>
        <div class="prose">${st.deeper_html}</div>
        ${renderSourceStrip(deeperLinks)}
        <div class="action-rail unpacked-footer">
          <button type="button" class="less-btn" data-depth-key="${esc(k)}" data-depth="0">Show less</button>
        </div>
      </div>` : "";

    expandedHtml = `
      <div class="unpacked">
        ${numbersHtml}
        ${quoteHtml}
        ${st.details_html ? `<div class="prose">${st.details_html}</div>` : ""}
        ${lvl === 1 ? `
          ${noticeHtml}
          <div class="action-rail unpacked-footer">
            ${footerPrimary}
            <button type="button" class="less-btn" data-depth-key="${esc(k)}" data-depth="0">Show less</button>
          </div>` : ""}
        ${deeperHtml}
      </div>`;
  }

  const cls = sectionClass ? `story ${sectionClass}` : "story";
  return `
    <article class="${cls}" data-story-key="${esc(k)}">
      <div class="story-meta">
        <div class="kicker-line">${kickerTokens}</div>
        <button type="button" class="save-btn ${isSaved ? "saved" : ""}" data-save-key="${esc(k)}" aria-pressed="${isSaved}">
          ${renderBookmarkIcon(isSaved)}
          <span>${isSaved ? "Saved" : "Save"}</span>
        </button>
      </div>
      <h2 class="headline">${esc(st.headline)}</h2>
      <div class="lead">${leadHtml}</div>
      ${st.why_html ? `<div class="takeaway"><span class="why-label">Why it matters:</span>${st.why_html}</div>` : ""}
      ${renderSourceStrip(baseLinks)}
      ${controlsHtml}
      ${arcPanelHtml}
      ${expandedHtml}
    </article>
  `;
}

function render() {
  applyPrefs();

  const editions = orderedEditions();
  const latestEdition = editions[0] || null;
  const rolled = buildRolledEntries(editions);
  const entries = visibleEntries(rolled);
  const q = state.query.trim();

  document.getElementById("issueNav").innerHTML = renderIssueNav(editions);
  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  const dateStr = formatEditionRange(editions);
  const rawLens = String(MAGAZINE_DATA.reader_lens || "").trim();
  const customLens = rawLens && rawLens.toLowerCase() !== "strategic lens" ? rawLens : "";
  document.getElementById("pubDateline").innerHTML = [dateStr, customLens]
    .filter(Boolean)
    .map(part => `<span>${esc(part)}</span>`)
    .join("");

  const expandableEntries = entries.filter(({ story }) => hasExpandableContent(story));
  const anyExpanded = expandableEntries.some(({ edition, story }) => depthFor(keyFor(edition, story), story) > 0);
  const expandAllBtn = document.getElementById("expandAllBtn");
  expandAllBtn.textContent = anyExpanded ? "Collapse all" : "Expand all";
  expandAllBtn.disabled = expandableEntries.length === 0;

  const savedViewBtn = document.getElementById("savedViewBtn");
  savedViewBtn.classList.toggle("active", state.view === "saved");
  savedViewBtn.setAttribute("aria-pressed", String(state.view === "saved"));
  document.getElementById("savedCount").textContent = state.saved.size > 0 ? String(state.saved.size) : "";

  const searchStrip = document.getElementById("searchStrip");
  searchStrip.classList.toggle("open", state.searchOpen);
  const searchToggleBtn = document.getElementById("searchToggleBtn");
  searchToggleBtn.classList.toggle("active", state.searchOpen);
  searchToggleBtn.setAttribute("aria-expanded", String(state.searchOpen));
  const searchInput = document.getElementById("searchInput");
  if (searchInput && searchInput.value !== state.query) {
    searchInput.value = state.query;
  }
  document.getElementById("searchMeta").textContent = q
    ? `${entries.length} ${entries.length === 1 ? "match" : "matches"}`
    : "";

  document.getElementById("aaPopover").classList.toggle("open", state.aaOpen);
  document.getElementById("aaToggleBtn").classList.toggle("active", state.aaOpen);
  document.getElementById("aaToggleBtn").setAttribute("aria-expanded", String(state.aaOpen));

  const showIssueChrome = state.view === "issue" && !q;
  document.getElementById("masthead").style.display = showIssueChrome ? "" : "none";

  const introHost = document.getElementById("introHost");
  const viewHeadingHost = document.getElementById("viewHeadingHost");
  const inBriefHost = document.getElementById("inBriefHost");
  const notesHost = document.getElementById("notesHost");

  if (showIssueChrome) {
    introHost.innerHTML = (latestEdition && latestEdition.intro_html)
      ? `<div class="editors-note"><div class="note-text">${latestEdition.intro_html}</div></div>`
      : "";
    viewHeadingHost.innerHTML = "";
    const briefItems = (latestEdition && Array.isArray(latestEdition.in_brief))
      ? latestEdition.in_brief.filter(it => it && it.text_html)
      : [];
    const BRIEF_CAP = 5;
    const visibleBrief = (briefItems.length > BRIEF_CAP && !state.inBriefExpanded)
      ? briefItems.slice(0, BRIEF_CAP)
      : briefItems;
    const hiddenBriefCount = briefItems.length - visibleBrief.length;
    inBriefHost.innerHTML = briefItems.length
      ? `<section class="in-brief-section" aria-label="In brief">
           <span class="in-brief-label">In brief</span>
           <ul class="in-brief-list">
             ${visibleBrief.map(it => `<li>${it.text_html}</li>`).join("")}
           </ul>
           ${hiddenBriefCount > 0
             ? `<button type="button" class="show-more-btn" id="showMoreBriefBtn">Show more (${hiddenBriefCount})</button>`
             : (briefItems.length > BRIEF_CAP
                 ? `<button type="button" class="show-more-btn" id="showMoreBriefBtn">Show less</button>`
                 : "")}
         </section>`
      : "";
    notesHost.innerHTML = (latestEdition && latestEdition.housekeeping_html)
      ? `<div class="notes-section"><span class="notes-label">Notes:</span>${latestEdition.housekeeping_html}</div>`
      : "";
  } else if (state.view === "saved") {
    introHost.innerHTML = "";
    inBriefHost.innerHTML = "";
    notesHost.innerHTML = "";
    viewHeadingHost.innerHTML = `
      <div class="view-heading">
        <h2>Saved stories</h2>
        <button type="button" id="backToIssueBtn">Back to issue</button>
      </div>`;
  } else {
    introHost.innerHTML = "";
    inBriefHost.innerHTML = "";
    notesHost.innerHTML = "";
    viewHeadingHost.innerHTML = `
      <div class="view-heading">
        <h2>Results for &ldquo;${esc(q)}&rdquo;</h2>
        <button type="button" id="backToIssueBtn">Clear search</button>
      </div>`;
  }

  const storiesHost = document.getElementById("storiesHost");
  if (!entries.length) {
    const msg = state.view === "saved" && !q
      ? "No saved stories yet."
      : "No stories matched your search.";
    storiesHost.innerHTML = `<div class="empty-state">${msg}</div>`;
  } else if (showIssueChrome && rolled.isMultiDay) {
    const chunks = [];
    if (rolled.developing.length) {
      chunks.push(`<h3 class="section-rule">Developing this week</h3>`);
      chunks.push(rolled.developing.map(({ edition, story }) => renderStory(edition, story, "is-developing")).join(""));
    }
    if (rolled.also.length) {
      chunks.push(`<h3 class="section-rule">Also this week</h3>`);
      chunks.push(rolled.also.map(({ edition, story }) => renderStory(edition, story, "is-also")).join(""));
    }
    storiesHost.innerHTML = chunks.join("");
  } else {
    storiesHost.innerHTML = entries.map(({ edition, story }) => renderStory(edition, story, "")).join("");
  }

  bindDynamicEvents(entries, expandableEntries, anyExpanded);
}

function copyLiveSearchPrompt(story, key) {
  const prompt = buildLiveSearchPrompt(story);
  const done = message => {
    state.promptNotice[key] = { message, prompt };
    render();
    const box = document.querySelector(`article[data-story-key="${key}"] .prompt-box`);
    if (box) {
      box.focus();
      box.select();
    }
  };
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(prompt).then(
      () => done("Copied prompt \u2014 paste it in your assistant chat to run a live search (takes up to 1 min)."),
      () => done("Copy this prompt into your assistant chat to run a live search (takes up to 1 min).")
    );
  } else {
    done("Copy this prompt into your assistant chat to run a live search (takes up to 1 min).");
  }
}

function bindDynamicEvents(entries, expandableEntries, anyExpanded) {
  const showMoreBriefBtn = document.getElementById("showMoreBriefBtn");
  if (showMoreBriefBtn) {
    showMoreBriefBtn.addEventListener("click", () => {
      state.inBriefExpanded = !state.inBriefExpanded;
      render();
    });
  }

  document.querySelectorAll("[data-depth-key]").forEach(btn => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.depthKey;
      const next = Number(btn.dataset.depth);
      if (next === 0) delete state.promptNotice[k];
      state.depth[k] = next;
      render();
      if (next === 0) {
        const card = document.querySelector(`article[data-story-key="${k}"]`);
        if (card && card.getBoundingClientRect().top < 64) {
          card.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    });
  });

  document.querySelectorAll("[data-arc-toggle]").forEach(btn => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.arcToggle;
      state.arcOpen[k] = !state.arcOpen[k];
      render();
    });
  });

  document.querySelectorAll("[data-prompt-story]").forEach(btn => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.promptStory;
      const match = entries.find(({ edition, story }) => keyFor(edition, story) === k);
      if (match) copyLiveSearchPrompt(match.story, k);
    });
  });

  document.querySelectorAll("[data-save-key]").forEach(btn => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.saveKey;
      if (state.saved.has(k)) state.saved.delete(k);
      else state.saved.add(k);
      savePrefs();
      render();
    });
  });

  const backBtn = document.getElementById("backToIssueBtn");
  if (backBtn) {
    backBtn.addEventListener("click", () => {
      if (state.view === "saved") {
        state.view = "issue";
      } else {
        state.query = "";
        document.getElementById("searchInput").value = "";
      }
      syncUrlState();
      render();
    });
  }

  document.getElementById("expandAllBtn").onclick = () => {
    expandableEntries.forEach(({ edition, story }) => {
      const k = keyFor(edition, story);
      if (anyExpanded) delete state.promptNotice[k];
      state.depth[k] = anyExpanded ? 0 : 1;
    });
    render();
  };
}

document.getElementById("savedViewBtn").addEventListener("click", () => {
  state.view = state.view === "saved" ? "issue" : "saved";
  syncUrlState();
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
});

document.getElementById("searchToggleBtn").addEventListener("click", () => {
  state.searchOpen = !state.searchOpen;
  state.aaOpen = false;
  render();
  if (state.searchOpen) {
    document.getElementById("searchInput").focus();
  }
});

document.getElementById("searchInput").addEventListener("input", e => {
  state.query = e.target.value;
  syncUrlState();
  render();
});

document.getElementById("searchClearBtn").addEventListener("click", () => {
  state.query = "";
  document.getElementById("searchInput").value = "";
  state.searchOpen = false;
  syncUrlState();
  render();
});

document.getElementById("aaToggleBtn").addEventListener("click", e => {
  e.stopPropagation();
  state.aaOpen = !state.aaOpen;
  render();
});

document.getElementById("aaPopover").addEventListener("click", e => e.stopPropagation());

document.querySelectorAll("#sizeSeg button").forEach(btn => {
  btn.addEventListener("click", () => {
    state.size = btn.dataset.size;
    savePrefs();
    render();
  });
});

document.querySelectorAll("#themeSeg button").forEach(btn => {
  btn.addEventListener("click", () => {
    state.theme = btn.dataset.theme;
    savePrefs();
    render();
  });
});

document.addEventListener("click", () => {
  if (state.aaOpen) {
    state.aaOpen = false;
    render();
  }
});

document.addEventListener("keydown", e => {
  if (e.key === "Escape") {
    let changed = false;
    if (state.aaOpen) { state.aaOpen = false; changed = true; }
    if (state.searchOpen && !state.query) { state.searchOpen = false; changed = true; }
    if (changed) render();
  }
});

render();
