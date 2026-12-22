# Contributing to Broadsheet

Broadsheet is designed so visual designers and backend/content builders can contribute independently.

## 1. Adding or Customizing a Visual Theme

You do **not** need to write Python to build a new magazine theme.

1. Duplicate `skills/broadsheet/assets/themes/new-yorker/` into `skills/broadsheet/assets/themes/<your-theme>/`.
2. Update `theme.json` with a unique `id`, `displayName`, `version`, and `description`.
3. Customize `template.html`, `styles.css`, `reader.js`, and `spots.json`.
4. Follow the CSP and semantic theming checklist in [theme-authoring.md](skills/broadsheet/references/theme-authoring.md):
   - Only use Antigravity's allowlisted Tailwind CDN (`https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`).
   - Do not declare fallback colors on `:root`; use host semantic CSS variables (`--background`, `--card`, `--foreground`, `--muted-foreground`, `--border`).
   - Ensure your rendered `<script>` passes `node --check`.
5. Test your theme against `examples/sample-digest.md`:
   ```bash
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme <your-theme> -o /tmp/test-theme.html
   ```

## 2. Adding a New Content Ingestion Adapter

1. Add a new module under `skills/broadsheet/scripts/ingest/<source>_adapter.py` using Python 3.10+ standard library only.
2. Output a valid **Issue Bundle JSON v1.0** via `core.schema.build_bundle(...)` (see [schema.md](skills/broadsheet/references/schema.md)).
3. Unwrap links with `core.urls.unwrap_url` and classify beats with `core.rubrics.classify_rubric`.
4. Register the new `--from` choice in `skills/broadsheet/scripts/cli.py`.
5. Add unit tests with synthetic fixtures in `tests/test_pipeline.py` (never commit personal emails, credentials, or private URLs).

## 3. Running Verification Locally

```bash
python3 -m unittest discover -s tests -v
agy plugin validate --strict .
```
