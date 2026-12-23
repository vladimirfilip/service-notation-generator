import logging
import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag

from .errors import PageStructureError
from .fetch import DCS_BASE, SITE_ROOT
from .models import Element, Hymn, Media, MediaLink, TextElement

log = logging.getLogger("sng.parse")

HYMN_CLASSES = frozenset({"hymn", "heirmos"})  # when no "hymns are" rule says otherwise
TEXT_CLASSES = {
    "actor", "actorwithdialog", "dialog", "dialogwithactor", "designation", "reading",
    "mode", "verse", "rubric", "melody", "greekmelody", "mixed", "chapverse", "inaudible",
    "break", "source", "source0", "servicesources", "servicesourcessection",
    "servicesourcestitle", "prayer", "chant", "actorinaudible", "readingzero",
    "smallcenterboldred", "noprintdesig", "sbparishname",
}
TEXT_PREFIXES = ("sb_",)  # cover and credits blocks
MARKER_RE = re.compile(r"^(bkmrk\d+|[be][rm]c_.*)$")  # empty layout markers, hidden on the site
MODE_RE = re.compile(r"\|misc\.Mode([1-8])$")
# A litany or exclamation starts a new section. Fixed hymns like the
# Trisagion or Cherubic Hymn have no mode on the page and must not inherit one.
MODE_RESET_CLASSES = {"dialog"}
KIND_BY_TITLE = {"Byzantine": "byzantine", "Western": "western", "audio": "audio"}


KEY_RE = re.compile(r"^(.*?)_[a-z]{2}_[A-Z]{2}_[^|]*\|(.*)$")


def _key(span: Tag) -> str:
    """'oc.m3.d4_en_US_goadedes|ocMA.Kathisma32.text' -> 'oc.m3.d4|ocMA.Kathisma32.text'.

    The topic after '|' alone is not unique (Kathisma32 exists for several days);
    the translator suffix differs between a media row and its hymn, so drop only that."""
    raw = span.get("data-key", "")
    m = KEY_RE.match(raw)
    if not m:
        log.warning("unparsed_data_key: %r", raw)
        return raw
    return f"{m.group(1)}|{m.group(2)}"


def _english_column(rows: list[Tag]) -> str:
    """Pick the cell class holding English, by counting '_en_' data-keys per column."""
    counts = {}
    for cls in ("leftCell", "rightCell"):
        counts[cls] = sum(
            1 for tr in rows for td in tr.find_all("td", class_=cls, recursive=False)
            for s in td.select("span.kvp") if "_en_" in s.get("data-key", "")
        )
    col = max(counts, key=counts.get)
    if counts[col] == 0:
        raise PageStructureError(f"No English text found in either column ({counts})")
    log.debug("English column: %s (counts %s)", col, counts)
    return col


def _media(td: Tag, row: int) -> Media:
    group = td.select_one("div.media-group")
    links = []
    for a in group.find_all("a", attrs={"data-jqm-dropdown": True}):
        title = a.get("title", "")
        kind = next((v for k, v in KIND_BY_TITLE.items() if k in title), None)
        if kind is None:
            log.warning("unknown_media_kind: row=%d title=%r", row, title)
            continue
        menu = group.select_one(a["data-jqm-dropdown"])
        if menu is None:
            log.warning("media_menu_missing: row=%d id=%s", row, a["data-jqm-dropdown"])
            continue
        for item in menu.select("li a[href]"):
            href = item["href"]
            path = parse_qs(urlparse(href).query).get("file", [None])[0]
            url = urljoin(SITE_ROOT, path) if path else urljoin(DCS_BASE, href)
            seg = "/b/" if kind == "byzantine" else "/w/" if kind == "western" else None
            if seg and seg not in url:
                log.warning("media_kind_path_mismatch: row=%d kind=%s url=%s", row, kind, url)
            links.append(MediaLink(
                kind=kind, url=url,
                composer=item.select_one(".mediaMenuItemPeople").get_text(strip=True).rstrip("/")
                if item.select_one(".mediaMenuItemPeople") else "",
                item_id=item.select_one(".mediaMenuItemId").get_text(strip=True)
                if item.select_one(".mediaMenuItemId") else "",
            ))
    span = group.find_parent("span", class_="kvp")
    return Media(row=row, key=_key(span) if span else "", links=links)


def hymn_text(p: Tag) -> str:
    p = BeautifulSoup(str(p), "lxml").p  # copy, so stripping doesn't touch the page
    for v in p.select("span.versiondesignation"):
        v.decompose()
    return " ".join(p.get_text(" ").split())


def parse_service(html: str, leave_out_keys: list[str] = (),
                  leave_out_after: list[tuple[str, frozenset, frozenset]] = (),
                  hymn_classes: frozenset[str] = HYMN_CLASSES) -> list[Element]:
    """hymn_classes: paragraph classes that are hymns; every other row is text.
    leave_out_keys: rows with a data-key containing any of these are not printed.
    leave_out_after: (row class, row topics, heading topics) from "leave out" rules: rows of
    that class whose topics are all in row topics, right after a row whose first topic is a
    heading topic (or after rows the same rule already left out), are not printed."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table#biTable")
    if table is None:
        raise PageStructureError("No table#biTable on page; DCS layout changed or wrong page")
    rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
    col = _english_column(rows)

    out: list[Element] = []
    mode, mode_row = None, None
    skipped = by_key = by_heading = 0
    after_heading = [False] * len(leave_out_after)
    for i, tr in enumerate(rows):
        td = tr.find("td", class_=col, recursive=False)
        if td is None:
            continue
        if td.select_one("div.media-group"):
            out.append(_media(td, i))
            continue
        for child in td.children:
            if isinstance(child, NavigableString):
                if child.strip():
                    log.warning("unexpected_content: row=%d loose text %r, copied as text", i, child.strip()[:60])
                    out.append(TextElement(i, "loose", f"<p>{child}</p>"))
                continue
            if not isinstance(child, Tag):
                continue
            if child.name != "p":
                if child.get_text(strip=True):
                    log.warning("unexpected_content: row=%d <%s>, copied as text", i, child.name)
                    out.append(TextElement(i, child.name, str(child)))
                continue
            cls = (child.get("class") or [""])[0]
            if MARKER_RE.match(cls):
                skipped += 1
                continue
            if any(k in s.get("data-key", "") for s in child.select("span.kvp") for k in leave_out_keys):
                by_key += 1
                continue
            topics = [s.get("data-key", "").split("|")[-1] for s in child.select("span.kvp")]
            if any(after and cls == c and topics and set(topics) <= rows
                   for after, (c, rows, _) in zip(after_heading, leave_out_after)):
                by_heading += 1
                continue  # after_heading stays set: "Glory. Both now." is followed by both verses
            after_heading = [bool(topics) and topics[0] in heads for _, _, heads in leave_out_after]
            modes = [int(m.group(1)) for s in child.select("span.kvp")
                     if (m := MODE_RE.search(s.get("data-key", "")))]
            if modes:
                mode, mode_row = modes[-1], i
            elif cls in MODE_RESET_CLASSES:
                mode, mode_row = None, i  # new section; an old mode would be a wrong guess
            if cls in hymn_classes:
                span = child.select_one("span.kvp")
                out.append(Hymn(row=i, cls=cls, key=_key(span) if span else "", text=hymn_text(child),
                                html=str(child), mode=mode, mode_row=mode_row))
                continue
            if cls not in TEXT_CLASSES and not cls.startswith(TEXT_PREFIXES):
                log.warning("unknown_class: row=%d class=%r copied as text: %r",
                            i, cls, child.get_text(" ", strip=True)[:60])
            out.append(TextElement(i, cls, str(child)))

    hymns = sum(isinstance(e, Hymn) for e in out)
    media = sum(isinstance(e, Media) for e in out)
    log.info("parsed %d rows: %d hymns, %d media rows, %d text paragraphs, %d markers skipped, "
             "%d rows left out by key, %d rows left out after a heading",
             len(rows), hymns, media, len(out) - hymns - media, skipped, by_key, by_heading)
    if hymns == 0:
        raise PageStructureError("No hymns found on page")
    return out
