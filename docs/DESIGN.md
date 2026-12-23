# Service Notation Generator: High-Level Design

Companion to `SPEC.md`. Section 2 records what the DCS page looks like; the rest
describes how the app is built.

## 1. Stack

- Python 3.12 (installed).
- `requests` for HTTP, `beautifulsoup4` + `lxml` for parsing (both installed).
- `weasyprint` to lay out the whole service from the page's own HTML and CSS,
  so text looks like the site. It needs the system Pango library (present on
  Ubuntu desktop).
- `pymupdf` to validate notation PDFs, find ink to trim blank space, and stamp
  score pages (vector) into the laid-out PDF.
- `PySide6` for the GUI; its `QtPdf` module (`QPdfView`) shows the result
  without a browser.
- `pytest` for tests.

Why Python + Qt rather than Electron/Tauri: the hard part is scraping and PDF
assembly, both best served by Python libraries, and one language keeps the
backend and GUI in a single process with no IPC layer.

## 2. DCS page anatomy (from the 2026-10-24 Matins fixture)

### 2.1 Page

- `<title data-language="GR-EN">se.m10.d24.ma</title>`. `data-language` is `EN`
  on the English-only page.
- `<base href="../../../../../../../">` resolves relative links to
  `https://dcs.goarch.org/goa/dcs/`.
- All content is in one table: `table#biTable`, 333 `<tr>` rows.
- Each row has `td.leftCell` (Greek) and `td.rightCell` (English) on `gr-en`
  pages. The `en` page has only `td.rightCell`. Same 333 rows, same media.
- Styling is in `css/alwb.css` (relative to the base href).

### 2.2 Text spans

Each piece of text is a `<span class="kvp" data-key="<library>_<lang>_<translator>|<topic.key>">`.
Examples:

```
liturgical.verses_en_US_saas|psMA.beginning.v1.text   (God is the Lord)
he.ga_en_US_dedes|heGA.TasAlgidonas.text              (Apolytikion)
me.m10.d24_en_US_dedes|meMA.Exaposteilarion1.text    (Menaion, Oct 24)
oc.m3.d7_en_US_goadedes|ocMA.Aposticha1.text          (Octoechos, Mode 3, Saturday)
```

A text's identity is library + topic with the language/translator suffix
removed: `oc.m3.d4|ocMA.Kathisma32.text`. The topic alone is not unique
(`ocMA.Kathisma32.text` appears for three different Octoechos days in the
fixture), and the translator differs between a media row and its hymn
(`he.h.m6_en_US_dedes` vs `he.h.m6_en_US_goadedes`).

`<span class="versiondesignation">[SAAS]</span>` is appended to scripture
quotes. It is printed in text, but removed when computing a hymn's first five
words.

### 2.3 Paragraph classes (English column, counts in fixture)

```
42 actor           33 dialog          29 hymn+heirmos (27+2)
25 designation     23 dialogwithactor 23 reading
16 mode            16 verse           14 greekmelody
 8 mixed            8 rubric           3 melody
 1 chapverse        1 inaudible        cover/credits: sb_*, source*, servicesources*
 empty markers: bkmrk*, brc_*, erc_*, bmc_*, emc_*, break
```

### 2.4 Mode

The mode is a span with key `misc.ModeN` (N = 1..8; `Mode8` is shown as
"Mode pl. 4."). It appears either in its own `<p class="mode">` row or inside a
`designation` row ("The Magnificat. Mode pl. 4."). A hymn takes the most recent
mode seen above it. Example: the Theotokion at row 93 has no mode row and
inherits Mode 3 from row 84. A `dialog` row (litany, exclamation) resets the
mode to unknown. Without the reset, the Liturgy's Cherubic Hymn inherited Mode 4
from the prokeimenon 60 rows above. Resetting on `designation` too was tried and
rejected: "Sticheron 1." is a designation, and the Vespers stichera lost their
real Mode 4.

Unkeyed media rows (`properties|media.key` or no key) attach only to a hymn
directly below, skipping `verse`/`designation`/`mode` rows (Liturgy Antiphon 2:
media, verse 1, refrain). Anything else in between means the score serves a
non-hymn (litany Kyrie, Alleluia, communion hymns); it is logged as INFO
`unused_media` with its links. Keyed media that finds no hymn stays a WARNING.

When a hymn has an Octoechos media link, its path holds a mode too
(`/oc/m8/...`). If it disagrees with the text mode, log a WARNING and trust the
text.

### 2.5 Media rows (the Byzantine / Western / audio icons)

A media row is a row whose cell holds `span.kvp > div.media-group`. Inside are
up to three icon links, each pointing at a dropdown list of scores:

```html
<a href="#" data-jqm-dropdown="#jqm-dropdown-20669"
   title="To view a Byzantine score, click here.">...</a>
<div id="jqm-dropdown-20669" class="jqm-dropdown ...">
  <ul><li><a href="js/viewer/web/viewer.html?file=/media/m/dedes/en/oc/m1/d1/ma/b/godisthelord.pdf">
      <span class="mediaMenuItemId">c1111</span> -
      <span class="mediaMenuItemPeople">SDedes/</span></a></li> ...
```

- Kind comes from the `title` ("Byzantine", "Western", "audio") and is
  confirmed by the path segment `/b/` or `/w/`.
- The real PDF is the `file=` query parameter, served from the site root:
  `https://dcs.goarch.org/media/m/dedes/en/oc/m1/d1/ma/b/godisthelord.pdf`
  (200, `application/pdf`). Prefixing `/goa/dcs/` gives 404.
- Composer is in `mediaMenuItemPeople`.
- Use only the media row in the English cell; the Greek cell links Greek
  scores.

The media row sits directly above the hymn it serves, usually after the mode
row. The media `span.kvp` carries the hymn's data-key, so attachment is
checked, not assumed: a media row attaches to the next hymn whose key
matches. One exception in the fixture: the "God is the Lord" media row
has key `properties|media.key` (a placeholder), so a placeholder
key attaches to the next hymn and logs INFO `media_key_placeholder`. A media
row that attaches to no hymn before the next media row is a WARNING
(`orphan_media`).

Media in the fixture (English cell):

| Row | Hymn | Byzantine | Western |
|---|---|---|---|
| 48 | God is the Lord | Dedes, Theodoridis | Dedes |
| 55 | Apolytikion "The holy martyrs..." | none | Dedes |
| 60 | Theotokion "When Gabriel had said..." | Dedes | Dedes |
| 155 | Magnificat refrain "Greater in honor..." | Dedes C/F, Theodoridis C/F | Dedes C/F |
| 197 | Exaposteilarion "Arethas, the all-lauded..." | none | Dedes |
| 201 | Theotokion "Conceiving supernaturally..." | none | Dedes |
| 302 | Apolytikion (repeat) | none | Dedes |

17 of 24 hymn groups have no notation on DCS, so for this service the LOCAL tier is
what fills the gaps.

## 3. Architecture

Pipeline of small modules with typed data between them. The GUI and CLI are
thin shells over `pipeline.run()`.

```
            url
             |
  urlinfo.parse_url ------> ServiceId(date, service_code, lang, url)
             |
  fetch.get_page ---------> html: str
             |
  parse.parse_service ----> list[Element]   (Text | Hymn | Media | Skipped)
             |
  group.build_groups -----> list[Segment]   (TextSegment | HymnGroup)
             |
  resolve.resolve_group --> Resolution per group (tier, score pages or text, attempts)
     |-- sources/local.py      tier LOCAL
     |-- sources/dcs.py        tiers DCS_BYZANTINE, DCS_WESTERN
     |-- score.prepare         condensed score pages (blank space removed)
             |
  render.render_document -> one PDF: WeasyPrint layout passes + PyMuPDF score stamping
             |
  report.write -----------> .log, .report.json, summary
```

### 3.1 Package layout

```
service_notation_generator/
  __init__.py
  models.py      dataclasses: ServiceId, Element kinds, MediaLink, HymnGroup,
                 TierAttempt, Resolution, RunSummary
  errors.py      exception hierarchy (§4)
  log.py         logger setup: file handler, JSON report collector, GUI hook
  urlinfo.py     URL validation, ServiceId, output file names
  fetch.py       HTTP with timeout, retries, content-type and %PDF checks
  parse.py       HTML -> Elements (classification, mode tracking, media)
  group.py       Elements -> Segments (hymn groups, media attachment)
  sources/
    local.py     hymn-sources lookup, name normalisation
    dcs.py       pick first score of a kind, download
  resolve.py     tier chain, one Resolution per group
  preferences.py parses preferences.txt (user rules) and applies them: inserted hymns,
                 which hymns get notation, fixed files, preferred DCS scores,
                 which rows and hymns a score already contains, rows left out,
                 score size and gap rules for the layout
  score.py       notation PDF -> condensed vector pages (blank space removed)
  render.py      single-flow layout, gap fixing, score stamping, atomic write
  pipeline.py    run(url, progress_cb) -> RunSummary
  __main__.py    CLI: `python -m service_notation_generator <url>`
gui/
  app.py         PySide6 window (URL bar, log panel, PDF panel) and the QThread worker
  highlight.py   syntax colours for the Log and Preferences used tabs
hymn-sources/
output/
tests/
  fixtures/      saved DCS pages, tiny sample PDFs
  test_*.py      one per module
```

Each module has one job and a narrow interface, so it can be written and
tested on its own (and by a separate sub-agent, §7).

### 3.2 Key types

```python
@dataclass(frozen=True)
class ServiceId:
    url: str
    date: date            # from /YYYY/MM/DD/
    service_code: str     # "ma"
    service_name: str     # "Matins"
    lang: str             # "en" | "gr-en"
    def stem(self) -> str: ...   # "2026-10-24_Matins_en"

@dataclass
class MediaLink:
    kind: Literal["byzantine", "western", "audio"]
    url: str              # absolute https://dcs.goarch.org/media/...
    composer: str         # "SDedes"
    item_id: str          # "c1111"

@dataclass
class Hymn:
    row: int              # <tr> index, for debugging
    key: str              # e.g. "he.ga|heGA.TasAlgidonas.text"
    text: str             # normalised plain text
    html: str             # original English cell HTML, for TEXT fallback
    mode: int | None
    media: list[MediaLink]

@dataclass
class TierAttempt:
    tier: Literal["LOCAL", "DCS_BYZANTINE", "DCS_WESTERN", "TEXT"]
    outcome: Literal["hit", "miss", "error", "skipped"]
    reason: str           # "no_file", "no_file_any_mode", "http_404", "not_a_pdf", ...
    detail: dict          # path tried, URL, status code, exception text
    ms: int

@dataclass
class Resolution:
    group: HymnGroup
    chosen: str           # tier name
    pdf: bytes | None
    attempts: list[TierAttempt]
```

### 3.3 Rendering (`score.py`, `render.py`)

One WeasyPrint document holds the whole service. Each English paragraph becomes a
`div` with its original HTML; the site CSS (`css/alwb.css`) is applied, with
overrides for print (white background, `height: auto` on `html, body`, which the
site pins to one screen).

Scores: `score.prepare` turns every page of a notation PDF into a condensed
one-page PDF. It rasterises the page at 36 dpi only to find ink, trims blank
margins, and shortens blank bands taller than 0.75in to 0.25in by copying the
inked regions with `show_pdf_page(clip=...)`. Nothing else about the score's
layout is assumed. Splitting score pages at their blank bands was tried and
rejected: it separated titles from their music.

Layout passes: scores are laid out as empty boxes of the exact size, on US
Letter with 0.5in margins. After each pass, a score that follows a page more
than 25% empty (after any keep-with-next rows), or whose headings were left at
the end of the previous page, is shrunk to fit. No score goes below 90% of its
original size (`MIN_SIZE`); 80% made neumes visibly unequal between hymns. All
such fixes are made per pass, up to 8 passes. A score whose headings still end the previous
page at 90% gets a shorter placeholder box and is stamped up to `MAX_HANG`
(30pt) into the bottom page margin (`_hang`). Then the PDF is written and
PyMuPDF stamps each condensed score page into its box. Drawing the scores as
SVG through WeasyPrint was tried and took ~1s per score page.

Keep-with-next rows (`actor`, `designation`, `mode`, `melody`, `greekmelody`,
`mixed`, `chapverse`, `rubric`, `source0`, `verse`, ...) get
`break-after: avoid`, so a heading never ends a page.

Bookmarks come from CSS `bookmark-label` on each score's first box. Output is
written to a `.part` file and renamed on success.

## 4. Errors and logging

### 4.1 Exception hierarchy

```
GeneratorError
  InvalidUrlError        fatal
  FetchError             (url, status, cause)      fatal for the page, per-hymn for scores
  PageStructureError     fatal: no biTable, no English cells, no hymns
  NotationError          per-hymn: corrupt PDF, ambiguous local match, wrong content type
  RenderError            fatal
  AssemblyError          fatal
```

Tier functions never return `None` to mean "something went wrong". They return
a `TierAttempt` with `outcome="miss"` for a normal absence, or raise
`NotationError`/`FetchError`, which `resolve.py` catches, records as
`outcome="error"` with the exception text and traceback, and moves to the next
tier. That is the only place per-hymn exceptions are caught.

Unexpected exceptions (bugs) anywhere are caught once, at `pipeline.run`, logged
with traceback, and the run is reported as failed.

### 4.2 Log levels

- INFO: run start/end, each hymn's chosen tier, files written.
- WARNING: tier `error`, unknown paragraph class, orphan media, mode mismatch,
  missing CSS, unmapped service code.
- ERROR: fatal failures.
- DEBUG: every row classified, every HTTP request.

### 4.3 Log line format

```
2026-10-23 14:02:11.412 INFO  resolve  row=56 key=heGA.TasAlgidonas.text mode=1 chosen=DCS_WESTERN
    LOCAL         miss   no_file  expected="The holy martyrs suffered painful - Mode 1.pdf"
    DCS_BYZANTINE miss   no_link
    DCS_WESTERN   hit    url=https://dcs.goarch.org/media/m/dedes/en/he/ga/w/tasalgidonas.pdf composer=SDedes pages=1 ms=412
```

## 5. Report file (`.report.json`)

```json
{
  "service": {"url": "...", "date": "2026-10-24", "service": "Matins", "lang": "gr-en"},
  "started": "...", "finished": "...", "status": "completed_with_warnings",
  "counts": {"LOCAL": 0, "DCS_BYZANTINE": 3, "DCS_WESTERN": 4, "TEXT": 17, "warnings": 2},
  "hymns": [
    {"row": 56, "key": "heGA.TasAlgidonas.text", "mode": 1,
     "first_words": "The holy martyrs suffered painful",
     "expected_local_name": "The holy martyrs suffered painful - Mode 1.pdf",
     "group_size": 1, "chosen": "DCS_WESTERN",
     "attempts": [ ... TierAttempt ... ],
     "media_available": [ ... MediaLink ... ]}
  ],
  "warnings": [ {"code": "orphan_media", "row": 0, "detail": "..."} ]
}
```

`expected_local_name` for every TEXT hymn doubles as a to-do list of scores the
chanter could add to `hymn-sources/`.

## 6. GUI threading

`pipeline.run` runs in a `QThread`. A logging handler emits each record through
a Qt signal to the log panel, so the UI never blocks and every log line the file
gets, the panel gets too. On finish, the worker emits the `RunSummary`; the
window loads the PDF into `QPdfView` and shows the summary line. Exceptions
inside the worker are sent as a `failed` signal and shown; they never vanish in
the thread.

## 7. Build plan (sub-agent split)

Modules have no cross-dependencies beyond `models.py` and `errors.py`, which
are written first. After that these can be built in parallel, each with its own
tests against the fixtures:

1. `models.py`, `errors.py`, `log.py`, `urlinfo.py` (foundation, done first).
2. `parse.py` + `group.py`: test against both fixtures, assert the counts and
   the media table in §2.5.
3. `fetch.py` + `sources/dcs.py` + `sources/local.py`: tests with a fake HTTP
   layer (404, 500, HTML-instead-of-PDF, timeout) and temp `hymn-sources`.
4. `score.py` + `render.py`: tests on small fixture PDFs.
5. `resolve.py` + `pipeline.py` + `__main__.py`: end-to-end test on the fixture
   with network mocked, checking the report against SPEC §9.
6. `gui/`: after the CLI works end to end.

A review pass at the end greps for `except` and checks each one against the
failure policy in SPEC §8.

## 8. Service code names

Known from DCS URLs: `ma` Matins, `ve` Vespers, `li` Divine Liturgy,
`co` Compline, `gh` Great Hours (to confirm by browsing `servicesindex.html`
before implementation; unknown codes fall back per SPEC §6).
