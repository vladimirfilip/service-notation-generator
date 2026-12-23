import logging

from .models import Element, Hymn, HymnGroup, Media, TextElement

log = logging.getLogger("sng.group")

PLACEHOLDER_KEYS = {"properties|media.key", ""}  # media row not tied to a text key


def _unkeyed(m: Media) -> bool:
    """True when the media key cannot match its hymn's key, so position decides.
    '.MM.' keys alias a shared score (meVE.MM.GeneralApolytikion1 sits above meVE.Apolytikion1)."""
    return m.key in PLACEHOLDER_KEYS or ".MM." in m.key


def _unused(m: Media, why: str):
    """Placeholder media often serves non-hymns (litany Kyrie, Alleluia): expected, so INFO.
    Keyed media that never finds its hymn means our parsing is off: WARNING."""
    level = logging.INFO if m.key in PLACEHOLDER_KEYS else logging.WARNING
    log.log(level, "%s: row=%d key=%r %s; links: %s", "unused_media" if level == logging.INFO
            else "orphan_media", m.row, m.key, why, [l.url for l in m.links if l.kind != "audio"])
BETWEEN_CLASSES = frozenset({"verse", "designation", "mode"})  # may sit between repeats of a refrain


def build_segments(elements: list[Element], includes_rows: dict[str, str] | None = None,
                   includes_next: dict[str, str] | None = None,
                   group_repeats: bool = False,
                   between_classes: frozenset[str] = BETWEEN_CLASSES) -> list[TextElement | HymnGroup]:
    """Attach media rows to their hymns and merge repeated refrains into groups.

    includes_rows: hymn key -> row class; adjacent rows of that class join the hymn's group,
    so they are not printed next to its score (without a score the group prints as text).
    includes_next: hymn key -> key of the hymn just before whose score already holds it.
    group_repeats: a hymn repeated right after itself (only between_classes rows between) joins
    the first one's group: one score holds the refrain, its repeats and those rows.
    between_classes: rows that may sit inside a group (repeats, includes_next)."""
    includes_next = includes_next or {}
    out: list[TextElement | HymnGroup] = []
    pending: Media | None = None
    group: HymnGroup | None = None
    between: list[TextElement] = []

    def close():
        nonlocal group, between
        if group:
            out.append(group)
            out.extend(between)
        group, between = None, []

    for e in elements:
        if isinstance(e, Media):
            if pending:
                _unused(pending, "matched no hymn before next media row")
            pending = e
            continue
        if isinstance(e, TextElement):
            if pending and _unkeyed(pending) and e.cls not in BETWEEN_CLASSES:
                # unkeyed media belongs to a hymn directly below it, past verses at most
                # (antiphons: media, verse 1, refrain); never to a hymn after a litany
                _unused(pending, f"next row {e.row} ({e.cls}) is not a hymn")
                pending = None
            if group and e.cls in between_classes:
                between.append(e)
            elif group:
                close()
                out.append(e)
            else:
                out.append(e)
            continue
        # Hymn
        if pending and (pending.key == e.key or _unkeyed(pending)):
            if _unkeyed(pending):
                log.info("media_key_placeholder: media row %d attached to next hymn row %d (%s)",
                         pending.row, e.row, e.key)
            e.media = pending.links
            pending = None
        if group and e.key and ((group_repeats and group.first.key == e.key)
                                or group.first.key == includes_next.get(e.key)):
            group.items.extend(between)
            group.items.append(e)
            between = []
            continue
        close()
        group = HymnGroup(items=[e])
    close()
    if pending:
        _unused(pending, "matched no hymn")
    return _absorb_verses(out, includes_rows or {})


def _absorb_verses(out: list[TextElement | HymnGroup],
                   includes_rows: dict[str, str]) -> list[TextElement | HymnGroup]:
    def is_verse(x, cls):
        return isinstance(x, TextElement) and x.cls == cls

    result: list[TextElement | HymnGroup] = []
    i = 0
    while i < len(out):
        seg = out[i]
        if isinstance(seg, HymnGroup) and seg.first.key in includes_rows:
            cls = includes_rows[seg.first.key]
            before = []
            while result and is_verse(result[-1], cls):
                before.insert(0, result.pop())
            j = i + 1
            while j < len(out) and is_verse(out[j], cls):
                j += 1
            after = out[i + 1:j]
            seg.items = before + seg.items + after
            if before or after:
                log.info("verses_in_score: rows %s join hymn row %d (%s)",
                         [v.row for v in before + after], seg.first.row, seg.first.key)
            result.append(seg)
            i = j
            continue
        result.append(seg)
        i += 1
    return result
