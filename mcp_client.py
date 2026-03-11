#!/usr/bin/env python3
"""MCP Client — robust connection with clean shutdown."""

import asyncio
import sys
from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from typing import Any, Dict, List


class MCPClient:
    def __init__(self, server_script_path: str):
        self.server_script_path = server_script_path
        self.session: ClientSession | None = None
        self._exit_stack: AsyncExitStack | None = None
        self._connected = False

    async def connect(self):
        """Connect to the MCP server subprocess."""
        self._exit_stack = AsyncExitStack()
        server_params = StdioServerParameters(
            command=sys.executable,          # use the exact running Python
            args=[self.server_script_path],
            env=None,
        )
        stdio_transport = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        read_stream, write_stream = stdio_transport
        self.session = await self._exit_stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self.session.initialize()
        self._connected = True
        print(f"[MCP] Connected: {self.server_script_path}")

    async def get_available_tools(self) -> List[Dict[str, Any]]:
        if not self.session:
            return []
        result = await self.session.list_tools()
        tools = result.tools if hasattr(result, "tools") else result
        return [
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.inputSchema,
            }
            for t in tools
        ]

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        if not self.session:
            return "MCP client not connected."
        result = await self.session.call_tool(tool_name, arguments)
        if result.content:
            c = result.content[0]
            return c.text if hasattr(c, "text") else str(c)
        return "No result"

    async def close(self):
        """
        Shut down the MCP client.
        Swallows ALL exceptions — including CancelledError — so uvicorn
        shutdown never crashes with 'Application shutdown failed'.
        """
        if not self._connected or self._exit_stack is None:
            return
        self._connected = False
        try:
            # Give it 2 s; if cancelled or timed-out just move on
            await asyncio.wait_for(self._exit_stack.aclose(), timeout=2.0)
        except Exception:
            pass   # intentionally silent — subprocess will be reaped by OS
        finally:
            self._exit_stack = None
            self.session = None
