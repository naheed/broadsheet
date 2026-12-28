<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>Understand what changed without clearing your inbox.</strong></p>
  <p>
    <a href="https://naheed.github.io/broadsheet/">Try it</a> &middot;
    <a href="#build-an-issue-from-source">Quickstart</a> &middot;
    <a href="#set-up-broadsheet">Set up</a> &middot;
    <a href="#read-an-issue">Reader</a> &middot;
    <a href="#privacy-and-security">Privacy</a> &middot;
    <a href="#documentation">Documentation</a>
  </p>
</div>

Broadsheet turns the newsletters, blogs, and feeds you follow into one short issue, inside your AI assistant.

Your assistant gathers what arrived since your last visit. Repeat coverage becomes one story, with links to the original sources.

![A newsletter inbox with nine unread emails, next to the same news as a single-column Broadsheet issue](assets/hero-before-after.png)

**New here?** The [Try Broadsheet guide](https://naheed.github.io/broadsheet/) shows a sample issue, then helps you connect your app in about three minutes. You don't need to code.

## Set up Broadsheet

| Your app | How Broadsheet runs | Where your history is kept |
| --- | --- | --- |
| [Claude](docs/setup/claude.md), [ChatGPT](docs/setup/chatgpt.md), [Gemini](docs/setup/gemini.md), or [Muse](docs/setup/muse.md) | Hosted server | In your Broadsheet account, on all your devices |
| [Google Antigravity](docs/setup/antigravity.md), [Claude Code](docs/setup/claude-code.md), or [OpenAI Codex](docs/setup/codex.md) | Plugin | On your computer |
| [Claude Desktop](docs/setup/claude-desktop.md), [Cursor](docs/setup/cursor.md), or the [OpenAI Agents SDK](docs/setup/openai-agents-sdk.md) | Server on your computer | On your computer |

The hosted server's address is `https://broadsheet-mcp.cloud.run/mcp/v2`. You sign in with Google, which only identifies you.

## Ask for an issue

Use newsletters in Gmail, public feeds, or pasted text. For Gmail, [connect it to your assistant](docs/PLATFORM_EXPERIENCE.md#choose-your-sources), not to Broadsheet.

| To do this | Ask |
| --- | --- |
| Start with your Gmail newsletters | "Set up Broadsheet with my Gmail." |
| Catch up | "Catch me up in Broadsheet." |
| Read feeds as one issue | "Build a Broadsheet issue from these RSS feeds: ..." |
| Use text you have | "Turn these into a Broadsheet issue: ..." |
| Stop seeing a story, on the hosted server | "Mark the first story read." |
| Find a story you saved | "Find my saved Broadsheet stories about inference pricing." |

## Read an issue

Each story opens in place:

1. **Summary:** the headline, one sentence, "Why it matters", and the sources.
2. **Keep reading:** the full story, with key numbers and a quote when the sources have them.
3. **Go deeper:** the background, what's disputed or new, and what to read in the original. It can take up to a minute.

When a story continues over weeks, Broadsheet links the updates into a timeline called a **Story Arc**.

![A Broadsheet story opened to Keep reading, showing the summary, sources, three key numbers, a quote, and the start of the full reporting](assets/hero-zero-overlap.png)

AI assistants make mistakes. Before you rely on a number, open the source beside the story.

## Build an issue from source

You need Git and Python 3.10 or later. There are no packages to install.

```bash
git clone https://github.com/naheed/broadsheet.git
cd broadsheet
python3 skills/broadsheet/scripts/cli.py build \
  --from markdown examples/sample-digest.md \
  --theme editorial --target browser -o broadsheet.html
```

Open `broadsheet.html` in your browser. For feeds and other options, see [Use Broadsheet in a terminal](docs/setup/terminal.md).

## Privacy and security

- **Your assistant** processes what you share in a conversation, under its own terms.
- **Gmail:** Your assistant reads your mail through its own connection. Broadsheet has no access to your account.
- **On the hosted server,** we keep the content you share with us to serve you. The server sends stories, and the public articles behind them, to Google's Gemini API to edit your issue and find background.
- **On your computer,** your history stays in `~/.config/broadsheet/`. The scripts send us nothing.
- **To delete your data,** ask your assistant to "delete my Broadsheet data". On your computer, run `python3 skills/broadsheet/scripts/cli.py memory-clear`.

Read the [privacy policy](PRIVACY.md), the [security model](docs/SECURITY.md), and the [terms of service](TERMS.md).

## Documentation

**Use Broadsheet**

- [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md)
- [Personalize your issues](skills/broadsheet/references/personalization.md)
- [Create a theme](skills/broadsheet/references/theme-authoring.md)

**Build and host**

- [Contribute to Broadsheet](CONTRIBUTING.md)
- [Issue Bundle reference](skills/broadsheet/references/schema.md)
- [Content gathering guide](skills/broadsheet/references/aggregation-guide.md)
- [Deploy the MCP server](docs/DEPLOYMENT.md)
- [Check content quality](evals/README.md)
- [Submit Broadsheet to each platform](docs/MARKETPLACE_SUBMISSION.md)

**About the product**

- [Product one-pager](docs/PRODUCT_ONE_PAGER.md)
- [Product narrative](docs/PRODUCT_NARRATIVE.md)
- [Idea backlog](docs/PRODUCT_BACKLOG.md)
- [Writing principles](docs/WRITING_PRINCIPLES.md)

## License

Broadsheet is available under the [MIT License](LICENSE).
