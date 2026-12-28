# Set up Broadsheet

Pick your app, then follow its page.

## In a chat app

You sign in once with Google. Your history follows you across apps and devices.

| App | Where you read | Gmail |
| --- | --- | --- |
| [Claude](setup/claude.md) | In the chat | Yes |
| [ChatGPT](setup/chatgpt.md) | In the chat | Yes |
| [Gemini](setup/gemini.md) | In the chat | Yes |
| [Muse](setup/muse.md) | In the chat | No |

## On your computer

You need Python 3.10 or later. Your history stays in a file on your computer.

| App | Where you read | Gmail |
| --- | --- | --- |
| [Google Antigravity](setup/antigravity.md) | A pane beside the chat | Yes |
| [Claude Code](setup/claude-code.md) | Your browser | Yes |
| [OpenAI Codex](setup/codex.md) | Your browser | Yes |
| [Claude Desktop](setup/claude-desktop.md) | Your browser | Yes |
| [Cursor](setup/cursor.md) | Your browser | No |
| [OpenAI Agents SDK](setup/openai-agents-sdk.md) | HTML or JSON in your code | No |
| [Terminal](setup/terminal.md) | Your browser | No |

## Choose your sources

| Source | What to do |
| --- | --- |
| **Gmail** | Connect Gmail to your assistant, not to Broadsheet. Your app's page has the steps. |
| **Links** | Paste feed addresses. On Substack, add `/feed` to the end of the newsletter's web address. |
| **Pasted text** | Paste the text of your newsletters or notes. |

Broadsheet tells your assistant to only read your mail, and never to label, archive, or mark it as read.

Outlook also connects to Claude, ChatGPT, and Codex, but it [isn't tested with Broadsheet yet](../skills/broadsheet/references/email-providers.md).

## Move your history

You can move your history between the hosted server and your computer.

**To the hosted server**

1. From your copy of the repository, run:

   ```bash
   python3 skills/broadsheet/scripts/cli.py memory-export -o broadsheet-memory.json
   ```

2. Attach the file in your assistant, and ask it to "import this snapshot into Broadsheet".

**To your computer**

1. Ask your assistant to "export a snapshot of my Broadsheet data", and save it as `broadsheet-memory.json`.
2. From your copy of the repository, run:

   ```bash
   python3 skills/broadsheet/scripts/cli.py memory-import broadsheet-memory.json --merge
   ```

   Covered links lose their connection to Story Arcs, so a follow-up story might start a new arc.

## Next steps

- [Personalize your issues](../skills/broadsheet/references/personalization.md)
- [Read the privacy policy](../PRIVACY.md)
