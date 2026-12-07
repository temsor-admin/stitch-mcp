"""MCP tools wrapping StitchClient. Uses FastMCP (mcp 1.x)."""
from __future__ import annotations

import asyncio
import base64
import functools
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from stitch_mcp import __version__

try:  # module level so FastMCP can resolve the `ctx: Context` annotation (it injects the request context)
    from mcp.server.fastmcp import Context
except ImportError:  # pragma: no cover - mcp is a hard dependency of the package
    Context = Any  # type: ignore[assignment,misc]
from stitch_mcp.catalog import catalogue
from stitch_mcp.client import (
    DEFAULT_SITE,
    ENV_KEY,
    ENV_SITE,
    CallAbandoned,
    StitchAPIError,
    StitchClient,
    load_image_input,
)


def _client(api_key: str | None = None) -> StitchClient:
    return StitchClient(api_key=api_key or None)


def _err(exc: Exception) -> str:
    if isinstance(exc, StitchAPIError):
        return json.dumps({"error": exc.code, "message": exc.message, "status": exc.status}, ensure_ascii=False)
    return json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False)


def _ok(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def build_server(api_key: str | None = None, site_url: str | None = None):
    """Build a FastMCP server. api_key/site_url override env when given."""
    from mcp.server.fastmcp import FastMCP

    if site_url:
        os.environ[ENV_SITE] = site_url.rstrip("/")
    if api_key:
        os.environ[ENV_KEY] = api_key

    site = os.environ.get(ENV_SITE, DEFAULT_SITE).rstrip("/")
    mcp = FastMCP(
        "StitchMyLogo",
        instructions=(
            "StitchMyLogo turns a logo image into a machine embroidery file "
            "(DST, PES, JEF, EXP, VP3, plus PEC, XXX, U01, TBF, and TAP, DSB, DSZ in beta). Digitize is synchronous: digitize_logo "
            "returns the full job (metrics, quality, download paths). Use an API "
            f"key via the {ENV_KEY} environment variable. Site: {site}. "
            f"Docs: {site}/api and {site}/agents.md."
        ),
    )

    @mcp.tool()
    def list_presets() -> str:
        """List fabrics, garments, size presets, machine formats and mockup sizes.

        Use before digitize_logo to pick fabric / width_mm. Garment ids are for
        the Studio mockup UI and approval links; digitize itself takes fabric + width_mm.
        """
        data = catalogue()
        data["site_url"] = os.environ.get(ENV_SITE, DEFAULT_SITE).rstrip("/")
        data["api_key_configured"] = bool(os.environ.get(ENV_KEY) or api_key)
        return _ok(data)

    @mcp.tool()
    async def digitize_logo(
        image_path: str = "",
        image_base64: str = "",
        width_mm: float = 90,
        fabric: str = "woven",
        text: str = "auto",
        max_colors: int = 0,
        garment_hex: str = "",
        thicken: bool = False,
        drop_strays: bool = False,
        keep_signature: bool = False,
        ctx: Context | None = None,
    ) -> str:
        """Digitize a logo into an embroidery job (waits for the result).

        Provide either image_path (local file the MCP host can read) or image_base64
        (raw or data-URL). fabric: woven|denim|knit|pique|performance|fleece|towel|cap|nylon|silk|leather. text: auto|off.
        max_colors 0 means automatic (API default). garment_hex is an optional
        #rrggbb garment colour for underbase / skip logic. keep_signature sews an
        artist's signature in a corner too (left out by default). Returns job_id, metrics,
        quality, threads and relative download paths (use download_design next).
        On a server with async jobs the design is queued and polled (up to ~400 s
        in total), so big logos don't hit an HTTP timeout; progress is reported while it waits.
        """
        # Review 1025v LOW-22 / 1025x LOW-28: the blocking HTTP client runs in a thread (the MCP event loop
        # stays free), each queued/running poll becomes an MCP progress notification, and a host that cancels
        # the call stops the wait at once (LOW-37: the poll back-off sleeps on `abandoned`), which cancels the server job.
        loop = asyncio.get_running_loop()
        abandoned = threading.Event()
        started = time.monotonic()

        def progress(status: dict) -> None:
            if abandoned.is_set():
                raise CallAbandoned("The MCP tool call was cancelled.")
            if ctx is None:
                return
            st = status.get("status", "running")
            msg = f"queued, position {status['position']}" if st == "queued" and status.get("position") else st
            try:
                asyncio.run_coroutine_threadsafe(
                    ctx.report_progress(round(time.monotonic() - started, 1), None, f"Digitizing: {msg}"), loop)
            except Exception:
                pass  # progress is best effort

        try:
            raw, name = load_image_input(
                image_path=image_path or None,
                image_base64=image_base64 or None,
            )
            client = _client(api_key)
            call = functools.partial(
                client.digitize,
                raw,
                name,
                width_mm=width_mm,
                fabric=fabric,
                text=text,
                max_colors=None if not max_colors else max_colors,
                thicken=thicken,
                drop_strays=drop_strays,
                keep_signature=keep_signature,
                garment=garment_hex.lower() or None,
                on_progress=progress,
                stop=abandoned,
            )
            try:
                result = await asyncio.to_thread(call)
            except asyncio.CancelledError:
                abandoned.set()
                raise
            # Absolute download URLs help agents that cannot join paths.
            job_id = result.get("job_id")
            if job_id:
                result = dict(result)
                result["download_urls"] = client.job_downloads(job_id)
            return _ok(result)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def job_status(job_id: str) -> str:
        """Check a job.

        A design job_id (what digitize_logo returns): probes the preview download;
        "ready" means its files are still live (~30 min TTL), "expired_or_unknown"
        means they are gone. Returns download URLs when live.
        An async job id ("j_...", from POST /v1/jobs or /v1/digitize?async=1):
        returns queued (+ position) | running | done | failed (+ error) | expired_or_unknown;
        done carries the design job_id and its download URLs.
        """
        try:
            client = _client(api_key)
            if job_id.startswith("j_"):
                try:
                    s = client.job_status(job_id)
                except StitchAPIError as exc:
                    if exc.status in (404, 410):
                        return _ok({"job_id": job_id, "status": "expired_or_unknown", "message": exc.message})
                    raise
                out = {k: v for k, v in s.items() if k != "result"}
                design = (s.get("result") or {}).get("job_id") if s.get("status") == "done" else None
                if design:
                    out["design_job_id"] = design
                    out["download_urls"] = client.job_downloads(design)
                return _ok(out)
            urls = client.job_downloads(job_id)
            try:
                data, ctype = client.download(job_id, "preview")
                return _ok({
                    "job_id": job_id,
                    "status": "ready",
                    "preview_bytes": len(data),
                    "preview_content_type": ctype,
                    "download_urls": urls,
                })
            except StitchAPIError as exc:
                if exc.status == 404:
                    return _ok({"job_id": job_id, "status": "expired_or_unknown", "message": exc.message})
                raise
        except Exception as excel:
            return _err(excel)

    @mcp.tool()
    def download_design(
        job_id: str,
        kind: str = "pes",
        save_path: str = "",
        as_base64: bool = False,
    ) -> str:
        """Download a machine file or stitch preview for a job.

        kind: dst|pes|jef|exp|vp3|pec|xxx|u01|tbf|tap|dsb|dsz|preview. If save_path is set, write the file
        there and return its path and size. If as_base64 is true, return base64
        of the bytes (useful when the host cannot share a filesystem). Billing
        may require a signed-in key for machine formats (402 otherwise).
        """
        try:
            client = _client(api_key)
            data, ctype = client.download(job_id, kind)
            out: dict[str, Any] = {
                "job_id": job_id,
                "kind": kind.lower(),
                "bytes": len(data),
                "content_type": ctype,
            }
            if save_path:
                path = Path(save_path).expanduser()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                out["saved_to"] = str(path.resolve())
            if as_base64 or not save_path:
                out["base64"] = base64.b64encode(data).decode("ascii")
            return _ok(out)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def get_usage() -> str:
        """Return this API key's monthly usage and remaining quota (needs STITCH_API_KEY)."""
        try:
            return _ok(_client(api_key).usage())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def get_pricing() -> str:
        """Return public pricing / billing flags from GET /v1/pricing."""
        try:
            return _ok(_client(api_key).pricing())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def health_check() -> str:
        """Ping GET /health on the configured StitchMyLogo site."""
        try:
            return _ok(_client(api_key).health())
        except Exception as exc:
            return _err(exc)

    # Expose version for hosts that inspect the module.
    mcp._temsor_stitch_version = __version__  # type: ignore[attr-defined]
    return mcp


def tool_names() -> list[str]:
    """Names of tools this server registers (for tests without starting transport)."""
    return [
        "list_presets",
        "digitize_logo",
        "job_status",
        "download_design",
        "get_usage",
        "get_pricing",
        "health_check",
    ]
