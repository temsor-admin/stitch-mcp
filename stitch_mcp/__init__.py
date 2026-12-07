"""Temsor Stitch MCP server: agents call our public HTTP API with an API key.

Install the optional MCP deps (`mcp` is in requirements.txt) and run:

    export STITCH_API_KEY=tsk_...
    python -m stitch_mcp                 # stdio (Cursor / Claude Desktop)
    python -m stitch_mcp --http --port 8787   # Streamable HTTP at /mcp

See https://stitchmylogo.com/api and /agents.md.
"""
from __future__ import annotations

__all__ = ["__version__"]
__version__ = "0.2.0"
