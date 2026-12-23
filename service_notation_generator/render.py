import html
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from weasyprint import CSS, HTML
from weasyprint.urls import URLFetcher, URLFetcherResponse

from .errors import FetchError, RenderError
from .fetch import CSS_URL, DCS_BASE, Fetcher
from .models import Resolution, TextElement
from .score import ScorePage

log = logging.getLogger("sng.render")

PAGE_W, PAGE_H, MARGIN = 612, 792, 36   # pt, US Letter like the DCS scores, 0.5in margins
COL_W, COL_H = PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN
PX = 4 / 3                    # WeasyPrint layout units are CSS px
GAP_LIMIT = 0.25              # a page more than this fraction empty (not the last) is a "large gap"
MAX_PASSES = 8
SCORE_MARGIN = 6              # pt above and below each score box (div.score margin)
HANG_LIMIT = MARGIN - 6       # pt; a score hanging further into the bottom margin nears the page edge

# Rows that introduce what follows. They must never end a page ("Mode 1." <break> hymn).
KEEP_WITH_NEXT = {"actor", "designation", "mode", "melody", "greekmelody", "mixed", "chapverse",
                  "rubric", "source0", "verse", "actorinaudible", "noprintdesig",
                  "smallcenterboldred"}

EXTRA_CSS = f"""
@page {{ size: Letter; margin: {MARGIN}pt; }}
html, body {{ background: white; margin: 0; height: auto !important; }}  /* site CSS pins height to one screen */
div.blk {{ margin: 0; padding: 0; }}
div.keep {{ break-after: avoid; }}
div.score {{ break-inside: avoid; margin: {SCORE_MARGIN}pt auto; }}
[hidden], span.key {{ display: none !important; }}
p {{ orphans: 2; widows: 2; }}
"""

FALLBACK_CSS = """
body { font-family: serif; font-size: 11pt; }
p.actor, .red, .boldred, p.designation, p.mode, p.rubric { color: #b00; }
p.actor, p.designation { font-weight: bold; }
p.rubric { font-style: italic; }
"""


class _Fetcher(URLFetcher):
    """Route WeasyPrint's image/font requests through our Fetcher so failures are logged."""

    def __init__(self, fetcher: Fetcher):
        super().__init__()
        self.fetcher = fetcher
        self.cache: dict[str, tuple[bytes, str] | FetchError] = {}  # layout runs several passes

    def fetch(self, url, headers=None):
        if not url.startswith(("http://", "https://")):
            return super().fetch(url, headers)
        if url not in self.cache:
            try:
                self.cache[url] = self.fetcher.get_bytes(url)
            except FetchError as e:
                log.warning("render_resource_failed: %s", e)
                self.cache[url] = e
        hit = self.cache[url]
        if isinstance(hit, FetchError):
            raise hit
        data, ctype = hit
        return URLFetcherResponse(url, body=data, headers={"Content-Type": ctype})


def load_site_css(fetcher: Fetcher) -> CSS:
    try:
        text = fetcher.get_text(CSS_URL)
    except FetchError as e:
        log.warning("site_css_missing: %s; using fallback stylesheet", e)
        return CSS(string=FALLBACK_CSS)
    # The site CSS has browser-only rules WeasyPrint ignores. Expected and harmless,
    # so keep them at DEBUG instead of turning every run into "completed with warnings".
    ignored: list[str] = []

    def demote(record):
        ignored.append(record.getMessage())
        return False

    wlog = logging.getLogger("weasyprint")
    wlog.addFilter(demote)
    try:
        css = CSS(string=text, base_url=CSS_URL, url_fetcher=_Fetcher(fetcher))
    except Exception as e:  # WeasyPrint parse failure of any kind
        log.warning("site_css_unparseable: %r; using fallback stylesheet", e)
        return CSS(string=FALLBACK_CSS)
    finally:
        wlog.removeFilter(demote)
    log.debug("site CSS: %d unsupported rules ignored:\n  %s", len(ignored), "\n  ".join(ignored))
    return css


def _cls(fragment: str) -> str:
    m = re.match(r"""\s*<p[^>]*class=["']([^"' ]+)""", fragment)
    return m.group(1) if m else ""


@dataclass
class Block:
    """One unit of the page flow: a text paragraph or one page of a score."""
    html: str = ""
    score: ScorePage | None = None
    bookmark: str | None = None


def blocks_for(item: TextElement | Resolution, mark_text: bool = False) -> list[Block]:
    """mark_text: before a hymn printed as text for lack of a score, say which file would fill it."""
    if isinstance(item, TextElement):
        return [Block(item.html)]
    if item.chosen == "OMITTED":
        return []
    if item.score:
        h = item.group.first
        title = f"{item.first_words}... (Mode {h.mode or '?'}) [{item.chosen}]"
        return [Block(score=p, bookmark=title if i == 0 else None) for i, p in enumerate(item.score)]
    mark = []
    if mark_text and item.attempts[-1].reason == "fallback":
        mark = [Block(f"<p class='rubric'>No score found. Expected file: "
                      f"{html.escape(item.expected_local_name)}</p>")]
    return mark + [Block(i.html) for i in item.group.items]


class _Layout:
    """Lays out text and same-size empty boxes for scores; scores are stamped in afterwards."""

    def __init__(self, blocks: list[Block], site_css: CSS, fetcher: Fetcher, min_size: float = 1.0,
                 max_hang: float = 0.0):
        self.blocks, self.fetcher = blocks, fetcher
        self.min_size = min_size  # a score is never printed below this fraction of its original size
        self.max_hang = max_hang  # pt a full-page score may run into the bottom page margin
        self.stylesheets = [site_css, CSS(string=EXTRA_CSS)]
        self.scale = {}  # block index -> extra shrink applied to close a gap
        self.hang = {}   # block index -> pt the score runs into the bottom page margin
        self.url_fetcher = _Fetcher(fetcher)

    def natural(self, sp: ScorePage) -> float:
        return min(1.0, COL_W / sp.width, COL_H / sp.height)

    def min_scale(self, sp: ScorePage) -> float:
        """Smallest extra shrink that keeps the score at min_size of its original size or more."""
        return min(1.0, self.min_size / self.natural(sp))

    def html(self) -> str:
        out = []
        for i, b in enumerate(self.blocks):
            if b.score:
                f = self.natural(b.score) * self.scale.get(i, 1.0)
                bm = (f"bookmark-level:1; bookmark-label:'{_css_str(b.bookmark)}';" if b.bookmark else "")
                out.append(f'<div class="score" id="b{i}" style="{bm}width:{b.score.width * f:.2f}pt;'
                           f'height:{b.score.height * f - self.hang.get(i, 0):.2f}pt"></div>')
            else:
                keep = " keep" if _cls(b.html) in KEEP_WITH_NEXT else ""
                out.append(f'<div class="blk{keep}" id="b{i}">{b.html}</div>')
        return ("<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>"
                + "\n".join(out) + "</body></html>")

    def render(self):
        return HTML(string=self.html(), base_url=DCS_BASE,
                    url_fetcher=self.url_fetcher).render(stylesheets=self.stylesheets)


def _css_str(s: str) -> str:
    return re.sub(r"""["'\\<>&]""", "", s)  # goes inside a quoted CSS string in an HTML attribute


def _page_blocks(page) -> list[tuple[int, float, float]]:
    """(block index, top, bottom) in px for each of our blocks on a laid-out page, in order."""
    found = {}

    def walk(box):
        el = getattr(box, "element", None)
        bid = el.get("id") if el is not None else None
        if bid and bid.startswith("b") and bid[1:].isdigit() and getattr(box, "element_tag", "") == "div":
            i = int(bid[1:])
            top, bottom = box.position_y, box.position_y + box.margin_height()
            t, b = found.get(i, (top, bottom))
            found[i] = (min(t, top), max(b, bottom))
            return
        for c in getattr(box, "children", []):
            walk(c)

    walk(page._page_box)
    return sorted((i, t, b) for i, (t, b) in found.items())


def _score_rects(page) -> list[tuple[int, pymupdf.Rect]]:
    """Content rects (pt, top-left origin) of the score placeholder boxes on a laid-out page."""
    rects = []

    def walk(box):
        el = getattr(box, "element", None)
        bid = el.get("id") if el is not None else None
        if bid and el.get("class") == "score" and getattr(box, "element_tag", "") == "div":
            x, y = box.content_box_x(), box.content_box_y()
            rects.append((int(bid[1:]), pymupdf.Rect(x / PX, y / PX, (x + box.width) / PX,
                                                     (y + box.height) / PX)))
            return
        for c in getattr(box, "children", []):
            walk(c)

    walk(page._page_box)
    return rects


def _free(page, blocks) -> float:
    pb = page._page_box
    bottom = pb.content_box_y() + pb.height
    return bottom - (blocks[-1][2] if blocks else pb.content_box_y())


def _shrink_to(lay: _Layout, i: int, room: float, height: float, why: str) -> bool:
    """Shrink score block i so its current height fits in room (px), within min_size. True if changed."""
    cur = lay.scale.get(i, 1.0)
    floor = lay.min_scale(lay.blocks[i].score)
    need = cur * room / height
    # aim 3% low: margins at a page top collapse differently than mid-page, so the
    # estimate can be slightly optimistic; a retry then shrinks a bit more
    target = max(floor, need * 0.97)
    if target < cur - 0.005 and need >= floor * 0.97:
        lay.scale[i] = target
        log.debug("%s: shrinking score block %d to %.0f%%", why, i, target * 100)
        return True
    return False


def _hang(lay: _Layout, i: int, lead: float, why: str) -> bool:
    """Score block i fills a page even at min_size, so its headings (lead px) cannot sit above it.
    Let it run into the bottom page margin so they can. True if changed."""
    sp = lay.blocks[i].score
    lay.scale[i] = lay.min_scale(sp)
    full = sp.height * lay.natural(sp) * lay.scale[i] + 2 * SCORE_MARGIN
    hang = lead / PX + full - COL_H + 3  # 3pt slack for rounding
    # the estimate can come out too low (margins collapse differently at a page top);
    # the heading is still alone, so step further into the margin
    hang = max(hang, lay.hang.get(i, 0) + 6)
    if hang > lay.max_hang:
        log.debug("%s: score block %d would need %.0fpt of the bottom margin; max %dpt",
                  why, i, hang, lay.max_hang)
        return False
    lay.hang[i] = hang
    log.debug("%s: score block %d runs %.0fpt into the bottom margin", why, i, hang)
    return True


def _fix_gaps(lay: _Layout, doc) -> bool:
    """Shrink scores (never below min_size of original) so they fill a large gap before them,
    or fit on one page with the headings kept above them. True if any changed.

    All gaps are fixed per pass (one fix per full re-layout took minutes)."""
    changed = False
    pages = [_page_blocks(p) for p in doc.pages]
    for n in range(len(pages) - 1):
        if not pages[n] or not pages[n + 1]:
            continue
        # headings left alone at a page end because the score after them fills a page
        last = lay.blocks[pages[n][-1][0]]
        first_i, first_top, first_bottom = pages[n + 1][0]
        if last.score is None and _cls(last.html) in KEEP_WITH_NEXT and lay.blocks[first_i].score:
            lead = 0.0
            for i, top, bottom in reversed(pages[n]):
                b = lay.blocks[i]
                if b.score is not None or _cls(b.html) not in KEEP_WITH_NEXT:
                    break
                lead += bottom - top
            why = f"heading at end of page {n + 1}"
            changed |= (_shrink_to(lay, first_i, COL_H * PX - lead, first_bottom - first_top, why)
                        or _hang(lay, first_i, lead, why))
            continue
        free = _free(doc.pages[n], pages[n])
        if free < GAP_LIMIT * COL_H * PX:
            continue
        # walk the top of the next page: keep-with-next rows, then a score
        lead = 0.0
        for i, top, bottom in pages[n + 1]:
            b = lay.blocks[i]
            if b.score is None and _cls(b.html) in KEEP_WITH_NEXT:
                lead += bottom - top
                continue
            if b.score is not None:
                changed |= _shrink_to(lay, i, free - lead, bottom - top, f"gap on page {n + 1}")
            break
    return changed


def _describe_top(lay: _Layout, top: list[tuple[int, float, float]]) -> tuple[bool, str]:
    """What sits at the top of a page, i.e. what could not move up to fill the gap.

    Returns (caused by a too-tall score, description)."""
    keep = []
    for i, t, b in top:
        blk = lay.blocks[i]
        lead = f"{' + '.join(keep)} kept with " if keep else ""
        if blk.score:
            return True, lead + f"a score page {round((b - t) / PX)}pt tall (too tall for the gap even at {lay.min_size:.0%} size)"
        cls = _cls(blk.html)
        if cls not in KEEP_WITH_NEXT:
            return False, lead + f"a '{cls}' paragraph"
        keep.append(cls)
    return False, " + ".join(keep) or "nothing"


def _report_gaps(lay: _Layout, doc, accept_tall_gaps: bool) -> int:
    pages = [_page_blocks(p) for p in doc.pages]
    count = 0
    for n in range(len(pages) - 1):
        last = lay.blocks[pages[n][-1][0]] if pages[n] else None
        if last and last.score is None and _cls(last.html) in KEEP_WITH_NEXT:
            # break-after: avoid could not be honoured (e.g. a chain taller than a page)
            log.warning("heading_at_page_end: page %d ends with a '%s' row: %r", n + 1,
                        _cls(last.html), re.sub(r"<[^>]+>", " ", last.html).split()[:8])
        free = _free(doc.pages[n], pages[n])
        if free >= GAP_LIMIT * COL_H * PX:
            count += 1
            tall_score, what = _describe_top(lay, pages[n + 1])
            # an "accept gaps" rule makes a gap before a too-tall score INFO; any other gap is WARNING
            accepted = tall_score and accept_tall_gaps
            log.log(logging.INFO if accepted else logging.WARNING,
                    "%s: page %d is %d%% empty; page %d starts with %s",
                    "unavoidable_gap" if accepted else "large_gap",
                    n + 1, free / (COL_H * PX) * 100, n + 2, what)
    return count


def render_document(items: list[TextElement | Resolution], site_css: CSS, fetcher: Fetcher,
                    out: Path, min_size: float = 1.0, max_hang: float = 0.0,
                    accept_tall_gaps: bool = False, mark_text: bool = False) -> int:
    """Lay out the whole service, close gaps where possible, write PDF atomically. Returns pages.

    min_size, max_hang, accept_tall_gaps come from the layout rules in preferences.txt."""
    blocks = [b for item in items for b in blocks_for(item, mark_text)]
    lay = _Layout(blocks, site_css, fetcher, min_size, max_hang)
    try:
        doc = lay.render()
        passes = 1
        while passes < MAX_PASSES and _fix_gaps(lay, doc):
            doc = lay.render()
            passes += 1
        log.info("layout: %d pages after %d pass(es), %d score page(s) shrunk to close gaps, "
                 "%d run into the bottom margin to keep their headings",
                 len(doc.pages), passes, len(lay.scale), len(lay.hang))
        if passes == MAX_PASSES:
            log.warning("layout_pass_limit: stopped after %d passes; some gaps may remain", passes)
        _report_gaps(lay, doc, accept_tall_gaps)
        pdf = pymupdf.open(stream=doc.write_pdf(), filetype="pdf")
        stamped = 0
        for pno, page in enumerate(doc.pages):
            for i, rect in _score_rects(page):
                rect.y1 += lay.hang.get(i, 0)
                src = pymupdf.open(stream=lay.blocks[i].score.pdf, filetype="pdf")
                pdf[pno].show_pdf_page(rect, src, 0)
                stamped += 1
        expected = sum(1 for b in blocks if b.score)
        if stamped != expected:
            raise RenderError(f"placed {stamped} score pages but expected {expected}")
        tmp = out.with_suffix(".pdf.part")
        pdf.save(tmp, garbage=3, deflate=True)
        os.replace(tmp, out)
    except Exception as e:  # WeasyPrint/OS errors of any kind mean no valid PDF
        raise RenderError(f"Could not lay out or write {out}: {e!r}") from e
    log.info("wrote %s (%d pages)", out, len(doc.pages))
    return len(doc.pages)
