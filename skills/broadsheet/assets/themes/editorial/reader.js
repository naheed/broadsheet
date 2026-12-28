/* Broadsheet — Calm Single-Column Layered Reader (v2.1)
 * Minimalist left-rail progressive disclosure:
 * Summary -> Keep reading -> Go deeper, plus inline Story Arc timelines
 * and automatic multi-day rollup (Developing this week / Also this week).
 */

const SIZES = ["sm", "md", "lg"];
const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/* browser-state:start (render/engine.py replaces this block in embedded pages) */
const STORE_KEY = "broadsheet_reader_v2";

function loadPrefs() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

function savePrefs() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({ size: state.size }));
  } catch {}
}
/* browser-state:end */

const prefs = loadPrefs();
const state = {
  aaOpen: false,
  inBriefExpanded: false,
  skippedOpen: false,
  size: SIZES.includes(prefs.size) ? prefs.size : "md",
  depth: {}, // storyKey -> 0 (summary) | 1 (keep reading) | 2 (go deeper)
  arcOpen: {} // storyKey -> boolean
};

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

/* The original's date when it's over a day older than the issue. In a multi-day view, else the issue's date. */
function dateForStory(edition, story) {
  const published = parseIsoDate(story.published);
  const issued = parseIsoDate(edition && edition.date_iso);
  if (published && issued) {
    const age = Date.UTC(issued.y, issued.mo - 1, issued.d) - Date.UTC(published.y, published.mo - 1, published.d);
    if (age > 86400000) {
      const year = published.y === issued.y ? "" : `, ${published.y}`;
      return `${SHORT_MONTHS[published.mo - 1]} ${published.d}${year}`;
    }
  }
  return (MAGAZINE_DATA.editions || []).length > 1 ? shortDateForEdition(edition) : "";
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
  document.querySelectorAll("[data-size-pick]").forEach(btn => {
    const active = btn.dataset.sizePick === state.size;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });
  document.getElementById("aaPopover").classList.toggle("open", state.aaOpen);
  document.getElementById("aaToggleBtn").setAttribute("aria-expanded", String(state.aaOpen));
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

function renderSourceStrip(links) {
  if (!links.length) return "";
  const items = links.map(lk => {
    const shortLabel = lk.short_name || lk.domain || lk.label || "Source";
    const fullTitle = lk.label || shortLabel;
    return `<a href="${esc(lk.url)}" title="${esc(fullTitle)}" target="_blank" rel="noopener noreferrer">${esc(shortLabel)}</a>`;
  }).join("");
  return `<p class="source-line">${items}</p>`;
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

/* A Story Arc is worth opening only when it holds an update from before this issue. */
function hasPastUpdates(arc, edition) {
  if (!arc) return false;
  const issued = String((edition && edition.date_iso) || "").slice(0, 10);
  return arc.milestones.length > 1 || !issued || arc.milestones.some(m => String(m.event_date || "") < issued);
}

function renderArc(k, arc) {
  const open = Boolean(state.arcOpen[k]);
  const button = `<button type="button" class="arc-btn" data-arc-toggle="${esc(k)}" aria-expanded="${open}">${open ? "Hide the story so far" : "The story so far"}</button>`;
  if (!open) return button;
  const rows = (arc.milestones || []).map(m => `
    <li class="timeline-row">
      <span class="tl-date">${esc(m.date || "")}</span>
      <span class="tl-text">${esc(m.text || "")}</span>
    </li>
  `).join("");
  const questionHtml = arc.question
    ? `<p class="arc-question">${esc(arc.question)}</p>`
    : "";
  return `${button}
    <div class="arc-panel" data-arc-panel="${esc(k)}">
      <ol class="timeline">${rows}</ol>
      ${questionHtml}
    </div>
  `;
}

function renderStory(edition, st, sectionClass) {
  const k = keyFor(edition, st);
  const lvl = depthFor(k, st);
  const arc = resolveArcForStory(st);
  const links = Array.isArray(st.links) ? st.links : [];
  const baseLinks = links.filter(lk => !lk.is_deeper);
  const deeperLinks = links.filter(lk => lk.is_deeper);
  const stats = Array.isArray(st.stats) ? st.stats : [];
  const hasStats = stats.length > 0;
  const quote = splitPullQuote(st.pull_quote);
  const hasDeeper = Boolean(st.deeper_html && st.deeper_html.trim());
  const canExpand = hasExpandableContent(st);
  const leadHtml = stripLeadingUpdate(st.tldr_html, Boolean(st.arc || arc));

  const beatText = formatBeat(st.rubric);
  const storyDate = dateForStory(edition, st);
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

  const controlsHtml = canExpand && lvl === 0
    ? `<div class="action-rail">
        <button type="button" class="unpack-btn" data-depth-key="${esc(k)}" data-depth="1" aria-expanded="false">Keep reading</button>
      </div>`
    : "";

  let expandedHtml = "";
  if (canExpand && lvl >= 1) {
    let footerPrimary = "";

    if (lvl === 1 && hasDeeper) {
      footerPrimary = `<button type="button" class="unpack-btn" data-depth-key="${esc(k)}" data-depth="2" aria-expanded="false">Go deeper</button>`;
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
      ${kickerTokens ? `<div class="kicker-line">${kickerTokens}</div>` : ""}
      <h2 class="headline">${esc(st.headline)}</h2>
      ${hasPastUpdates(arc, edition) ? renderArc(k, arc) : ""}
      ${renderCorrection(st)}
      <div class="lead">${leadHtml}</div>
      ${st.why_html ? `<div class="takeaway"><span class="why-label">Why it matters:</span>${st.why_html}</div>` : ""}
      ${renderSourceStrip(baseLinks)}
      ${controlsHtml}
      ${expandedHtml}
    </article>
  `;
}

function render() {
  applyPrefs();

  const editions = orderedEditions();
  const latestEdition = editions[0] || null;
  const rolled = buildRolledEntries(editions);
  const entries = rolled.all;

  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  document.getElementById("pubDateline").textContent =
    (!rolled.isMultiDay && periodLabel(latestEdition)) || formatEditionRange(editions);

  const introHost = document.getElementById("introHost");
  const inBriefHost = document.getElementById("inBriefHost");

  introHost.innerHTML = showsIntro(latestEdition)
    ? `<div class="editors-note"><div class="note-text">${latestEdition.intro_html}</div></div>`
    : "";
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
  document.getElementById("endHost").innerHTML = latestEdition && entries.length ? renderIssueEnd({
    edition: latestEdition,
    dateRange: rolled.isMultiDay ? formatEditionRange(editions) : "",
    notesHtml: latestEdition.housekeeping_html,
    skippedOpen: state.skippedOpen
  }) : "";

  const storiesHost = document.getElementById("storiesHost");
  if (!entries.length) {
    storiesHost.innerHTML = `<div class="empty-state">No stories in this issue.</div>`;
  } else if (rolled.isMultiDay) {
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

  bindDynamicEvents();
}

function bindDynamicEvents() {
  const showMoreBriefBtn = document.getElementById("showMoreBriefBtn");
  if (showMoreBriefBtn) {
    showMoreBriefBtn.addEventListener("click", () => {
      state.inBriefExpanded = !state.inBriefExpanded;
      render();
    });
  }

  const skippedBtn = document.querySelector("[data-skipped-toggle]");
  if (skippedBtn) {
    skippedBtn.addEventListener("click", () => {
      state.skippedOpen = !state.skippedOpen;
      render();
      document.querySelector("[data-skipped-toggle]").focus({ preventScroll: true });
    });
  }

  document.querySelectorAll("[data-depth-key]").forEach(btn => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.depthKey;
      const next = Number(btn.dataset.depth);
      state.depth[k] = next;
      render();
      if (next === 0) {
        const card = document.querySelector(`article[data-story-key="${k}"]`);
        if (card && card.getBoundingClientRect().top < 0) {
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

}

document.getElementById("aaToggleBtn").addEventListener("click", e => {
  e.stopPropagation();
  state.aaOpen = !state.aaOpen;
  render();
});

document.getElementById("aaPopover").addEventListener("click", e => e.stopPropagation());

document.querySelectorAll("[data-size-pick]").forEach(btn => {
  btn.addEventListener("click", () => {
    state.size = btn.dataset.sizePick;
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
  if (e.key === "Escape" && state.aaOpen) {
    state.aaOpen = false;
    render();
  }
});

render();
