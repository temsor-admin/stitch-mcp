"""python -m stitch_mcp  → stdio MCP;  --http → Streamable HTTP."""
from __future__ import annotations

import argparse
import os
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m stitch_mcp",
        description="StitchMyLogo MCP server (stdio or Streamable HTTP) over the public API.",
    )
    parser.add_argument("--http", action="store_true", help="Serve Streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8787, help="HTTP port (default 8787)")
    parser.add_argument("--path", default="/mcp", help="Streamable HTTP path (default /mcp)")
    parser.add_argument("--api-key", default=None, help="API key (else STITCH_API_KEY)")
    parser.add_argument("--site-url", default=None, help="API base URL (else STITCH_SITE_URL)")
    args = parser.parse_args(argv)

    try:
        from stitch_mcp.server import build_server
    except ImportError as exc:
        print(
            "The MCP SDK is required: pip install 'mcp>=1.30,<2'  (or install from requirements.txt).\n"
            f"Import error: {exc}",
            file=sys.stderr,
        )
        return 1

    if args.api_key:
        os.environ["STITCH_API_KEY"] = args.api_key
    if args.site_url:
        os.environ["STITCH_SITE_URL"] = args.site_url.rstrip("/")

    mcp = build_server(api_key=args.api_key, site_url=args.site_url)
    if args.http:
        # FastMCP.settings for path/host/port before run().
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.settings.streamable_http_path = args.path
        print(f"StitchMyLogo MCP (Streamable HTTP) on http://{args.host}:{args.port}{args.path}", file=sys.stderr)
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
