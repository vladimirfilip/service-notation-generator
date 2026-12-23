import logging
import time
import traceback
from pathlib import Path

from .errors import GeneratorError, NotationError
from .fetch import Fetcher
from .models import HymnGroup, Resolution, TierAttempt
from . import score
from .sources import dcs
from .sources.local import LocalSources

log = logging.getLogger("sng.resolve")

DEFAULT_TIERS = ("LOCAL", "DCS_BYZANTINE", "DCS_WESTERN", "TEXT")  # when no "try scores from" rule says otherwise
DCS_KIND = {"DCS_BYZANTINE": "byzantine", "DCS_WESTERN": "western"}


def _try(tier, fn) -> tuple[TierAttempt, list | None]:
    """Run one tier. fn returns (score pages, detail) on hit or (None, reason) on miss.

    This is the only place per-hymn errors are caught: they become an 'error' attempt."""
    t = time.monotonic()
    try:
        data, info = fn()
    except GeneratorError as e:
        a = TierAttempt(tier, "error", getattr(e, "reason", type(e).__name__),
                        {"error": str(e), "traceback": traceback.format_exc()})
        data = None
    else:
        a = (TierAttempt(tier, "hit", "found", info) if data is not None
             else TierAttempt(tier, "miss", info))
    a.ms = int((time.monotonic() - t) * 1000)
    return a, data


def _dcs_tier(fetcher: Fetcher, links, kind, mode, prefer: str | None, skip_marks):
    def fn():
        found = [l for l in links if l.kind == kind]
        if not found:
            return None, "no_link"
        # user decision: first in page order, unless a "prefer" rule picks another
        link = next((l for l in found if prefer and prefer in l.url), found[0])
        if prefer and prefer not in link.url and not link.url.endswith(".html"):  # index: dcs applies it
            log.warning("prefer_unmatched: no %s score URL contains %r; using %s", kind, prefer, link.url)
        data, origin = dcs.fetch_score(fetcher, link, mode, prefer)
        pages = score.prepare(data, origin, skip_marks)
        return pages, {"url": link.url, "composer": link.composer, **_score_info(pages),
                       "alternatives": [l.url for l in found if l is not link]}
    return fn


def _score_info(pages) -> dict:
    return {"pages": len(pages), "gaps_collapsed": sum(p.collapsed for p in pages)}


def text_only(group: HymnGroup, reason: str, local: LocalSources) -> Resolution:
    """No notation wanted for this hymn: print as text, no tiers tried."""
    h = group.first
    res = Resolution(group, "TEXT", None, [TierAttempt("TEXT", "hit", reason)],
                     local.first_words(h.text), local.expected_name(h.text, h.mode))
    _log(res)
    return res


def resolve_group(group: HymnGroup, local: LocalSources, fetcher: Fetcher,
                  fixed: Path | None = None, fixed_only: bool = False, prefer: str | None = None,
                  tiers: tuple[str, ...] = DEFAULT_TIERS, skip_marks: list[str] = ()) -> Resolution:
    """fixed: the LOCAL tier uses this file; a missing file is an error. fixed_only: and no DCS tier
    is tried. prefer: take the DCS score whose URL contains this text, if any does.
    tiers: sources to try, in order; "TEXT" prints the hymn as text. If none succeeds the hymn
    is OMITTED (not printed). skip_marks: score pages marked with these are left out."""
    h = group.first
    attempts: list[TierAttempt] = []
    exp = fixed.name if fixed else local.expected_name(h.text, h.mode)
    chosen = "OMITTED"
    if fixed:
        tiers = ("LOCAL",) + tuple(t for t in tiers if t != "LOCAL" and (t == "TEXT" or not fixed_only))

    def local_fn():
        if fixed:
            try:
                r = fixed.read_bytes(), fixed
            except OSError as e:
                raise NotationError("unreadable_local", f"{fixed}: {e}") from e
        else:
            r = local.find(h.text, h.mode)
        if not r:
            return None, ("no_file" if h.mode else "no_file_any_mode" if local.any_mode
                          else "no_mode")
        pages = score.prepare(r[0], str(r[1]), skip_marks)
        return pages, {"path": str(r[1]), **_score_info(pages)}
    pages = None
    for tier in tiers:
        if tier == "TEXT":
            attempts.append(TierAttempt("TEXT", "hit", "fallback"))
            chosen = "TEXT"
            break
        fn = local_fn if tier == "LOCAL" else _dcs_tier(fetcher, h.media, DCS_KIND[tier], h.mode,
                                                       prefer, skip_marks)
        a, pages = _try(tier, fn)
        attempts.append(a)
        if pages:
            chosen = tier
            break
    if chosen == "OMITTED":
        attempts.append(TierAttempt("OMITTED", "hit", "no_score_and_no_text_tier"))

    res = Resolution(group, chosen, pages, attempts, local.first_words(h.text), exp)
    _log(res)
    return res


def _log(r: Resolution):
    h = r.group.first
    lines = [f"row={h.row} key={h.key} mode={h.mode} (from row {h.mode_row}) "
             f"members={len(r.group.hymns)} chosen={r.chosen} first_words={r.first_words!r}"]
    for a in r.attempts:
        detail = {k: v for k, v in a.detail.items() if k != "traceback"}
        if a.tier == "LOCAL" and r.expected_local_name:
            detail.setdefault("expected", r.expected_local_name)
        lines.append(f"    {a.tier:<13} {a.outcome:<7} {a.reason:<14} {detail} {a.ms}ms")
    errors = [a for a in r.attempts if a.outcome == "error"]
    log.log(logging.WARNING if errors else logging.INFO, "\n".join(lines))
    for a in errors:
        log.debug("traceback for %s row=%d:\n%s", a.tier, h.row, a.detail.get("traceback"))
