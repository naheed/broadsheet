# Issue Bundle JSON Contract (`v1.0`)

The **Issue Bundle JSON** is the strict contract between Broadsheet's **Content Layer** (`scripts/ingest/`) and **Visual Layer** (`scripts/render/` + `assets/themes/`). Any custom ingestor that outputs valid v1.0 JSON works with every Broadsheet theme automatically.

## Top-Level Object

```json
{
  "schema_version": "1.0",
  "publication": "BROADSHEET",
  "subtitle": "A Morning Chronicle of Technology, Markets, Policy & Craft",
  "reader_lens": "Strategic Lens",
  "source_kind": "gmail",
  "source_title": "",
  "source_url": "",
  "total_turns_in_archive": 1,
  "editions": [ ... ]
}
```

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `schema_version` | `"1.0"` | Yes | Contract version checked by `cli.py validate`. |
| `publication` | string | Yes | Masthead wordmark title. |
| `subtitle` | string | No | Tagline under the masthead. |
| `reader_lens` | string | No | Perspective label displayed on each story's *Why It Matters* inset. |
| `source_kind` | string | No | Origin adapter tag (`"gmail"`, `"rss"`, `"gemini-share"`, `"markdown"`). |
| `editions` | Edition[] | Yes | Non-empty list of editions, ordered newest first (`editions[0]` opens by default). |

## Edition Object

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_number` | integer | Yes | Numeric issue identifier shown in the dateline (`VOL. I · NO. <n>`). |
| `date_iso` | string | Yes | `YYYY-MM-DD` date string. |
| `date_display` | string | Yes | Uppercase masthead dateline (e.g., `"TUESDAY, DECEMBER 22, 2026"`). |
| `date_short` | string | Yes | Compact label for issue selector dropdown (e.g., `"Dec 22, 2026"`). |
| `intro_html` | string | No | Optional editor's note HTML. |
| `stories` | Story[] | Yes | Non-empty array of clustered dispatches. |
| `sources` | SourceLink[] | No | Deduplicated issue-level source index. |
| `housekeeping_html` | string | No | Optional colophon / housekeeping note HTML. |
| `story_count` | integer | No | Count of stories in the edition. |
| `source_count` | integer | No | Count of deduplicated sources. |
| `total_read_minutes` | integer | No | Total estimated reading time across stories. |

## Story Object

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `number` | integer | Yes | 1-based dispatch index. |
| `headline` | string | Yes | Crisp editorial headline (plain text). |
| `rubric` | string | Yes | Uppercase section/beat label (e.g., `"TECHNOLOGY & AI"`, `"MARKETS & FINANCE"`). |
| `arc` | string | No | Optional living Story Arc title linking related dispatches across weeks. |
| `motif` | string | Yes | Spot illustration key in `spots.json` (`monocle`, `shield`, `capitol`, `orbit`, `compass`, `ledger`, `quill`). |
| `tldr_html` | string | Yes | Safe inline HTML for **The Brief (What's the TL;DR)**. |
| `why_html` | string | No | Safe inline HTML for **Why It Matters** pull-box. |
| `details_html` | string | No | Paragraph HTML (`<p>...</p>`) for **In Depth (More Details)**. |
| `key_figures` | string[] | No | Up to 4 quantitative callout chips (prices, percentages, vote counts). |
| `stats` | `{value, label}[]` | No | Up to 3 structured "By the Numbers" stat callouts (large numeral + short uppercase context caption). |
| `pull_quote` | string | No | Crisp editorial pull quote displayed between hairlines inside the dispatch (auto-extracted if omitted). |
| `links` | SourceLink[] | No | Unwrapped primary outbound links cited in the story (each includes 1-based `index` matching inline `[N]` citations). |
| `read_minutes` | integer | No | Estimated reading time in minutes. |

## Validating Any JSON File

```bash
python3 scripts/cli.py validate path/to/issue.json
```
