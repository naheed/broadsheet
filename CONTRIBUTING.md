# Contribute to Broadsheet

This guide shows you how to run Broadsheet from source, find your way around the code, add a theme or a content source, and prepare a pull request.

If you want to use Broadsheet rather than change it, see [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md).

## Set up your environment

You need:

- **Python 3.10 or later.** Broadsheet uses only the standard library, so you don't need a virtual environment to run it.
- **Node.js 18 or later.** The tests use Node to check the syntax of generated JavaScript.
- **Playwright with Chromium**, for the browser tests:

  ```bash
  python3 -m pip install playwright==1.66.1
  python3 -m playwright install --with-deps chromium
  ```

Without Playwright, the browser tests are skipped on your computer. Continuous integration (CI) fails if any test is skipped.

## Build your first issue

Broadsheet works in two steps. It turns a source into an **Issue Bundle**, which is a JSON file, and then renders that bundle as an HTML page.

1. Turn the sample digest into an Issue Bundle:

   ```bash
   python3 skills/broadsheet/scripts/cli.py ingest \
     --from markdown examples/sample-digest.md \
     --date 2026-12-22 -o /tmp/issue.json
   ```

2. Check the bundle:

   ```bash
   python3 skills/broadsheet/scripts/cli.py validate /tmp/issue.json
   ```

   The command prints `Valid Issue Bundle v1.0 (1 edition(s)).`

3. Render the bundle, then open the file in your browser:

   ```bash
   python3 skills/broadsheet/scripts/cli.py render /tmp/issue.json \
     --theme editorial --target browser -o /tmp/issue.html
   ```

To see the same issue in another mode, run step 3 again with `--theme brief` or `--theme in-depth`. To do both steps at once, use `build`:

```bash
python3 skills/broadsheet/scripts/cli.py build \
  --from rss examples/sample-feed.xml \
  --theme brief --target browser -o /tmp/rss.html
```

### Choose a render target

| Option | Use it for |
| --- | --- |
| `--target antigravity` (default) | The Antigravity artifact pane, which supplies the colors for light and dark themes |
| `--target browser` | Any web browser. The page includes its own light and dark colors. |
| `--target browser --offline` | A browser page that loads nothing from the internet |

## CLI commands

Run each command as `python3 skills/broadsheet/scripts/cli.py COMMAND`. For its options, add `--help`.

| Command | What it does |
| --- | --- |
| `ingest` | Turns Markdown, RSS or Atom feeds, or a Gemini share link into an Issue Bundle |
| `render` | Renders an Issue Bundle as HTML |
| `build` | Runs `ingest` and `render` together |
| `themes` | Lists the reading modes |
| `validate` | Checks an Issue Bundle against the schema |
| `init-profile` | Creates your profile, or changes the settings you pass |
| `catchup-window` | Shows the time since your last visit, and the matching Gmail search |
| `mark-seen` | Records an issue as read, and updates its Story Arcs |
| `save` | Saves a story |
| `recall` | Searches past stories, saved stories, and Story Arcs |
| `arcs` | Lists Story Arcs or adds an update to one |
| `memory-clear` | Deletes your reading memory |

## How the code is organized

```text
Source                 Issue Bundle              Output
Markdown, RSS, or  ->  JSON, schema v1.0     ->  HTML page (render/engine.py)
Gemini share link      validated, sanitized      MCP tools (mcp_server.py)
(ingest/)              (core/)
```

Sources and themes never call each other. Both depend only on the [Issue Bundle schema](skills/broadsheet/references/schema.md), so you can change one without touching the other.

### Python code

These paths are relative to `skills/broadsheet/scripts/`.

| Path | Contains |
| --- | --- |
| `cli.py` | The command-line interface |
| `mcp_server.py` | The MCP server, for local (`stdio`) and HTTP connections |
| `ingest/` | One adapter for each source: Markdown, RSS or Atom, and Gemini share links |
| `render/engine.py` | Theme discovery and HTML output |
| `core/schema.py` | The Issue Bundle format and its validation |
| `core/net.py` | Safe network requests |
| `core/sanitize.py` | HTML and link sanitizing |
| `core/urls.py` | Redirect unwrapping and tracking-parameter removal |
| `core/metrics.py` | Key numbers, pull quotes, and overlap checks |
| `core/rubrics.py` | Section labels and illustrations |
| `core/profile.py` | Preferences and the catch-up window |
| `core/history.py` | What is kept of each delivered story, and for how long |
| `core/memory.py` | Seen links, saved stories, and Story Arcs |

### Other files

| Path | Contains |
| --- | --- |
| `skills/broadsheet/SKILL.md` | Instructions that AI assistants follow |
| `skills/broadsheet/assets/themes/` | The three reading modes |
| `skills/broadsheet/assets/mcp_app/magazine.html` | The magazine viewer shown in chat. It shares `themes/editorial/styles.css` with the offline reader. |
| `skills/broadsheet/references/` | Guides for the schema, themes, personalization, and content gathering |
| `plugin.json` | The Antigravity plugin manifest |
| `.claude-plugin/` | The Claude Code manifest and marketplace listing |
| `.codex-plugin/`, `.agents/plugins/` | The Codex manifest and marketplace listing |
| `claude-directory-plugin/` | The version published in the Claude directory. [Each change starts a new review](docs/submit/claude-directory.md#publish-a-new-version). |
| `tools/build_openai_zip.py` | Builds and checks the OpenAI submission package |
| `examples/` | Made-up sample content for tests and demos |
| `tests/` | The test suite |

## Run the MCP server

Start the local server the way a desktop app does:

```bash
python3 skills/broadsheet/scripts/mcp_server.py
```

Or start the HTTP server, which behaves like the hosted one:

```bash
python3 skills/broadsheet/scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8787
```

In a second terminal, check that it's running:

```bash
curl -sS http://127.0.0.1:8787/health
```

To try the tools and the magazine viewer, run `npx @modelcontextprotocol/inspector` and connect to `http://127.0.0.1:8787/mcp`.

## Test the plugin in an assistant

Run these commands from the root of the repository.

**Google Antigravity**

```bash
agy plugin validate --strict .
agy plugin install .
```

**Claude Code**

```bash
claude plugin validate --strict .
claude --plugin-dir .
```

**OpenAI Codex**

```bash
codex plugin marketplace add .
```

## Add a theme

You can create a theme with HTML, CSS, and JavaScript, without changing any Python. To build one, follow [Create a theme](skills/broadsheet/references/theme-authoring.md).

To include your theme in Broadsheet:

1. Put its folder in `skills/broadsheet/assets/themes/`. Broadsheet finds any folder there that contains a `theme.json` file.
2. Give it a unique `id` in `theme.json`.
3. Add the theme to `tests/test_pipeline.py` and to the build loop in `.github/workflows/ci.yml`.
4. Add a screenshot at `assets/preview-THEME_ID.png`.

Broadsheet ships three reading modes because each serves a different way of reading. Before you propose a fourth, open an issue that explains what the existing three can't do. A theme that you keep for yourself doesn't need approval. Load it with `--theme-dir`.

## Add a content source

1. Create `skills/broadsheet/scripts/ingest/SOURCE_adapter.py`. Use only the standard library.
2. Make every network request through `core/net.py`, which blocks private addresses and limits redirects and size.
3. Clean and classify the content with the existing helpers in `core/`.
4. Return the result of `core.schema.build_bundle(...)`.
5. Add your source to the `--from` option in `cli.py`.
6. Add tests that use made-up content.

## Run the tests

```bash
python3 -m unittest discover -s tests -v
```

The suite covers the content pipeline, the MCP server, security controls, the magazine viewer, and plugin packaging. To run one file, name it:

```bash
python3 -m unittest tests/test_pipeline.py
```

## Open a pull request

Before you open a pull request, check that:

- [ ] All tests pass, with none skipped.
- [ ] You added no Python packages to the scripts.
- [ ] No personal data or secrets appear in code, docs, or test content.
- [ ] `cli.py` and `mcp_server.py` are still executable.
- [ ] Theme changes set no colors on `:root` for the Antigravity target.
- [ ] No `__pycache__` files are included.
- [ ] If you changed behavior, you updated the docs that describe it, including `PRIVACY.md` and `docs/SECURITY.md`.
- [ ] Docs follow the [writing principles](docs/WRITING_PRINCIPLES.md).
