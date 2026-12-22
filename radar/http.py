import random
import time
from typing import Any

import httpx

ATTEMPTS = 4
MIN_INTERVAL = 0.2
MAX_WAIT = 60


class FetchError(Exception):
    pass


class Http:
    """Fetches JSON from one source, one request at a time, with spacing and retries."""

    def __init__(self) -> None:
        self._client = httpx.Client(
            timeout=httpx.Timeout(30, connect=10),
            follow_redirects=True,
            headers={"User-Agent": "job-radar/0.1"},
        )
        self._next_at = 0.0

    def get_json(self, url: str, **params: str | int) -> Any:
        for attempt in range(ATTEMPTS):
            time.sleep(max(0, self._next_at - time.monotonic()))
            wait = 2**attempt + random.random()
            try:
                response = self._client.get(url, params=params or None)
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                if response.status_code == 200:
                    self._next_at = time.monotonic() + MIN_INTERVAL
                    return response.json()
                problem = f"HTTP {response.status_code}"
                if response.status_code != 429 and response.status_code < 500:
                    raise FetchError(f"{problem} from {url}")
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), MAX_WAIT)
            self._next_at = time.monotonic() + wait
        raise FetchError(f"{problem} from {url} after {ATTEMPTS} attempts")
