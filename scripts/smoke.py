"""Start the server over stdio and check it lists its tools (no API key, no network calls)."""
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

EXPECTED = {"list_presets", "digitize_logo", "job_status", "download_design", "get_usage", "get_pricing", "health_check"}


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "stitch_mcp"], env={"STITCH_API_KEY": "tsk_smoke"})
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        names = {t.name for t in (await s.list_tools()).tools}
    missing = EXPECTED - names
    print(sorted(names))
    sys.exit(f"missing tools: {sorted(missing)}" if missing else 0)


asyncio.run(main())
