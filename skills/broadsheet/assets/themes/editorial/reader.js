/* Broadsheet — Calm Single-Column Layered Reader (v2)
 * Zero internal jargon. Unpacks one step at a time:
 * Summary -> Keep reading -> Go deeper (or live-search prompt copy).
 */

const STORE_KEY = "broadsheet_reader_v2";
const SIZES = ["sm", "md", "lg"];
const THEMES = ["auto", "light", "dark"];

function loadPrefs() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "{}"); }
  catch { return {}; }
}

const prefs = loadPrefs();
const state = {
  issueIdx: 0,
  view: "issue", // "issue" | "saved"
  query: "",
  searchOpen: false,
  aaOpen: false,
  size: SIZES.includes(prefs.size) ? prefs.size : "md",
  theme: THEMES.includes(prefs.theme) ? prefs.theme : "auto",
  saved: new Set(Array.isArray(prefs.saved) ? prefs.saved : []),
  depth: {}, // storyKey -> 0 (summary) | 1 (keep reading) | 2 (go deeper)
  promptNotice: {} // storyKey -> { status, prompt }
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

function keyFor(edition, story) {
  return `${edition.issue_number}:${story.number}`;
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
  const raw = String(rubric || "").trim();
  if (!raw) return "";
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

function visibleEntries() {
  const editions = MAGAZINE_DATA.editions || [];
  const q = state.query.trim().toLowerCase();
  let pool = [];

  if (state.view === "saved") {
    editions.forEach(ed => {
      (ed.stories || []).forEach(st => {
        if (state.saved.has(keyFor(ed, st))) {
          pool.push({ edition: ed, story: st });
        }
      });
    });
  } else if (q) {
    editions.forEach(ed => {
      (ed.stories || []).forEach(st => pool.push({ edition: ed, story: st }));
    });
  } else {
    const current = editions[state.issueIdx] || editions[0];
    if (current) {
      pool = (current.stories || []).map(st => ({ edition: current, story: st }));
    }
  }

  if (!q) return pool;
  return pool.filter(({ edition, story }) => {
    const hay = [
      edition.date_short,
      story.rubric,
      story.arc,
      story.headline,
      story.tldr_html,
      story.why_html,
      story.details_html,
      story.deeper_html,
      story.pull_quote
    ].join(" ").replace(/<[^>]+>/g, " ").toLowerCase();
    return hay.includes(q);
  });
}

function renderSourceStrip(links, labelText) {
  if (!links.length) return "";
  const items = links.map(lk => {
    const shortLabel = lk.short_name || lk.domain || lk.label || "Source";
    const fullTitle = lk.label || shortLabel;
    return `<a href="${esc(lk.url)}" title="${esc(fullTitle)}" target="_blank" rel="noopener noreferrer">${esc(shortLabel)}</a>`;
  }).join('<span class="src-sep">&middot;</span>');
  return `<p class="source-line"><span class="source-line-label">${esc(labelText)}:</span> ${items}</p>`;
}

function renderBookmarkIcon(saved) {
  if (saved) {
    return `<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M3.5 2A1.5 1.5 0 0 1 5 0.5h6A1.5 1.5 0 0 1 12.5 2v13.2a.4.4 0 0 1-.63.33L8 12.8l-3.87 2.73a.4.4 0 0 1-.63-.33V2Z"/></svg>`;
  }
  return `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" aria-hidden="true"><path d="M4 2.2A1.2 1.2 0 0 1 5.2 1h5.6A1.2 1.2 0 0 1 12 2.2v12.1l-4-2.75-4 2.75V2.2Z"/></svg>`;
}

function renderIssueNav(editions) {
  if (editions.length <= 1) {
    const only = editions[0];
    return `<span class="issue-date-pill">${esc(only ? only.date_short : "")}</span>`;
  }
  const options = editions.map((ed, idx) =>
    `<option value="${idx}" ${idx === state.issueIdx ? "selected" : ""}>No. ${ed.issue_number} &middot; ${esc(ed.date_short)}</option>`
  ).join("");
  return `
    <button type="button" class="nav-arrow" id="prevIssueBtn" aria-label="Older issue" ${state.issueIdx >= editions.length - 1 ? "disabled" : ""}>&#8592;</button>
    <select id="issueSelect" class="issue-select" aria-label="Select issue">${options}</select>
    <button type="button" class="nav-arrow" id="nextIssueBtn" aria-label="Newer issue" ${state.issueIdx <= 0 ? "disabled" : ""}>&#8594;</button>
  `;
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

function renderStory(edition, st) {
  const k = keyFor(edition, st);
  const lvl = depthFor(k, st);
  const isSaved = state.saved.has(k);
  const links = Array.isArray(st.links) ? st.links : [];
  const baseLinks = links.filter(lk => !lk.is_deeper);
  const deeperLinks = links.filter(lk => lk.is_deeper);
  const stats = Array.isArray(st.stats) ? st.stats : [];
  const hasStats = stats.length > 0;
  const quote = splitPullQuote(st.pull_quote);
  const hasDeeper = Boolean(st.deeper_html && st.deeper_html.trim());
  const canExpand = hasExpandableContent(st);
  const leadHtml = stripLeadingUpdate(st.tldr_html, Boolean(st.arc));
  const notice = state.promptNotice[k];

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

  let controlsHtml = "";
  let expandedHtml = "";

  if (canExpand && lvl === 0) {
    const hint = st.keep_reading_hint
      ? ` <span class="unpack-hint">&middot; ${esc(st.keep_reading_hint)}</span>`
      : "";
    controlsHtml = `
      <div class="action-row">
        <button type="button" class="unpack-btn" data-depth-key="${esc(k)}" data-depth="1" aria-expanded="false">
          <span class="cta-primary">Keep reading</span>${hint}<span class="unpack-arrow" aria-hidden="true">&darr;</span>
        </button>
      </div>`;
  } else if (canExpand && lvl >= 1) {
    let footerLeft = `<span></span>`;
    let noticeHtml = "";

    if (lvl === 1) {
      if (hasDeeper) {
        const hint = st.go_deeper_hint
          ? ` <span class="unpack-hint">&middot; From the web: ${esc(st.go_deeper_hint)}</span>`
          : "";
        footerLeft = `
          <button type="button" class="unpack-btn deeper" data-depth-key="${esc(k)}" data-depth="2" aria-expanded="false">
            <span class="cta-primary">Go deeper</span>${hint}<span class="unpack-arrow" aria-hidden="true">&darr;</span>
          </button>`;
      } else {
        footerLeft = `
          <button type="button" class="unpack-btn deeper" data-prompt-story="${esc(k)}" aria-expanded="false">
            <span class="cta-primary">Go deeper with live search</span> <span class="unpack-hint">&middot; Runs a new web search for the latest &amp; original sources (up to 1 min)</span>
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
        <p class="deeper-kicker">${st.arc ? "From the web &amp; past issues" : "From the web"}</p>
        <div class="prose">${st.deeper_html}</div>
        ${renderSourceStrip(deeperLinks, "More sources")}
        <div class="action-row unpacked-footer">
          <span></span>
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
          <div class="action-row unpacked-footer">
            ${footerLeft}
            <button type="button" class="less-btn" data-depth-key="${esc(k)}" data-depth="0">Show less</button>
          </div>` : ""}
        ${deeperHtml}
      </div>`;
  }

  return `
    <article class="story" data-story-key="${esc(k)}">
      <div class="story-meta">
        <div class="kicker-line">
          <span>${esc(formatBeat(st.rubric))}</span>
          ${st.arc ? `<span class="meta-dot">&middot;</span><span class="arc-tag">Ongoing &middot; ${esc(st.arc)}</span>` : ""}
        </div>
        <button type="button" class="save-btn ${isSaved ? "saved" : ""}" data-save-key="${esc(k)}" aria-pressed="${isSaved}">
          ${renderBookmarkIcon(isSaved)}
          <span>${isSaved ? "Saved" : "Save"}</span>
        </button>
      </div>
      <h2 class="headline">${esc(st.headline)}</h2>
      <div class="lead">${leadHtml}</div>
      ${st.why_html ? `<div class="takeaway"><span class="why-label">Why it matters:</span>${st.why_html}</div>` : ""}
      ${renderSourceStrip(baseLinks, "Sources")}
      ${controlsHtml}
      ${expandedHtml}
    </article>
  `;
}

function render() {
  applyPrefs();

  const editions = MAGAZINE_DATA.editions || [];
  if (state.issueIdx >= editions.length) state.issueIdx = 0;
  const currentEdition = editions[state.issueIdx] || editions[0];
  const entries = visibleEntries();
  const q = state.query.trim();

  document.getElementById("issueNav").innerHTML = renderIssueNav(editions);
  document.getElementById("pubWordmark").textContent = MAGAZINE_DATA.publication || "BROADSHEET";
  const dateStr = currentEdition ? (currentEdition.date_short || currentEdition.date_display || "") : "";
  const rawLens = String(MAGAZINE_DATA.reader_lens || "").trim();
  const customLens = rawLens && rawLens.toLowerCase() !== "strategic lens" ? rawLens : "";
  document.getElementById("pubDateline").textContent = [dateStr, customLens].filter(Boolean).join(" \u00b7 ");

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
    introHost.innerHTML = (currentEdition && currentEdition.intro_html)
      ? `<div class="editors-note"><span class="note-label">Editor&rsquo;s note</span><div class="note-text">${currentEdition.intro_html}</div></div>`
      : "";
    viewHeadingHost.innerHTML = "";
    const briefItems = (currentEdition && Array.isArray(currentEdition.in_brief))
      ? currentEdition.in_brief.filter(it => it && it.text_html)
      : [];
    inBriefHost.innerHTML = briefItems.length
      ? `<section class="in-brief-section" aria-label="In brief">
           <span class="in-brief-label">In brief</span>
           <ul class="in-brief-list">
             ${briefItems.map(it => `<li>${it.text_html}</li>`).join("")}
           </ul>
         </section>`
      : "";
    notesHost.innerHTML = (currentEdition && currentEdition.housekeeping_html)
      ? `<div class="notes-section"><span class="notes-label">Notes:</span>${currentEdition.housekeeping_html}</div>`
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
  } else {
    storiesHost.innerHTML = entries.map(({ edition, story }) => renderStory(edition, story)).join("");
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
      () => done("Copied prompt — paste it in your assistant chat to run a live search (takes up to 1 min)."),
      () => done("Copy this prompt into your assistant chat to run a live search (takes up to 1 min).")
    );
  } else {
    done("Copy this prompt into your assistant chat to run a live search (takes up to 1 min).");
  }
}

function bindDynamicEvents(entries, expandableEntries, anyExpanded) {
  const sel = document.getElementById("issueSelect");
  if (sel) {
    sel.addEventListener("change", () => {
      state.issueIdx = Number(sel.value);
      state.view = "issue";
      render();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }
  const prevBtn = document.getElementById("prevIssueBtn");
  if (prevBtn) {
    prevBtn.addEventListener("click", () => {
      if (state.issueIdx < (MAGAZINE_DATA.editions || []).length - 1) {
        state.issueIdx += 1;
        state.view = "issue";
        render();
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    });
  }
  const nextBtn = document.getElementById("nextIssueBtn");
  if (nextBtn) {
    nextBtn.addEventListener("click", () => {
      if (state.issueIdx > 0) {
        state.issueIdx -= 1;
        state.view = "issue";
        render();
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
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
  render();
});

document.getElementById("searchClearBtn").addEventListener("click", () => {
  state.query = "";
  document.getElementById("searchInput").value = "";
  state.searchOpen = false;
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
