"""Use Broadsheet with the OpenAI Agents SDK, through the local MCP server.

Requirements:
    pip install openai-agents
    export OPENAI_API_KEY="sk-..."
"""

import asyncio
from pathlib import Path

from agents import Agent, Runner
from agents.mcp import MCPServerStdio

BROADSHEET_MCP = Path("/ABSOLUTE/PATH/TO/broadsheet/skills/broadsheet/scripts/mcp_server.py")


async def main() -> None:
    async with MCPServerStdio(
        name="Broadsheet",
        params={
            "command": "python3",
            "args": [str(BROADSHEET_MCP)],
        },
    ) as broadsheet_mcp:
        editor = Agent(
            name="Morning Editor",
            instructions=(
                "Use the Broadsheet tools to turn feeds or newsletter notes into one short issue, "
                "and save it as an HTML file."
            ),
            mcp_servers=[broadsheet_mcp],
        )
        result = await Runner.run(
            editor,
            "List the Broadsheet reading modes, then build an in-depth issue from https://blog.python.org/feeds/posts/default",
        )
        print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main())
