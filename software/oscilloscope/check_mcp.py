"""Exercise real MCP stdio initialization and schemas, optionally *IDN?."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED = {
    "scope_discover", "scope_identify", "scope_get_state", "scope_measure", "scope_capture_waveform",
    "scope_capture_channels", "scope_configure_channel", "scope_configure_timebase",
    "scope_configure_acquisition", "scope_configure_horizontal_position", "scope_configure_trigger",
    "scope_acquisition", "scope_wait_for_stop", "scope_save_screenshot",
}


async def check(hardware: bool = False) -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("server.py"))],
        env={**os.environ},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            missing = EXPECTED - tools
            if missing:
                raise RuntimeError(f"Missing tools: {sorted(missing)}")
            bad = await session.call_tool("scope_measure", {"channel": 0, "measurement": "MEAN"})
            text = " ".join(getattr(c, "text", "") for c in bad.content)
            if not bad.isError or "channel must be an integer from 1 to 4" not in text:
                raise RuntimeError("Invalid channel was accepted")
            print(json.dumps({"server": init.serverInfo.model_dump(), "tools": sorted(tools),
                              "invalid_input_rejected": True}, indent=2))
            if hardware:
                idn = await session.call_tool("scope_identify", {})
                if idn.isError:
                    raise RuntimeError("MCP works, but the physical scope did not answer *IDN?.")
                print(idn.model_dump_json(indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hardware", action="store_true")
    asyncio.run(check(parser.parse_args().hardware))
