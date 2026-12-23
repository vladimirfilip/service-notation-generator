import base64
from pathlib import Path

import pymupdf
import pytest

from service_notation_generator.errors import FetchError
from service_notation_generator.group import build_segments
from service_notation_generator.parse import parse_service
from service_notation_generator.pipeline import ROOT
from service_notation_generator.preferences import load

FIXTURES = Path(__file__).parent / "fixtures"
GR_EN_URL = "https://dcs.goarch.org/goa/dcs/h/s/2026/10/24/ma/gr-en/index.html"
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def make_pdf(pages=1, ink=True) -> bytes:
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=612, height=792)
        if ink:
            page.insert_text((72, 100), f"score page {n + 1}", fontsize=24)
            page.insert_text((72, 700), "footer", fontsize=8)  # large blank band in between
    return doc.tobytes()


class FakeFetcher:
    """Serves the fixture page; scores per `scores` (url -> bytes or Exception); no network."""

    def __init__(self, scores=None, default_score=None, page=FIXTURES / "2026-10-24_ma_gr-en.html"):
        self.page = page.read_text(encoding="utf-8")
        self.scores = scores or {}
        self.default_score = default_score
        self.requested = []

    def get_text(self, url):
        self.requested.append(url)
        if url.endswith("index.html"):
            return self.page
        if url.endswith(".css"):
            return "p.actor { color: red; }"
        raise FetchError(url, "http_404")

    def get_bytes(self, url):
        self.requested.append(url)
        if url.endswith(".png"):
            return PNG_1PX, "image/png"
        v = self.scores.get(url, self.default_score)
        if v is None:
            raise FetchError(url, "http_404")
        if isinstance(v, Exception):
            raise v
        return v, "application/pdf"


def project_parse(html, service="ma"):
    """parse_service with the project's preferences.txt, as a run would call it."""
    p = load(ROOT / "preferences.txt").for_service(service)
    return parse_service(html, p.leave_out_keys, p.leave_out_after, p.hymn_classes)


def project_segments(elements, service="ma"):
    """build_segments with the project's preferences.txt, as a run would call it."""
    p = load(ROOT / "preferences.txt").for_service(service)
    return build_segments(elements, p.includes_rows, p.includes_next, p.group_repeats, p.between_classes)


@pytest.fixture
def fixture_html():
    return (FIXTURES / "2026-10-24_ma_gr-en.html").read_text(encoding="utf-8")
