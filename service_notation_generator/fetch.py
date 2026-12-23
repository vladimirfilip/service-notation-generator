import logging
import time

import requests

from .errors import FetchError

log = logging.getLogger("sng.fetch")

SITE_ROOT = "https://dcs.goarch.org"
DCS_BASE = SITE_ROOT + "/goa/dcs/"
CSS_URL = DCS_BASE + "css/alwb.css"


class Fetcher:
    """All network access goes through here so every failure becomes a FetchError."""

    def __init__(self, timeout: float = 30, retries: int = 2):
        self.timeout, self.retries = timeout, retries
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "service-notation-generator/0.1"

    def get(self, url: str) -> requests.Response:
        last = None
        for attempt in range(self.retries + 1):
            t = time.monotonic()
            try:
                r = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as e:
                last = FetchError(url, "network_error", repr(e))
            else:
                log.debug("GET %s -> %s %s (%d ms)", url, r.status_code,
                          r.headers.get("content-type"), (time.monotonic() - t) * 1000)
                if r.status_code == 200:
                    return r
                last = FetchError(url, f"http_{r.status_code}")
                if r.status_code < 500:
                    break  # 4xx won't change on retry
            if attempt < self.retries:
                log.warning("retrying after %s", last)
                time.sleep(1 + attempt)
        raise last

    def get_text(self, url: str) -> str:
        r = self.get(url)
        r.encoding = r.encoding if "charset" in r.headers.get("content-type", "") else "utf-8"
        return r.text

    def get_bytes(self, url: str) -> tuple[bytes, str]:
        r = self.get(url)
        return r.content, r.headers.get("content-type", "")
