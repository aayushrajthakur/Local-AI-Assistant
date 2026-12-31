import asyncio
import json
import sys
import threading
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


APP_DIR = Path(__file__).resolve().parent.parent


class MCPToolHost:
    """Host the bundled MCP tools over a local stdio server connection."""

    LOCATION_TOOLS = {
        "get_current_location",
        "measure_distance_from_current_location",
        "get_current_weather_at_current_location",
        "show_map_at_current_location",
    }
    DEFAULT_TOOL_TIMEOUT_SECONDS = 30
    LOCATION_TOOL_TIMEOUT_SECONDS = 45

    def __init__(self):
        self._ready = threading.Event()
        self._loop = None
        self._shutdown_event = None
        self._thread = None
        self._session = None
        self._tools = []
        self._error = None
        self._location_access_enabled = False

    def set_location_access(self, enabled):
        """Set whether this desktop-app session may call current-location tools."""
        self._location_access_enabled = bool(enabled)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=20):
            raise TimeoutError("Timed out while starting the local MCP tools.")
        if self._error:
            raise RuntimeError(f"Could not start local MCP tools: {self._error}") from self._error

    def restart(self):
        """Restart the bundled MCP server without restarting the desktop app."""
        self.close()
        self._ready = threading.Event()
        self._loop = None
        self._shutdown_event = None
        self._thread = None
        self._session = None
        self._tools = []
        self._error = None
        self.start()

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._shutdown_event = asyncio.Event()
        self._loop.run_until_complete(self._serve())
        self._loop.close()

    async def _serve(self):
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "assistant_app.mcp_tools.server"],
            cwd=str(APP_DIR),
        )
        try:
            async with stdio_client(parameters) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    self._session = session
                    await session.initialize()
                    response = await session.list_tools()
                    self._tools = response.tools
                    self._ready.set()
                    await self._shutdown_event.wait()
        except Exception as exc:
            self._error = exc
            self._ready.set()

    def ollama_tools(self):
        if not self._session:
            return []
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.inputSchema or {
                        "type": "object",
                        "properties": {},
                    },
                },
            }
            for tool in self._tools
        ]

    def call_tool(self, name, arguments):
        if name not in {tool.name for tool in self._tools}:
            raise ValueError(f"Tool {name!r} is not provided by the local MCP server.")
        if name in self.LOCATION_TOOLS and not self._location_access_enabled:
            raise PermissionError(
                "Location access is disabled for this app session."
            )
        if not self._session or not self._loop:
            raise RuntimeError("The local MCP tool host is not connected.")
        future = asyncio.run_coroutine_threadsafe(
            self._session.call_tool(name, arguments),
            self._loop,
        )
        timeout = (
            self.LOCATION_TOOL_TIMEOUT_SECONDS
            if name in self.LOCATION_TOOLS
            else self.DEFAULT_TOOL_TIMEOUT_SECONDS
        )
        result = future.result(timeout=timeout)
        if result.isError:
            messages = [item.text for item in result.content if hasattr(item, "text")]
            raise RuntimeError("; ".join(messages) or f"MCP tool {name!r} failed.")
        messages = [item.text for item in result.content if hasattr(item, "text")]
        if messages:
            return "\n".join(messages)
        if result.structuredContent is not None:
            return json.dumps(result.structuredContent, ensure_ascii=False)
        return "Tool completed without text output."

    def close(self):
        if (
            not self._loop
            or not self._shutdown_event
            or not self._thread
            or not self._thread.is_alive()
        ):
            return
        self._loop.call_soon_threadsafe(self._shutdown_event.set)
        self._thread.join(timeout=5)
        if self._thread.is_alive():
            raise TimeoutError("The MCP host did not stop within five seconds.")
