"""Turn a notation PDF into compact one-page PDFs, one per score page, for the page flow.

Nothing about the score's layout is assumed: each page is kept whole and in order,
never split (splitting at blank bands was tried: it cut titles away from their music).
Only blank space is touched: outer margins are trimmed, and any blank band taller
than BIG_GAP inside a page is shortened to KEPT_GAP."""
import logging
from dataclasses import dataclass

import pymupdf

from .errors import NotationError

log = logging.getLogger("sng.score")

DPI = 36            # coarse raster, only used to find where the ink is
INK = 235           # gray level below which a pixel counts as ink
BIG_GAP = 54        # pt (0.75in): blank bands taller than this are "large"
KEPT_GAP = 18       # pt: what a large band is shortened to
PAD = 4             # pt kept around ink


@dataclass
class ScorePage:
    pdf: bytes       # one-page vector PDF of the condensed score page
    width: float     # pt
    height: float    # pt
    source_page: int
    collapsed: int   # number of large blank bands shortened


def open_pdf(data: bytes, origin: str) -> pymupdf.Document:
    if not data.startswith(b"%PDF"):
        raise NotationError("not_a_pdf", f"{origin} starts with {data[:20]!r}")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # PyMuPDF raises assorted types for bad files
        raise NotationError("corrupt_pdf", f"{origin}: {e!r}") from e
    if doc.needs_pass:
        raise NotationError("encrypted_pdf", origin)
    if doc.page_count == 0:
        raise NotationError("empty_pdf", origin)
    return doc


def _ink_runs(page: pymupdf.Page) -> tuple[list[tuple[float, float]], float, float] | None:
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    w, h, s = pix.width, pix.height, pix.samples
    k = 72 / DPI
    cols = [x for x in range(w) if min(s[x::w]) < INK]
    if not cols:
        return None
    runs, y = [], 0
    while y < h:
        if min(s[y * w:(y + 1) * w]) < INK:
            start = y
            while y < h and min(s[y * w:(y + 1) * w]) < INK:
                y += 1
            if runs and (start - runs[-1][1]) * k <= BIG_GAP:
                runs[-1][1] = y
            else:
                runs.append([start, y])
        else:
            y += 1
    return [(a * k, b * k) for a, b in runs], cols[0] * k, (cols[-1] + 1) * k


def prepare(data: bytes, origin: str, skip_marks: list[str] = ()) -> list[ScorePage]:
    """Raises NotationError if the PDF is unusable or has no ink at all.

    skip_marks: pages whose text contains any of these ("leave out score pages marked") are left out."""
    src = open_pdf(data, origin)
    pages, marked = [], 0
    try:
        for pno in range(src.page_count):
            page = src[pno]
            text = " ".join(page.get_text().split())
            mark = next((m for m in skip_marks if m in text), None)
            if mark:
                log.info("marked_page: page %d (%r) left out of %s", pno + 1, mark, origin)
                marked += 1
                continue
            found = _ink_runs(page)
            if found is None:
                log.info("blank page %d skipped in %s", pno + 1, origin)
                continue
            runs, x0, x1 = found
            r = page.rect
            x0, x1 = max(r.x0, x0 - PAD), min(r.x1, x1 + PAD)
            clips = [pymupdf.Rect(x0, max(r.y0, a - PAD), x1, min(r.y1, b + PAD)) for a, b in runs]
            height = sum(c.height for c in clips) + KEPT_GAP * (len(clips) - 1)
            dst = pymupdf.open().new_page(width=x1 - x0, height=height)
            y = 0.0
            for c in clips:
                dst.show_pdf_page(pymupdf.Rect(0, y, c.width, y + c.height), src, pno, clip=c)
                y += c.height + KEPT_GAP
            pages.append(ScorePage(dst.parent.tobytes(), x1 - x0, height, pno + 1, len(clips) - 1))
    except NotationError:
        raise
    except Exception as e:  # PyMuPDF failure while rasterising or copying a page
        raise NotationError("score_convert_failed", f"{origin}: {e!r}") from e
    if not pages and marked:
        raise NotationError("marked_pages_only", f"{origin}: every page is marked {list(skip_marks)}")
    if not pages:
        raise NotationError("blank_pdf", f"{origin}: no ink on any page")
    return pages
