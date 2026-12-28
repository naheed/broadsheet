# Create a theme

A theme controls how a Broadsheet issue looks and behaves. You write it in HTML, CSS, and JavaScript.

Run the commands in this guide from the root of the Broadsheet repository.

## Build your first theme

1. Create an issue to test with:

   ```bash
   python3 skills/broadsheet/scripts/cli.py ingest \
     --from markdown examples/sample-digest.md -o /tmp/issue.json
   ```

2. Copy an existing theme:

   ```bash
   cp -r skills/broadsheet/assets/themes/editorial /tmp/my-theme
   ```

3. In `/tmp/my-theme/theme.json`, change `id`, `displayName`, and `description`.
4. Edit `styles.css`, or any other file in the folder.
5. Render the issue with your theme, then open `/tmp/preview.html` in your browser:

   ```bash
   python3 skills/broadsheet/scripts/cli.py render /tmp/issue.json \
     --theme-dir /tmp/my-theme --target browser -o /tmp/preview.html
   ```

Repeat steps 4 and 5 until you're happy with the result. You don't need to create the issue again.

## Theme files

| File | Contains |
| --- | --- |
| `theme.json` | The theme's `id`, `displayName`, `version`, and `description` |
| `template.html` | The page structure, with placeholders for content |
| `styles.css` | Typography, columns, and colors |
| `reader.js` | The code that draws the stories and handles controls |
| `issue_end.js` | Optional. The code that draws the end of the issue |
| `spots.json` | Optional. Small SVG illustrations, each stored under a motif name |

## Template placeholders

Broadsheet replaces these placeholders in `template.html`:

| Placeholder | Replaced with |
| --- | --- |
| `{{PAGE_TITLE}}` | The publication name and issue date, escaped for HTML |
| `{{STYLES}}` | The contents of `styles.css` |
| `{{MAGAZINE_DATA_JSON}}` | The [Issue Bundle](schema.md), sanitized and safe to embed in a script |
| `{{SPOT_SVGS_JSON}}` | The contents of `spots.json`, safe to embed in a script |
| `{{THEME_VERSION}}` | The version in `theme.json` |
| `{{READER_JS}}` | The contents of `reader.js` |
| `{{ISSUE_END_JS}}` | The contents of `issue_end.js`, if the theme has one |
| `{{STATIC_NAME}}`, `{{STATIC_DATE}}`, `{{STATIC_STORIES}}`, `{{STATIC_BRIEF}}`, `{{STATIC_NOTES}}` | The issue as plain HTML, for readers without JavaScript |

## Support Antigravity

Antigravity shows issues in a restricted pane and supplies its own light and dark colors. To work there, a theme must follow these rules:

- **Load only one external file.** Antigravity allows `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`. Don't load other scripts, remote fonts, or remote images.
- **Use system fonts.** Set serif and sans-serif font stacks in `styles.css`.
- **Use Antigravity's color variables.** These are `--background`, `--card`, `--foreground`, `--muted-foreground`, `--border`, `--link`, and `--primary`.
- **Never set colors on `:root`.** They override the reader's theme. For an optional paper color, set it on `body[data-paper="..."]`.
- **Draw illustrations in the text color.** Use `stroke="currentColor"` in `spots.json`, so that they work in light and dark themes.

To test for Antigravity, render with `--target antigravity`. A regular browser doesn't supply the color variables, so check the result in Antigravity itself.

## Check your theme

- [ ] The page works at 360 pixels wide and in a wide desktop window.
- [ ] It's readable in light and dark themes.
- [ ] `node --check reader.js` reports no errors.
- [ ] It handles stories that have no numbers, pull quote, or "Why it matters" note. RSS stories have none of these.
- [ ] It builds with `--offline`. The build fails if the page still loads an external file.

To propose your theme for Broadsheet, see [Add a theme](https://github.com/naheed/broadsheet/blob/main/CONTRIBUTING.md#add-a-theme).
