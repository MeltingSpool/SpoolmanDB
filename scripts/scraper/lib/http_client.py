"""HTTP client utilities for scraping with caching and rate limiting.

Uses requests_cache for persistent caching.
"""

import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
import requests_cache
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from scripts.scraper.lib.path import CACHE_DIR

# Use os.makedirs with exist_ok for thread-safe directory creation
# Wrap in try/except to handle invalid paths gracefully
try:
    os.makedirs(CACHE_DIR, exist_ok=True)
except (OSError, TypeError, ValueError) as e:
    raise RuntimeError(f"Failed to create cache directory {CACHE_DIR}: {e}") from e
DEFAULT_CACHE_NAME = CACHE_DIR / "scraping_cache"


class ScrapingError(Exception):
    """Exception raised for scraping errors."""

    pass


class RateLimitedError(ScrapingError):
    """The manufacturer answered a request with a 429.

    Raised rather than retried past: a 429 is the site asking us to slow down,
    and a run that carries on reads the rest of the catalog half-way, which is
    worse than a run that stops.
    """

    pass


class RateLimiter:
    """Simple rate limiter to avoid hitting API limits."""

    def __init__(self, requests_per_second: float = 1.0):
        self.min_interval = 1.0 / requests_per_second
        self._last_request_time = 0.0

    def wait(self) -> None:
        """Wait if necessary to respect the rate limit."""
        elapsed = time.time() - self._last_request_time
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_request_time = time.time()


class HTTPSession:
    """HTTP session with caching support using requests_cache."""

    def __init__(
        self,
        cache_name: Path | None = None,
        rate_limiter: RateLimiter | None = None,
        timeout: int = 30,
        expire_after: int = 3600,
        verbose: bool = False,
    ):
        """Initialize the cached session.

        Args:
            cache_name: Path to the cache file (without extension). Defaults to .scrapers_cache/scraping_cache.
            rate_limiter: Rate limiter instance. Uses default if not provided.
            timeout: Request timeout in seconds.
            expire_after: Cache expiration time in seconds (default: 1 hour).
            verbose: Name every URL the session is asked for. Every request in
                the framework goes through here, so this is the one place that
                sees the whole of what a run checks.
        """
        cache_path = cache_name or DEFAULT_CACHE_NAME
        self.cache_name = str(cache_path)
        self.rate_limiter = rate_limiter or RateLimiter()
        self.timeout = timeout
        self.expire_after = expire_after
        self.verbose = verbose

        # Create session with caching and retry strategy
        self.session = requests_cache.CachedSession(
            cache_name=self.cache_name,
            backend="sqlite",
            expire_after=expire_after,
        )
        # A 429 is not in the list: retrying it three times and then carrying on
        # is what let a run write a catalog read half-way. The server errors are
        # worth another go, a rate limit is not. A 429 that carries a
        # Retry-After header would still be retried three times before the run
        # stopped, because urllib3 honours that header regardless of the
        # status_forcelist, so the header is not honoured either.
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[500, 502, 503, 504],
            respect_retry_after_header=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def get(self, url: str, params: dict | None = None) -> str:
        """Fetch a URL with rate limiting and caching.

        The rate limiter has to wait *before* the request goes out, or it never
        spaces requests out at all. A response that is already cached is free,
        so the cache is consulted first to decide whether to wait.
        """
        cached = self._is_cached(url, params)

        # Reported before the request goes out, so a slow or retrying fetch is
        # still visible as the URL being worked on.
        if self.verbose:
            print(f"  Fetching {url}" + (" (cached)" if cached else ""))

        if not cached:
            self.rate_limiter.wait()

        try:
            response = self.session.get(
                url,
                params=params,
                timeout=self.timeout,
                headers={"User-Agent": "Mozilla/5.0 (SpoolmanDB Scraper; +https://github.com/MeltingSpool/SpoolmanDB)"},
            )
            response.raise_for_status()

            return response.text

        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 429:
                raise RateLimitedError(f"Rate limited by {url}") from e
            raise ScrapingError(f"Failed to fetch {url}: {e}") from e
        except requests.RequestException as e:
            raise ScrapingError(f"Failed to fetch {url}: {e}") from e

    def get_json(self, url: str, params: dict | None = None) -> dict:
        """Fetch a URL and parse JSON response."""
        content = self.get(url, params)
        try:
            return json.loads(content)
        except Exception as e:
            raise ScrapingError(f"Failed to parse JSON from {url}: {e}") from e

    def _is_cached(self, url: str, params: dict | None) -> bool:
        """Whether the session already holds a fresh response for this request.

        The key comes from a prepared request so that it is the same key the
        upcoming ``session.get`` looks up, query string included. A probe we
        cannot make counts as a miss, which only costs a delay.
        """
        try:
            prepared = requests.Request("GET", url, params=params).prepare()
            return bool(self.session.cache.contains(request=prepared))
        except Exception:
            return False


def normalize_url(base_url: str, relative_url: str) -> str:
    """Normalize a relative URL to absolute."""
    return urljoin(base_url, relative_url)
