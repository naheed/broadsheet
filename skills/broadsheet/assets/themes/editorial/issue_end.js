/* The period an issue covers, past updates, corrections, and the end of the issue. Both readers load this file, and each has its own esc(). */

const SKIP_REASONS = [
  ["repeat", "repeat", "repeats"],
  ["promotion", "promotion", "promotions"],
  ["minor", "smaller item", "smaller items"]
];

/* The start of the period, in the reader's own time zone. Null when the issue doesn't say. */
function periodStart(edition) {
  const at = new Date(String((edition && edition.since) || ""));
  if (Number.isNaN(at.getTime())) return null;
  const issued = Date.parse(`${String(edition.date_iso || "").slice(0, 10)}T00:00:00Z`);
  const day = Date.UTC(at.getFullYear(), at.getMonth(), at.getDate());
  return { at, daysAgo: Number.isFinite(issued) ? Math.max(0, Math.round((issued - day) / 86400000)) : 0 };
}

function startDate(start, options) {
  return start.at.toLocaleDateString("en-US", options);
}

/* "Since Tuesday, Dec 29" for the top of the page, or "" when the issue doesn't say. */
function periodLabel(edition) {
  const start = periodStart(edition);
  if (!start) return "";
  if (start.daysAgo === 0) return "Since earlier today";
  return `Since ${startDate(start, start.daysAgo < 7
    ? { weekday: "long", month: "short", day: "numeric" }
    : { month: "short", day: "numeric", year: "numeric" })}`;
}

/* "The story so far" holds only updates from before this issue, because the story itself has today's. */
function pastUpdates(arc, edition) {
  if (!arc) return [];
  const issued = String((edition && edition.date_iso) || "").slice(0, 10);
  return (arc.milestones || [])
    .filter(m => !issued || String(m.event_date || "") < issued)
    .map(m => ({ date: m.date || "", text: String(m.text || "").replace(/^\s*Update:\s*/i, "") }));
}

function renderCorrection(story) {
  return story.correction ? `<p class="correction"><strong>Corrected:</strong> ${esc(story.correction)}</p>` : "";
}

/* An opening note helps only after a long time away. */
function showsIntro(edition) {
  const start = periodStart(edition);
  return Boolean(start && start.daysAgo > 14 && edition.intro_html);
}

function endHeading(edition, dateRange) {
  if (dateRange) return `That\u2019s everything from ${dateRange}.`;
  const start = periodStart(edition);
  if (!start) return "That\u2019s the end of this issue.";
  if (start.daysAgo === 0) return "That\u2019s everything since earlier today.";
  if (start.daysAgo === 1) return "That\u2019s everything since yesterday.";
  return `That\u2019s everything since ${startDate(start, start.daysAgo < 7 ? { weekday: "long" } : { month: "short", day: "numeric" })}.`;
}

/* `notesHtml` and `actionHtml` must be safe to show already. */
function renderIssueEnd({ edition, dateRange, notesHtml, skippedOpen, actionHtml }) {
  const skipped = Array.isArray(edition.skipped) ? edition.skipped.filter(it => it && it.title) : [];
  const groups = SKIP_REASONS
    .map(([reason, one, many]) => ({ one, many, items: skipped.filter(it => it.reason === reason) }))
    .filter(g => g.items.length);
  const counts = groups.map(g => `${g.items.length} ${g.items.length === 1 ? g.one : g.many}`);
  const countText = counts.length > 1 ? `${counts.slice(0, -1).join(", ")} and ${counts[counts.length - 1]}` : counts[0];
  const skippedHtml = groups.length ? `
    <p>Skipped ${countText}. <button type="button" class="less-btn" data-skipped-toggle aria-expanded="${Boolean(skippedOpen)}">${skippedOpen ? "Hide what was skipped" : "See what was skipped"}</button></p>
    ${skippedOpen ? groups.map(g => `
      <h3>${g.many[0].toUpperCase()}${g.many.slice(1)}</h3>
      <ul>${g.items.map(it => `<li>${esc(it.title)}</li>`).join("")}</ul>`).join("") : ""}` : "";
  return `
    <section class="issue-end" aria-label="End of the issue">
      <h2>${esc(endHeading(edition, dateRange))}</h2>
      ${skippedHtml}
      ${notesHtml ? `<div class="issue-notes">${notesHtml}</div>` : ""}
      ${actionHtml || ""}
    </section>`;
}
