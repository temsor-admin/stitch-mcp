"""Thin HTTP client for the Temsor Stitch public API (used by the MCP tools)."""
from __future__ import annotations

import base64
import mimetypes
import os
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
import threading
from typing import Any, Callable
from urllib.parse import urljoin

import httpx

from stitch_mcp.catalog import DOWNLOAD_KINDS, FORMATS

DEFAULT_SITE = "https://stitchmylogo.com"
ENV_KEY = "STITCH_API_KEY"
ENV_SITE = "STITCH_SITE_URL"

# Async jobs (docs/plan/async-jobs.md Faz 6.1): digitize asks for a job (`Prefer: respond-async`) and polls
# it, so a long logo never rides on one HTTP request through proxies. A server with async jobs off ignores
# the header and answers 200 as before, so the client works against both.
ASYNC_TOTAL_TIMEOUT_S = 400.0  # whole submit + queue + run + poll budget per digitize()
POLL_MIN_S, POLL_MAX_S, POLL_GROWTH = 0.25, 4.0, 1.5
RETRY_AFTER_MAX_S = 30.0  # a bad Retry-After header can't park the client
MAX_POLL_FAILS = 10  # consecutive transport errors / 5xx answers before giving up on a job
# the HTTP status a sync /v1/digitize would have answered with a failed job's error code (same map as web/studio-async.js)
ERROR_STATUS = {"job_timeout": 503, "server_restarting": 503, "internal_error": 500,
                "design_too_large": 422, "nothing_to_stitch": 422}
# resubmitted once on their own (the server's fault; a fresh run should work). Not job_timeout: the same
# design would very likely time out again.
AUTO_RETRY = frozenset({"server_restarting", "internal_error"})


def _retry_after_s(resp: Any) -> float:
    """Retry-After (delta-seconds or HTTP-date) in seconds, capped; 0 if absent/unreadable."""
    try:
        v = (resp.headers.get("retry-after") or "").strip()
    except Exception:
        return 0.0
    if not v:
        return 0.0
    try:
        return max(0.0, min(float(v), RETRY_AFTER_MAX_S))
    except ValueError:
        pass
    try:
        return max(0.0, min(parsedate_to_datetime(v).timestamp() - time.time(), RETRY_AFTER_MAX_S))
    except Exception:
        return 0.0


class StitchAPIError(RuntimeError):
    """Raised when the API returns a non-2xx JSON error (or a transport failure)."""

    def __init__(self, status: int, code: str, message: str, body: Any = None):
        super().__init__(f"HTTP {status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.body = body


class CallAbandoned(Exception):
    """Raised from an on_progress callback to stop waiting (the caller went away); the job is cancelled."""


class _Resubmit(Exception):
    """Internal: the job was lost to a server restart (or failed retryably): submit the file again once."""


class StitchClient:
    """Talk to SITE_URL with an optional API key. httpx is already a project dependency."""

    def __init__(
        self,
        api_key: str | None = None,
        site_url: str | None = None,
        timeout: float = 120.0,
        http: Any = None,
        *,
        prefer_async: bool = True,
        total_timeout: float = ASYNC_TOTAL_TIMEOUT_S,
        sleep: Any = None,
        clock: Any = None,
    ):
        self.site_url = (site_url or os.environ.get(ENV_SITE) or DEFAULT_SITE).rstrip("/")
        self.api_key = (api_key if api_key is not None else os.environ.get(ENV_KEY) or "").strip() or None
        self.timeout = timeout
        # httpx module by default; tests may pass FastAPI TestClient (same get/post surface).
        self._http = http or httpx
        self.prefer_async = prefer_async
        self.total_timeout = total_timeout
        self._sleep = sleep or time.sleep
        self._clock = clock or time.monotonic

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            return {}
        return {"Authorization": f"Bearer {self.api_key}"}

    def _url(self, path: str) -> str:
        return urljoin(self.site_url + "/", path.lstrip("/"))

    def _raise(self, resp: httpx.Response) -> None:
        try:
            data = resp.json()
        except Exception:
            data = {"error": "http_error", "message": resp.text[:500]}
        if isinstance(data, dict) and "error" in data:
            raise StitchAPIError(resp.status_code, str(data.get("error")), str(data.get("message", "")), data)
        raise StitchAPIError(resp.status_code, "http_error", resp.text[:500], data)

    def health(self) -> dict:
        resp = self._http.get(self._url("/health"), timeout=min(15.0, self.timeout))
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()

    def digitize(
        self,
        image: bytes,
        filename: str = "logo.png",
        *,
        width_mm: float = 90,
        fabric: str = "woven",
        text: str = "auto",
        max_colors: int | None = None,
        thicken: bool = False,
        drop_strays: bool = False,
        sew_knockouts: bool = False,
        garment: str | None = None,
        skip_garment: bool = False,
        keep_signature: bool = False,
        on_progress: Callable[[dict], None] | None = None,
        stop: threading.Event | None = None,
    ) -> dict:
        """POST /v1/digitize; on an async server the 202 job is polled to its result (the sync body).

        `on_progress(status)` (review 1025v LOW-22) is called with each queued/running poll body, so an MCP
        host gets progress during a long wait; an exception it raises abandons the wait (the job is cancelled).
        `stop` (review 1025z LOW-37): set it to abandon the wait at once -- the poll back-off sleeps on it, so the
        job is cancelled the moment it is set, not one poll delay later."""
        params: dict[str, Any] = {
            "width_mm": width_mm,
            "fabric": fabric,
            "text": text,
            "thicken": str(thicken).lower(),
            "drop_strays": str(drop_strays).lower(),
            "sew_knockouts": str(sew_knockouts).lower(),
            "skip_garment": str(skip_garment).lower(),
            "keep_signature": str(keep_signature).lower(),
        }
        if max_colors is not None:
            params["max_colors"] = max_colors
        if garment:
            params["garment"] = garment
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        files = {"file": (filename, image, mime)}
        deadline = self._clock() + self.total_timeout
        resubmitted = False
        while True:
            body = self._submit(params, files)
            if body.get("status_url") is None:
                return body  # 200: a server with async jobs off (or prefer_async=False) answered synchronously
            try:
                return self._wait(body, deadline, on_progress, stop)
            except _Resubmit:
                if resubmitted:
                    raise StitchAPIError(503, "server_restarting",
                                         "The server restarted before this design finished; please submit it again.")
                resubmitted = True

    def _submit(self, params: dict, files: dict) -> dict:
        headers = self._headers()
        if self.prefer_async:
            headers["Prefer"] = "respond-async"
        resp = self._http.post(self._url("/v1/digitize"), params=params, files=files, headers=headers,
                               timeout=self.timeout)
        if resp.status_code >= 400:
            self._raise(resp)
        data = resp.json()
        if resp.status_code == 202 and isinstance(data, dict) and data.get("status_url"):
            return data
        if isinstance(data, dict):
            data.pop("status_url", None)  # never mistake a sync body for a job
        return data

    def _wait(self, job: dict, deadline: float, on_progress: Callable[[dict], None] | None = None,
              stop: threading.Event | None = None) -> dict:
        """Poll a 202 job until done (its result = the sync body) or failed (StitchAPIError, same status
        the sync endpoint would have answered). Honors poll_after_s / Retry-After, backs off while nothing
        changes; a dropped poll doesn't fail the design (it keeps running on the server).

        Review 1025x LOW-28: if the call itself is interrupted while it waits (KeyboardInterrupt, the MCP
        host cancelling the tool call, any unexpected error), the job is cancelled before the exception
        goes on, so an abandoned job doesn't hold the server's single slot until it finishes. The client's
        own outcomes (StitchAPIError, the restart resubmit) already cancel where they should."""
        try:
            return self._poll(job, deadline, on_progress, stop)
        except (StitchAPIError, _Resubmit):
            raise
        except BaseException:
            self.cancel_job_quietly(job)
            raise

    def _poll(self, job: dict, deadline: float, on_progress: Callable[[dict], None] | None,
              stop: threading.Event | None = None) -> dict:
        status_url = self._url(job["status_url"])
        base = max(POLL_MIN_S, float(job.get("poll_after_s") or 1))
        interval, hint, fails, last = base, 0.0, 0, (job.get("status"), job.get("position"))
        while True:
            delay = min(max(interval, hint), RETRY_AFTER_MAX_S)
            # Review 1025x note: with time left but less than one back-off step, sleep only what is left
            # and poll once more (the job may have finished) instead of giving up early.
            remaining = deadline - self._clock()
            if remaining <= 0:
                self.cancel_job_quietly(job)
                raise StitchAPIError(504, "client_timeout",
                                     f"Gave up after {self.total_timeout:.0f} s; the job was cancelled.",
                                     {"job_id": job.get("job_id")})
            if stop is None:
                self._sleep(min(delay, remaining))
            elif stop.wait(min(delay, remaining)):
                raise CallAbandoned("The wait was stopped.")  # LOW-37: _wait cancels the job at once
            try:
                resp = self._http.get(status_url, headers=self._headers(), timeout=min(30.0, self.timeout))
            except Exception as exc:
                fails += 1
                if fails >= MAX_POLL_FAILS:
                    self.cancel_job_quietly(job)
                    raise StitchAPIError(0, "transport_error", str(exc)) from exc
                interval, hint = min(interval * 2, 10.0), 0.0
                continue
            hint = _retry_after_s(resp)
            if resp.status_code == 404:  # memory-only jobs: the server restarted -> send the file again once
                raise _Resubmit()
            if resp.status_code >= 500:
                fails += 1
                if fails >= MAX_POLL_FAILS:
                    self.cancel_job_quietly(job)
                    self._raise(resp)
                interval = min(interval * 2, 10.0)
                continue
            if resp.status_code >= 400:  # 410 job_expired, 403, ...
                self._raise(resp)
            fails = 0
            s = resp.json()
            st = s.get("status")
            if st in ("queued", "running"):
                if not hint and s.get("poll_after_s"):
                    hint = min(float(s["poll_after_s"]), RETRY_AFTER_MAX_S)
                now = (st, s.get("position"))
                interval = base if now != last else min(interval * POLL_GROWTH, POLL_MAX_S)
                last = now
                if on_progress is not None:
                    on_progress(s)
                continue
            if st == "done":
                return s.get("result") or {}
            if st == "cancelled":
                raise StitchAPIError(409, "cancelled", "The job was cancelled.", s)
            err = s.get("error") if isinstance(s.get("error"), dict) else {"error": "internal_error"}
            code = str(err.get("error", "internal_error"))
            if err.get("retryable") and code in AUTO_RETRY:
                raise _Resubmit()
            raise StitchAPIError(ERROR_STATUS.get(code, 500), code, str(err.get("message", "")), err)

    def job_status(self, job_id: str) -> dict:
        """GET /v1/jobs/{job_id} for an async job id ("j_..."): queued (+ position) | running | done (+ result) | failed (+ error)."""
        resp = self._http.get(self._url(f"/v1/jobs/{job_id}"), headers=self._headers(), timeout=min(30.0, self.timeout))
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()

    def cancel_job(self, job_id: str) -> dict:
        """DELETE /v1/jobs/{job_id}: cancel an async job (no quota refund)."""
        resp = self._http.delete(self._url(f"/v1/jobs/{job_id}"), headers=self._headers(), timeout=min(30.0, self.timeout))
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()

    def cancel_job_quietly(self, job: dict) -> None:
        """Best-effort cancel of a job this client gives up on, so it doesn't keep a slot busy."""
        try:
            url = self._url(job.get("cancel_url") or job["status_url"])
            self._http.delete(url, headers=self._headers(), timeout=min(10.0, self.timeout))
        except Exception:
            pass

    def job_downloads(self, job_id: str) -> dict[str, str]:
        """Absolute download URLs for every format + preview of a design job id (the result's job_id)."""
        base = f"{self.site_url}/v1/digitize/{job_id}"
        return {fmt: f"{base}/{fmt}" for fmt in FORMATS} | {"preview": f"{base}/preview"}

    def download(self, job_id: str, kind: str) -> tuple[bytes, str]:
        """Return (bytes, content_type) for a format or preview. kind in DOWNLOAD_KINDS."""
        kind = kind.lower().strip()
        if kind not in DOWNLOAD_KINDS:
            raise ValueError(f"kind must be one of {DOWNLOAD_KINDS}, got {kind!r}")
        resp = self._http.get(
            self._url(f"/v1/digitize/{job_id}/{kind}"),
            headers=self._headers(),
            timeout=self.timeout,
            follow_redirects=True,
        )
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.content, resp.headers.get("content-type", "application/octet-stream")

    def usage(self) -> dict:
        if not self.api_key:
            raise StitchAPIError(401, "api_key_required", f"Set {ENV_KEY} or pass api_key=.")
        resp = self._http.get(self._url("/v1/usage"), headers=self._headers(), timeout=min(30.0, self.timeout))
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()

    def pricing(self) -> dict:
        resp = self._http.get(self._url("/v1/pricing"), timeout=min(30.0, self.timeout))
        if resp.status_code >= 400:
            self._raise(resp)
        return resp.json()


def load_image_input(image_path: str | None = None, image_base64: str | None = None) -> tuple[bytes, str]:
    """Resolve a local path or base64 payload into (bytes, filename)."""
    if image_path:
        path = Path(image_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"image_path not found: {path}")
        return path.read_bytes(), path.name
    if image_base64:
        raw = image_base64.strip()
        if "," in raw and raw.lower().startswith("data:"):
            raw = raw.split(",", 1)[1]
        data = base64.b64decode(raw, validate=False)
        return data, "logo.png"
    raise ValueError("Provide image_path or image_base64")
