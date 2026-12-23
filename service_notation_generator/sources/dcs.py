import logging
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..errors import NotationError
from ..fetch import Fetcher
from ..models import MediaLink

log = logging.getLogger("sng.dcs")

# Section labels on DCS mode index pages (e.g. /media/m/mi/en/w/ho.ho03_ma_doxologygreat.html)
# matched without dots: the Byzantine index writes "Mode pl 4", the Western one "Mode pl. 4"
INDEX_MODES = {"mode 1": 1, "mode 2": 2, "mode 3": 3, "mode 4": 4, "mode pl 1": 5,
               "mode pl 2": 6, "grave mode": 7, "mode pl 4": 8}


def fetch_score(fetcher: Fetcher, link: MediaLink, mode: int | None,
                prefer: str | None = None) -> tuple[bytes, str]:
    """Download a linked score. Raises FetchError. Validation happens in score.prepare.

    Some links (Great Doxology) go to an HTML page listing one score per mode;
    those resolve through the hymn's mode."""
    url, via = link.url, ""
    if url.endswith(".html"):
        url = pick_from_index(fetcher.get_text(link.url), link.url, mode, prefer)
        via = f" via mode index {link.url}"
    data, ctype = fetcher.get_bytes(url)
    return data, f"{url}{via} (content-type {ctype!r})"


def pick_from_index(html: str, index_url: str, mode: int | None, prefer: str | None = None) -> str:
    """First PDF listed under the hymn's mode whose URL contains prefer, else the first;
    raises NotationError if none."""
    if mode is None:
        raise NotationError("index_needs_mode", f"{index_url}: hymn has no mode on the page")
    soup = BeautifulSoup(html, "lxml")
    base = soup.find("base", href=True)
    root = urljoin(index_url, base["href"]) if base else index_url
    sections: dict[int, list[str]] = {}
    current = None
    for p in soup.find_all("p", class_=["mode", "mode_composition"]):
        if "mode" in p["class"]:
            label = p.get_text(" ", strip=True)
            current = INDEX_MODES.get(label.replace(".", "").lower())
            if current is None:
                log.warning("index_unknown_mode_label: %r in %s", label, index_url)
            continue
        a = p.find("a", href=lambda h: h and h.endswith(".pdf"))
        if current is not None and a:
            sections.setdefault(current, []).append(urljoin(root, a["href"]))
    if not sections:
        raise NotationError("index_unparsed", f"{index_url}: no mode sections with PDFs")
    found = sections.get(mode)
    if not found:
        raise NotationError("index_mode_missing", f"{index_url}: mode {mode} not in {sorted(sections)}")
    pick = next((u for u in found if prefer and prefer in u), found[0])
    if prefer and prefer not in pick:
        log.warning("prefer_unmatched: no mode %d score in %s contains %r", mode, index_url, prefer)
    log.info("mode_index: %s mode %d -> %s; alternatives: %s", index_url, mode, pick,
             [u for u in found if u != pick])
    return pick
