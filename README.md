<div align="center">
  <img src="assets/logo.svg" alt="Broadsheet logo" width="88" height="88" />
  <h1>Broadsheet</h1>
  <p><strong>Understand what changed without clearing your inbox.</strong></p>
  <p>
    <a href="https://naheed.github.io/broadsheet/">Try it</a> &middot;
    <a href="#quickstart-for-developers">Quickstart</a> &middot;
    <a href="#install-broadsheet">Install</a> &middot;
    <a href="#read-an-issue">Reader</a> &middot;
    <a href="#privacy-and-security">Privacy</a> &middot;
    <a href="#documentation">Documentation</a>
  </p>
</div>

Broadsheet turns the newsletters, blogs, and feeds you follow into one short issue, inside your AI assistant.

When you check in, your assistant gathers what arrived since your last visit and merges repeat coverage into one story. Each story links to its original sources.

![A newsletter inbox with nine unread emails, next to the same news as a single-column Broadsheet issue](assets/hero-before-after.png)

## Try it without code

**Not a developer, or only curious?** Start with the **[Try Broadsheet guide](https://naheed.github.io/broadsheet/)**. You can read a sample issue first. Then pick Claude, ChatGPT, Gemini, or Muse, and follow the steps to connect it. Setup takes about three minutes, and you don't install anything.

## Quickstart for developers

**Using Google Antigravity, Claude Code, or Codex?** [Install the plugin](#install-the-plugin), then [ask for an issue](#ask-for-an-issue). You don't need to clone this repository.

To see an issue without an AI assistant, build the sample. You need Git and Python 3.10 or later. There are no packages to install.

1. Clone the repository and build the issue:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   cd broadsheet
   python3 skills/broadsheet/scripts/cli.py build \
     --from markdown examples/sample-digest.md \
     --theme editorial --target browser -o broadsheet.html
   ```

2. Open `broadsheet.html` in your browser. You see an issue with three stories. Select **Keep reading** on any of them.

To use a live feed, replace the `--from` line with `--from rss` and the feed's address. Without an assistant, the scripts don't merge different articles about the same event or write "Why it matters" notes.

## Install Broadsheet

Choose one option. Each one remembers what you've read.

| Where you read | What to install | Where your history is kept |
| --- | --- | --- |
| ChatGPT, Claude, Gemini, or Muse on the web or your phone | [Hosted server](#connect-to-the-hosted-server) | In your Broadsheet account, on all your devices |
| Google Antigravity, Claude Code, or Codex | [Plugin](#install-the-plugin) | On your computer |
| Claude Desktop, Cursor, or the OpenAI Agents SDK | [Broadsheet on your computer](#run-broadsheet-on-your-computer) | On your computer |

You can [move your history](docs/PLATFORM_EXPERIENCE.md#choose-how-to-run-broadsheet) between the hosted and local versions. For steps for each app, see [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md).

### Connect to the hosted server

Add this address to your assistant as a custom connector, and choose OAuth if it asks:

```text
https://broadsheet-mcp.cloud.run/mcp/v2
```

If Muse asks for a client ID, enter `muse`. There is no secret.

Then sign in once with Google. Broadsheet uses the sign-in to identify you and doesn't ask for access to your Gmail.

### Install the plugin

You need Python 3.10 or later.

**Google Antigravity**

```bash
agy plugin install https://github.com/naheed/broadsheet
```

**Claude Code**

```bash
claude plugin marketplace add naheed/broadsheet
claude plugin install broadsheet@naheed-broadsheet
```

**OpenAI Codex**

```bash
codex plugin marketplace add naheed/broadsheet
```

Then turn on **Broadsheet** in the Codex plugin directory.

### Run Broadsheet on your computer

Use this option for Claude Desktop, Cursor, or the OpenAI Agents SDK. Your app starts a local Model Context Protocol (MCP) server, so there is no web address to add. If you installed the plugin, skip this section.

1. Clone this repository.
2. Copy the [configuration for your app](docs/mcp-configs/).
3. Set the path in it to `skills/broadsheet/scripts/mcp_server.py` in your clone.

## Choose where your news comes from

Broadsheet has no news of its own, and it can't open your inbox. Your assistant reads your sources and passes them to Broadsheet. Choose at least one:

| Source | What to do first | Then ask |
| --- | --- | --- |
| **Gmail** | [Connect Gmail to your assistant](docs/PLATFORM_EXPERIENCE.md#connect-gmail), not to Broadsheet. | "Read the newsletters in my Gmail from the last 3 days, then use Broadsheet to turn them into one short issue." |
| **Links** | Find each newsletter's public feed. On Substack, add `/feed` to the end of the newsletter's web address. | "Use Broadsheet to make one short issue from these feeds: ..." |
| **Pasted text** | Copy the text of two or three newsletters. | "Use Broadsheet to turn the newsletters below into one short issue." |

Gmail is the only inbox we support today. Outlook connects in Claude, ChatGPT, and Codex, but [isn't tested with Broadsheet yet](skills/broadsheet/references/email-providers.md).

## Ask for an issue

| To do this | Ask |
| --- | --- |
| Set up Broadsheet with your Gmail newsletters | "Set up Broadsheet with my Gmail." |
| Catch up after a few days away | "Catch me up on my newsletters since my last Broadsheet check-in." |
| Read feeds as one issue | "Build a Broadsheet issue from these RSS feeds: ..." |
| Stop seeing a story, on the hosted server | "Mark the first story read." |
| Find a story you saved | "Find my saved Broadsheet stories about inference pricing." |

## Read an issue

Each story opens in place, one step at a time:

| Step | What you see |
| --- | --- |
| **Summary** | A headline, a one-sentence summary, a "Why it matters" note, and the sources. |
| **Keep reading** | The full reporting, with key numbers and a quote when the sources have them. |
| **Go deeper** | The background, what the original shows, what's disputed or new, and what to read in it. Your assistant prepares this for the top one or two stories. For any other story, ask your assistant to go deeper. It can take up to a minute. |

When a story continues over weeks, Broadsheet links the updates into a timeline called a **Story Arc**. Short updates go in a list called **In brief** at the end.

To open every story at **Keep reading**, build the issue with `--theme in-depth`.

![A Broadsheet story opened to Keep reading, showing the summary, sources, three key numbers, a quote, and the start of the full reporting](assets/hero-zero-overlap.png)

AI assistants make mistakes. Before you rely on a number, open the source linked beside the story.

## Privacy and security

- **Your assistant:** Your AI provider processes whatever you share in a conversation, under its own terms.
- **Gmail:** Your assistant reads your mail through its own connection. Broadsheet has no access to your account, and it tells your assistant never to change labels or mark messages as read.
- **On your computer:** The plugin keeps your reading history in `~/.config/broadsheet/memory.db`. It stores past stories, saved stories, Story Arcs, and links you've seen, but not the text of your emails. The scripts send us no analytics and no content. To delete the history, run `python3 skills/broadsheet/scripts/cli.py memory-clear`.
- **On the hosted server:** Your account holds your preferences, past stories, saved stories, Story Arcs, and links you've seen, but not the text of your emails. The server sends each issue's draft to Google's Gemini API for editing, with storage turned off. Request logs are kept for 30 days. To start over but keep your preferences and saved stories, ask your assistant to "reset my reading history". To delete everything, ask it to "delete my Broadsheet data".

For details, see the [privacy policy](PRIVACY.md), the [security model](docs/SECURITY.md), and the [terms of service](TERMS.md).

## Documentation

**Use Broadsheet**

- [Try Broadsheet](https://naheed.github.io/broadsheet/): a guide for first-time readers, no code needed.
- [Set up Broadsheet](docs/PLATFORM_EXPERIENCE.md) in your app.
- [Personalize your issues](skills/broadsheet/references/personalization.md) with a title, reader lens, and default sources.
- [Email connections](skills/broadsheet/references/email-providers.md): Gmail and Outlook.
- [Create a theme](skills/broadsheet/references/theme-authoring.md) with HTML, CSS, and JavaScript.

**Build and host**

- [Contribute to Broadsheet](CONTRIBUTING.md): architecture, local development, and tests.
- [Issue Bundle reference](skills/broadsheet/references/schema.md): the JSON format that connects sources to themes.
- [Content gathering guide](skills/broadsheet/references/aggregation-guide.md): the rules your assistant follows when it writes an issue.
- [Deploy the MCP server](docs/DEPLOYMENT.md) on Google Cloud Run.
- [Submit to plugin directories](docs/MARKETPLACE_SUBMISSION.md) (for maintainers).

**About the product**

- [Product one-pager](docs/PRODUCT_ONE_PAGER.md): goals, principles, and what we won't build.
- [Product narrative](docs/PRODUCT_NARRATIVE.md): the launch story (draft).
- [Idea backlog](docs/PRODUCT_BACKLOG.md): reader research and experiments.
- [Writing principles](docs/WRITING_PRINCIPLES.md): how we write docs.

## License

Broadsheet is available under the [MIT License](LICENSE).
