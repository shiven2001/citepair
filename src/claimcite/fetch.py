"""HTTP GET with a disk cache, per-host pacing, and polite identification.

Set CLAIMCITE_MAILTO to an address you read, so Crossref and OpenAlex put
the requests in their faster "polite" pool. Set SEMANTIC_SCHOLAR_API_KEY to
avoid Semantic Scholar's shared rate limit. Responses are cached under
CLAIMCITE_CACHE (default ~/.cache/claimcite) for 30 days.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from claimcite import __version__

# Seconds between requests to the same host. arXiv asks for three.
PACE = {
    "export.arxiv.org": 3.0,
    "api.semanticscholar.org": 1.1,
    "api.crossref.org": 0.15,
    "api.openalex.org": 0.15,
}
MAILTO_HOSTS = {"api.crossref.org", "api.openalex.org"}
RETRY_STATUS = {429, 500, 502, 503, 504}


def default_cache_dir() -> Path:
    if os.environ.get("CLAIMCITE_CACHE"):
        return Path(os.environ["CLAIMCITE_CACHE"]).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base).expanduser() / "claimcite"


class Fetcher:
    def __init__(
        self,
        mailto: str | None = None,
        cache_dir: Path | None = None,
        use_cache: bool = True,
        refresh: bool = False,
        ttl_days: float = 30,
        timeout: int = 20,
        s2_key: str | None = None,
        opener=urllib.request.urlopen,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        self.mailto = mailto if mailto is not None else os.environ.get("CLAIMCITE_MAILTO", "")
        self.s2_key = s2_key if s2_key is not None else (
            os.environ.get("SEMANTIC_SCHOLAR_API_KEY") or os.environ.get("S2_API_KEY") or ""
        )
        self.cache_dir = cache_dir if cache_dir is not None else default_cache_dir()
        self.use_cache = use_cache
        self.refresh = refresh
        self.ttl = ttl_days * 86400
        self.timeout = timeout
        self.opener = opener
        self.sleep = sleep
        self.clock = clock
        self._last: dict[str, float] = {}
        self._blocked: dict[str, int] = {}  # host -> status that exhausted retries
        self.network_calls = 0
        self.cache_hits = 0

    @property
    def user_agent(self) -> str:
        agent = f"ClaimCite/{__version__} (citation checker)"
        if self.mailto:
            agent = f"ClaimCite/{__version__} (citation checker; mailto:{self.mailto})"
        return agent

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / digest[:2] / f"{digest}.json"

    def _read_cache(self, url: str):
        if not self.use_cache or self.refresh:
            return None
        path = self._cache_path(url)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - data.get("fetched", 0) > self.ttl:
            return None
        return data.get("status", 0), data.get("body", "")

    def _write_cache(self, url: str, status: int, body: str) -> None:
        if not self.use_cache:
            return
        path = self._cache_path(url)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"url": url, "status": status, "body": body, "fetched": time.time()}
            path.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    def _pace(self, host: str) -> None:
        wait = PACE.get(host, 0.2)
        last = self._last.get(host)
        if last is not None:
            remaining = wait - (self.clock() - last)
            if remaining > 0:
                self.sleep(remaining)
        self._last[host] = self.clock()

    def get(self, url: str, accept: str = "application/json") -> tuple[int, str]:
        """Return (status, body). Status 0 means the request failed."""
        cached = self._read_cache(url)
        if cached is not None:
            self.cache_hits += 1
            return cached
        host = urllib.parse.urlsplit(url).netloc
        if host in self._blocked:
            # The host kept refusing earlier in this run; do not wait on it again.
            return self._blocked[host], ""
        send = url
        if self.mailto and host in MAILTO_HOSTS:
            send += ("&" if "?" in url else "?") + "mailto=" + urllib.parse.quote(self.mailto)
        headers = {"User-Agent": self.user_agent, "Accept": accept}
        if host == "api.semanticscholar.org" and self.s2_key:
            headers["x-api-key"] = self.s2_key
        status, body, error = 0, "", ""
        for attempt in range(3):
            self._pace(host)
            self.network_calls += 1
            try:
                request = urllib.request.Request(send, headers=headers)
                with self.opener(request, timeout=self.timeout) as response:
                    status = getattr(response, "status", 200) or 200
                    body = response.read().decode("utf-8", errors="replace")
                break
            except urllib.error.HTTPError as exc:
                status, body, error = exc.code, "", f"HTTP {exc.code}"
                if exc.code not in RETRY_STATUS:
                    break
            except Exception as exc:
                status, body, error = 0, "", str(exc) or exc.__class__.__name__
            if attempt < 2:
                self.sleep((2, 6)[attempt])
        if status in (200, 404):
            self._write_cache(url, status, body)
        elif status == 429:
            self._blocked[host] = status
        if status == 0 and error:
            body = error
        return status, body

    def json(self, url: str) -> tuple[int, dict | None, str]:
        """Return (status, parsed body or None, error text)."""
        status, body = self.get(url)
        if status != 200:
            return status, None, body if status == 0 else f"HTTP {status}"
        try:
            return status, json.loads(body), ""
        except ValueError:
            return 0, None, "response was not JSON"
