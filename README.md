# StitchMyLogo MCP server

<!-- mcp-name: io.github.temsor-admin/stitch -->

[![PyPI](https://img.shields.io/pypi/v/temsor-stitch-mcp)](https://pypi.org/project/temsor-stitch-mcp/)
[![ci](https://github.com/temsor-admin/stitch-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/temsor-admin/stitch-mcp/actions/workflows/ci.yml)
[![MCP Registry](https://img.shields.io/badge/MCP%20Registry-io.github.temsor--admin%2Fstitch-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.temsor-admin/stitch)
[![Glama score](https://glama.ai/mcp/servers/temsor-admin/stitch-mcp/badges/score.svg)](https://glama.ai/mcp/servers/temsor-admin/stitch-mcp)

Let your AI agent turn a logo into a ready-to-stitch machine embroidery file. This server wraps the
[Temsor Stitch](https://stitchmylogo.com) API: upload a PNG/JPG/SVG/PDF, get DST, PES, JEF, EXP and VP3 files
plus a stitch preview, each checked against our quality gate before it is returned.

## Install

```bash
pip install temsor-stitch-mcp      # or: uvx temsor-stitch-mcp
```

## Use

Create an API key at <https://stitchmylogo.com/account>, then add the server to your MCP client.

Claude Desktop / Cursor (`mcpServers`):

```json
{
  "mcpServers": {
    "temsor-stitch": {
      "command": "uvx",
      "args": ["temsor-stitch-mcp"],
      "env": { "STITCH_API_KEY": "tsk_..." }
    }
  }
}
```

Streamable HTTP instead of stdio: `temsor-stitch-mcp --http --port 8787` (serves `http://127.0.0.1:8787/mcp`).

## Tools

| Tool | What it does |
|---|---|
| `list_presets` | Fabrics, formats and size presets |
| `digitize_logo` | Digitize an image file or base64 image; big logos are queued on the server and polled (up to ~400 s), so they don't hit an HTTP timeout |
| `job_status` | A design job's live download links, or an async job's (`j_…`) queue position / state |
| `download_design` | Save the embroidery file (any of the five formats) |
| `get_usage` / `get_pricing` | Your key's quota and the plans |
| `health_check` | API status |

API reference: <https://stitchmylogo.com/api>. MIT licensed (this client only; the digitizing engine runs as a hosted service).

## Changes

- **0.2.0** — big logos no longer time out: `digitize()` / `digitize_logo` ask the server to queue the job
  (`Prefer: respond-async`) and poll it (honouring `poll_after_s` / Retry-After, resubmitting once after a server restart,
  cancelling the job if the ~400 s budget runs out). New `job_status()` / `cancel_job()`; the `job_status` tool understands
  async `j_…` ids. Servers without async jobs answer as before.
- **0.1.0** — first release.

## Example

> Digitize `logo.png` for a 9 cm left-chest on a polo and save it as PES.

The agent calls `digitize_logo`, checks the result, and saves the file with `download_design`.

## About this repository

This is the open-source (MIT) client. Digitizing runs on the hosted StitchMyLogo engine at
<https://stitchmylogo.com>; the client only talks to its [HTTP API](https://stitchmylogo.com/api).
Releases are published to PyPI and the official MCP Registry from our main repository, and this
repository is updated with each release. Issues and suggestions are welcome here.

## License

MIT
