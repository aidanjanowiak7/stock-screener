"""Small HTTP helpers built on the standard library, with retries and polite pacing.

The build talks to two services:
  * the SEC (www.sec.gov), which asks every caller to send a User-Agent with a contact
    address and to stay under 10 requests a second;
  * Massive (formerly Polygon.io), whose free plan allows 5 calls a minute.
"""

import gzip
import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request

from config import MASSIVE_BASES


class NetError(Exception):
    def __init__(self, message, status=None, body=""):
        super().__init__(message)
        self.status = status
        self.body = body


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


class Net:
    """Real network access."""

    def __init__(self, sec_user_agent=None, massive_key=None, calls_per_minute=5):
        self.sec_user_agent = sec_user_agent
        self.massive_key = massive_key
        self.gap = 60.0 / max(1, calls_per_minute)
        self._last_massive = 0.0
        self.massive_calls = 0

    # -- generic ---------------------------------------------------------------
    def _open(self, url, headers, timeout):
        req = urllib.request.Request(url, headers=headers)
        return urllib.request.urlopen(req, timeout=timeout)

    def get_bytes(self, url, headers=None, timeout=60, tries=4):
        headers = dict(headers or {})
        headers.setdefault("Accept-Encoding", "gzip")
        delay = 5
        for attempt in range(1, tries + 1):
            try:
                with self._open(url, headers, timeout) as resp:
                    data = resp.read()
                    if resp.headers.get("Content-Encoding", "") == "gzip":
                        data = gzip.decompress(data)
                    return data
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", "replace")[:500]
                except Exception:
                    pass
                # 4xx other than 429 won't get better by retrying.
                if e.code != 429 and 400 <= e.code < 500:
                    raise NetError(f"HTTP {e.code} for {redact(url)}", e.code, body)
                wait = 61 if e.code == 429 else delay
                if attempt == tries:
                    raise NetError(f"HTTP {e.code} for {redact(url)} after {tries} tries", e.code, body)
                log(f"  HTTP {e.code}, retrying in {wait}s")
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                if attempt == tries:
                    raise NetError(f"{type(e).__name__} for {redact(url)}: {e}")
                log(f"  {type(e).__name__}, retrying in {delay}s")
                time.sleep(delay)
            delay *= 2
        raise NetError(f"gave up on {redact(url)}")

    def download(self, url, path, headers=None, timeout=120, tries=3):
        """Streams a large file to disk. Returns the server's Last-Modified header, if any."""
        headers = dict(headers or {})
        delay = 10
        for attempt in range(1, tries + 1):
            try:
                with self._open(url, headers, timeout) as resp, open(path + ".part", "wb") as out:
                    shutil.copyfileobj(resp, out, length=1 << 20)
                    modified = resp.headers.get("Last-Modified", "")
                os.replace(path + ".part", path)
                return modified
            except urllib.error.HTTPError as e:
                if e.code != 429 and 400 <= e.code < 500:
                    raise NetError(f"HTTP {e.code} for {url}", e.code)
                if attempt == tries:
                    raise NetError(f"HTTP {e.code} for {url} after {tries} tries", e.code)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                if attempt == tries:
                    raise NetError(f"{type(e).__name__} downloading {url}: {e}")
            log(f"  download failed, retrying in {delay}s")
            time.sleep(delay)
            delay *= 3
        raise NetError(f"gave up on {url}")

    # -- SEC ---------------------------------------------------------------------
    def sec_headers(self):
        if not self.sec_user_agent:
            raise NetError("SEC_USER_AGENT is not set. Add it as a repository secret (see README).")
        return {"User-Agent": self.sec_user_agent}

    def sec_json(self, url):
        return json.loads(self.get_bytes(url, self.sec_headers()))

    def sec_download(self, url, path):
        return self.download(url, path, self.sec_headers(), timeout=300)

    # -- Massive -----------------------------------------------------------------
    def massive_json(self, url):
        """One paced call to Massive. url may be a full next_url or a path like /v2/aggs/..."""
        if not self.massive_key:
            raise NetError("MASSIVE_API_KEY is not set. Add it as a repository secret (see README).")
        wait = self._last_massive + self.gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_massive = time.monotonic()
        self.massive_calls += 1
        headers = {"Authorization": f"Bearer {self.massive_key}", "Accept": "application/json"}
        urls = [url] if url.startswith("http") else [base + url for base in MASSIVE_BASES]
        last = None
        for u in urls:
            try:
                return json.loads(self.get_bytes(u, headers, timeout=90))
            except NetError as e:
                last = e
                # Try the other hostname only when this one couldn't be reached at all.
                if e.status is not None:
                    raise
        raise last


def redact(url):
    """Hides any API key that slipped into a URL before it reaches the logs."""
    parts = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    q = [(k, "***" if k.lower() in ("apikey", "api_key") else v) for k, v in q]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))


class OfflineNet(Net):
    """Serves fixture files instead of the network, for tests and local previews.

    routes maps a URL substring to a file path or a callable(url) returning a Python object.
    """

    def __init__(self, routes):
        super().__init__(sec_user_agent="Test test@example.com", massive_key="test", calls_per_minute=10_000)
        self.routes = routes

    def _route(self, url):
        for key, target in self.routes.items():
            if key in url:
                return target
        raise NetError(f"HTTP 404 for {url}", 404)

    def get_bytes(self, url, headers=None, timeout=60, tries=4):
        target = self._route(url)
        if callable(target):
            value = target(url)
            if isinstance(value, NetError):
                raise value
            return json.dumps(value).encode()
        with open(target, "rb") as f:
            return f.read()

    def download(self, url, path, headers=None, timeout=120, tries=3):
        target = self._route(url)
        shutil.copyfile(target, path)
        return "Tue, 09 Dec 2026 08:00:00 GMT"

    def massive_json(self, url):
        self.massive_calls += 1
        return json.loads(self.get_bytes(url))
