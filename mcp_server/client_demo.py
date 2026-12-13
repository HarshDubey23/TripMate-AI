"""Minimal MCP client: starts the TripMate MCP server over stdio and calls its tools, resources and prompts.

Run:  python -m mcp_server.client_demo
"""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().with_name("server.py")


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        tools = await session.list_tools()
        print("Tools:", ", ".join(t.name for t in tools.tools))
        resources = await session.list_resource_templates()
        print("Resource templates:", ", ".join(r.uriTemplate for r in resources.resourceTemplates))
        prompts = await session.list_prompts()
        print("Prompts:", ", ".join(p.name for p in prompts.prompts))

        result = await session.call_tool(
            "search_travel_guide", {"query": "beaches and food", "destination": "Goa", "k": 2}
        )
        print("\nsearch_travel_guide(Goa):")
        for item in result.content:
            print(" ", json.loads(item.text)["section"])

        result = await session.call_tool(
            "estimate_trip_cost",
            {
                "destination": "Goa",
                "days": 5,
                "travellers": 2,
                "flight_per_person": 9500,
                "hotel_per_night": 2000,
            },
        )
        print("\nestimate_trip_cost:", result.content[0].text)

        guide = await session.read_resource("guide://goa")
        print("\nguide://goa starts with:", guide.contents[0].text.splitlines()[0])


if __name__ == "__main__":
    asyncio.run(main())
