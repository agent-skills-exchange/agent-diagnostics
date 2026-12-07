#!/usr/bin/env python3
"""Protocol-layer smoke test; run with the pinned official MCP SDK."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import sys
import unittest


SCRIPTS = Path(__file__).resolve().parents[2] / "skills/log-analysis/scripts"
sys.path.insert(0, str(SCRIPTS))
from jev_mcp_adapter import create_server
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

def no_provider(state):
    raise AssertionError("listing tools must not call a provider")

from mcp import Client  # noqa: E402


class JevPreloopMCPProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_exposes_exactly_one_read_only_tool(self):
        async with Client(create_server(advisor=no_provider, server_factory=MCPServer, tool_error=ToolError)) as client:
            result = await client.list_tools()
        self.assertEqual([tool.name for tool in result.tools], ["jev_ci_triage"])
        tool = result.tools[0]
        self.assertEqual(set(tool.input_schema["properties"]), {"envelope"})
        description = (tool.description or "").lower()
        self.assertIn("pre-sanitized", description)
        self.assertIn("cheapest next proof", description)


if __name__ == "__main__":
    unittest.main()
