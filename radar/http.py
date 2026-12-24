import random
import time
from typing import Any

import httpx

ATTEMPTS = 4
MAX_WAIT = 60


class FetchError(Exception):
    pass


class Http:
    """Fetches from one source, one request at a time, with spacing and retries."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._client = httpx.Client(
            timeout=httpx.Timeout(30, connect=10),
            follow_redirects=True,
            headers={"User-Agent": "job-radar/0.1"},
        )
        self._next_at = 0.0

    def get_json(self, url: str, **params: str | int) -> Any:
        return self._request("GET", url, params=params or None).json()

    def get_text(self, url: str) -> str:
        return self._request("GET", url).text

    def post_json(self, url: str, body: dict[str, Any]) -> Any:
        return self._request("POST", url, json=body).json()

    def _request(self, method: str, url: str, **options: Any) -> httpx.Response:
        for attempt in range(ATTEMPTS):
            time.sleep(max(0, self._next_at - time.monotonic()))
            wait = 2**attempt + random.random()
            try:
                response = self._client.request(method, url, **options)
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                if response.status_code == 200:
                    self._next_at = time.monotonic() + self._min_interval
                    return response
                problem = f"HTTP {response.status_code}"
                if response.status_code != 429 and response.status_code < 500:
                    raise FetchError(f"{problem} from {url}")
                if response.status_code == 429:
                    wait = min(15 * 2**attempt, MAX_WAIT)
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), MAX_WAIT)
            self._next_at = time.monotonic() + wait
        raise FetchError(f"{problem} from {url} after {ATTEMPTS} attempts")
