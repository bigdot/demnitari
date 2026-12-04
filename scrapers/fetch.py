"""Polite HTTP fetcher: honest UA, fixed delay between requests, retries.

The daily build makes ~1000 requests against cdep.ro/senat.ro; the 0.3s
delay (~3 req/sec, ~5 min total) keeps us a considerate guest on
government infrastructure while not dragging the build out.
"""

from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger("demnitari.fetch")

UA = "demnitari-bot/1.0 (+https://github.com/bigdot/demnitari; date publice)"


class Fetcher:
    def __init__(self, delay: float = 0.3, retries: int = 3, timeout: int = 30):
        self.delay = delay
        self.retries = retries
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers["User-Agent"] = UA
        self._last = 0.0
        self.stats = {"requests": 0, "retries": 0}

    # separate seam so tests can stub the transport
    def _session_get(self, url: str, **kw):
        return self._session.get(url, timeout=self.timeout, **kw)

    def _session_post(self, url: str, data: dict, **kw):
        return self._session.post(url, data=data, timeout=self.timeout, **kw)

    def _throttle(self):
        wait = self._last + self.delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _with_retry(self, do_request, url: str, method: str = "GET"):
        last_error: Exception | None = None
        for attempt in range(self.retries):
            self._throttle()
            try:
                self.stats["requests"] += 1
                resp = do_request()
                resp.raise_for_status()
                # every request (DEBUG level -> in the logfile; on the console only with --stdout)
                log.debug("%s %s -> %d (%d bytes)", method, url, resp.status_code, len(resp.content))
                return resp
            except Exception as e:  # retry on anything: HTTP >= 400, timeout, DNS
                last_error = e
                if attempt < self.retries - 1:
                    self.stats["retries"] += 1
                    log.warning("retry %d/%d %s (%s)", attempt + 2, self.retries, url, e)
                time.sleep(2**attempt)  # backoff: 1s, 2s, 4s
        log.error("gave up after %d attempts: %s (%s)", self.retries, url, last_error)
        raise last_error

    def get(self, url: str, **kw):
        return self._with_retry(lambda: self._session_get(url, **kw), url, "GET")

    def post(self, url: str, data: dict, **kw):
        return self._with_retry(lambda: self._session_post(url, data, **kw), url, "POST")
