# Set up Broadsheet in Claude Desktop

These steps run Broadsheet on your computer. To use the hosted server instead, [set up Broadsheet in Claude](claude.md).

You need Python 3.10 or later.

1. Clone the repository:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   ```

2. Copy the contents of [`claude-desktop.json`](../mcp-configs/claude-desktop.json) into your `claude_desktop_config.json` file.
3. Replace `/ABSOLUTE/PATH/TO/` with the path to your clone.
4. Restart Claude Desktop.
5. Optional: Connect **Gmail** in [Connectors](https://claude.ai/customize/connectors).
6. Ask for an issue:

   > Build a Broadsheet issue from these RSS feeds: ...
