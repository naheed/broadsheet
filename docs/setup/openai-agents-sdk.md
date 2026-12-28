# Use Broadsheet with the OpenAI Agents SDK

You need Python 3.10 or later, and an OpenAI API key in `OPENAI_API_KEY`.

1. Clone the repository, and install the SDK:

   ```bash
   git clone https://github.com/naheed/broadsheet.git
   python3 -m pip install openai-agents
   ```

2. In [`openai-agents-sdk.py`](../mcp-configs/openai-agents-sdk.py), set `BROADSHEET_MCP` to the path of `skills/broadsheet/scripts/mcp_server.py` in your clone.
3. From your clone, run the example:

   ```bash
   python3 docs/mcp-configs/openai-agents-sdk.py
   ```
