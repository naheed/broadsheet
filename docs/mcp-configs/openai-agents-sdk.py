"""Minimal OpenAI Agents SDK example wiring Broadsheet via local stdio MCP.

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
                "Use Broadsheet MCP tools to turn RSS feeds or newsletter notes into a "
                "zero-overlap morning magazine issue and save it as standalone HTML."
            ),
            mcp_servers=[broadsheet_mcp],
        )
        result = await Runner.run(
            editor,
            "List available Broadsheet reading modes, then build an issue from my notes in technical.",
        )
        print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main())
