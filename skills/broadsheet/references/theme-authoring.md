# Authoring & Customizing Visual Themes

Broadsheet separates visuals from content ingestion so you can redesign the magazine's typography, layout, color palette, or interactivity without touching a single line of Python.

## Theme Directory Anatomy

Every theme is a self-contained directory with five files:

```text
skills/broadsheet/assets/themes/<theme-name>/
├── theme.json      # Metadata (id, displayName, version, description)
├── template.html   # HTML layout shell using {{PLACEHOLDER}} tokens
├── styles.css      # Pure CSS (typography, columns, accent ink, paper modes)
├── reader.js       # Client-side rendering & interactive controls
└── spots.json      # Motif key -> inline SVG spot illustration string
```

## Supported Template Placeholders

`scripts/render/engine.py` substitutes these exact tokens into `template.html`:

| Placeholder | Value |
| --- | --- |
| `{{PAGE_TITLE}}` | HTML-escaped document `<title>` (`"<PUBLICATION> — <DATE>"`) |
| `{{STYLES}}` | Contents of `styles.css` |
| `{{MAGAZINE_DATA_JSON}}` | Compacted v1.0 Issue Bundle JSON (`</` safely escaped) |
| `{{SPOT_SVGS_JSON}}` | Contents of `spots.json` (`</` safely escaped) |
| `{{READER_JS}}` | Contents of `reader.js` |

## Fast Layout Iteration Loop

1. Ingest once into a reusable JSON file:
   ```bash
   python3 skills/broadsheet/scripts/cli.py ingest \
     --from markdown examples/sample-digest.md -o /tmp/issue.json
   ```
2. Copy an existing theme to start your own:
   ```bash
   cp -r skills/broadsheet/assets/themes/new-yorker /tmp/my-ft-theme
   ```
3. Edit `styles.css`, `template.html`, `spots.json`, or `reader.js`, then re-render instantaneously:
   ```bash
   python3 skills/broadsheet/scripts/cli.py render /tmp/issue.json \
     --theme-dir /tmp/my-ft-theme -o /tmp/preview.html
   ```

## Antigravity CSP & Theme Guidelines

To keep themes working cleanly inside Antigravity's HTML artifact sandbox and across Light/Dark themes:

- **No external CDNs** except Antigravity's allowlisted Tailwind script:
  `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`.
- **Use system serif/sans font stacks** rather than remote Google Fonts `<link>` tags.
- **Use semantic host CSS variables** (`var(--background)`, `var(--card)`, `var(--foreground)`, `var(--muted-foreground)`, `var(--border)`, `var(--link)`, `var(--primary)`) for automatic Light/Dark mode contrast, and **never** declare fallback colors on `:root`.
- **Keep SVG spot art inline** inside `spots.json` using `stroke="currentColor"` so drawings automatically adapt to light and dark ink.
- **Stay responsive** from 360px mobile viewports up to wide desktop side panes.
