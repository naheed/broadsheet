# Contribute to Broadsheet

This guide shows you how to run Broadsheet from source, change it, and open a pull request. To use Broadsheet, see [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md).

## Set up your environment

You need:

- **Python 3.10 or later.** Broadsheet uses only the standard library.
- **Node.js 18 or later.** The tests use Node to check the syntax of generated JavaScript.
- **Playwright with Chromium**, for the browser tests:

  ```bash
  python3 -m pip install playwright==1.66.1
  python3 -m playwright install --with-deps chromium
  ```

Without Playwright, your computer skips the browser tests. Continuous integration (CI) fails if any test is skipped.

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

   The command prints `Valid Issue Bundle v1.1 (1 edition(s)).`

3. Render the bundle, then open the file in your browser:

   ```bash
   python3 skills/broadsheet/scripts/cli.py render /tmp/issue.json \
     --theme editorial --target browser -o /tmp/issue.html
   ```

To see another reading mode, run step 3 again with `--theme brief` or `--theme in-depth`. To do everything at once, use `build`:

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

**Build issues**

| Command | What it does |
| --- | --- |
| `ingest` | Turns Markdown, RSS or Atom feeds, or a Gemini share link into an Issue Bundle |
| `render` | Renders an Issue Bundle as HTML |
| `build` | Runs `ingest` and `render` together |
| `collate` | Combines several daily issues into one |
| `themes` | Lists the reading modes |
| `validate` | Checks an Issue Bundle against the schema |

**Preferences and catch-up**

| Command | What it does |
| --- | --- |
| `init-profile` | Creates your profile, or changes the settings you pass |
| `profile show` | Shows your profile |
| `catchup-window` | Shows the time since your last visit, and the matching Gmail search |
| `filter-digested` | Shows which emails Broadsheet hasn't covered yet |
| `mark-digested` | Records emails as covered |
| `mark-seen` | Records an issue as read, and updates its Story Arcs |

**History**

| Command | What it does |
| --- | --- |
| `save` | Saves a story |
| `recall` | Searches past stories, saved stories, and Story Arcs |
| `arcs` | Lists, matches, renames, or updates Story Arcs |
| `memory-context` | Shows the history that helps an assistant write a story |
| `memory-export`, `memory-import` | Moves your history between computers, or to the hosted server |
| `memory-clear` | Deletes your history |

## How the code is organized

```text
Source                 Issue Bundle              Output
Markdown, RSS, or  ->  JSON, schema v1.1     ->  HTML page (render/engine.py)
Gemini share link      validated, sanitized      MCP tools (mcp_server.py)
(ingest/)              (core/)
```

Sources and themes never call each other. Both depend only on the [Issue Bundle schema](skills/broadsheet/references/schema.md).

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
| `core/clean.py` | Removal of raw links and citation marks from stories |
| `core/profile.py` | Preferences and the catch-up window |
| `core/topic_packs.py` | Starter feed lists |
| `core/repeats.py` | Removal of stories that the reader has finished |
| `core/history.py` | What is kept of each delivered story, and for how long |
| `core/memory.py` | History on your computer |

These files support the hosted server:

| Path | Contains |
| --- | --- |
| `core/oauth.py` | Sign-in |
| `core/cloud_memory.py` | History in Firestore |
| `core/originals.py` | What assistants send for each issue |
| `core/article.py` | Reading public articles |
| `core/library.py` | The shared library of public articles |
| `core/editor.py` | Checks on stories, and the Gemini edit |
| `core/go_deeper.py` | Background for **Go deeper** |

### Other files

| Path | Contains |
| --- | --- |
| `skills/broadsheet/SKILL.md` | Instructions that AI assistants follow |
| `skills/broadsheet/assets/themes/` | The page design for all three reading modes |
| `skills/broadsheet/assets/topic_packs/` | Starter feed lists |
| `skills/broadsheet/assets/mcp_app/magazine.html` | The magazine viewer shown in chat. It shares `themes/editorial/styles.css` with the offline reader. |
| `skills/broadsheet/references/` | Guides for the schema, themes, personalization, and content gathering |
| `plugin.json` | The Antigravity plugin manifest |
| `.claude-plugin/` | The Claude Code manifest and marketplace listing |
| `.codex-plugin/`, `.agents/plugins/` | The Codex manifest and marketplace listing |
| `claude-directory-plugin/` | The version published in the Claude directory. [Each change starts a new review](docs/submit/claude-directory.md#publish-a-new-version). |
| `openai-plugin/` | The skill in the OpenAI submission package |
| `tools/build_openai_zip.py` | Builds and checks the OpenAI submission package |
| `docs/try/` | The [Try Broadsheet](https://naheed.github.io/broadsheet/) page |
| `evals/` | [Content quality checks](evals/README.md) |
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

To build a theme for yourself, follow [Create a theme](skills/broadsheet/references/theme-authoring.md), and load it with `--theme-dir`.

To propose a theme for Broadsheet, first open an issue that explains what the three reading modes can't do. Then:

1. Put its folder in `skills/broadsheet/assets/themes/`. Broadsheet finds any folder there that contains a `theme.json` file.
2. Give it a unique `id` in `theme.json`.
3. Add the theme to `tests/test_pipeline.py` and to the build loop in `.github/workflows/ci.yml`.
4. Add a screenshot at `assets/preview-THEME_ID.png`.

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

To run one file, name it:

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
