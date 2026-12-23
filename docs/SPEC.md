# Service Notation Generator: Specification

Status: draft, 2026-10-23. Built from analysis of
`https://dcs.goarch.org/goa/dcs/h/s/2026/10/24/ma/gr-en/index.html` (saved as
`tests/fixtures/2026-10-24_ma_gr-en.html`, English-only twin in
`tests/fixtures/2026-10-24_ma_en.html`).

## 1. Purpose

A chanter pastes the URL of a GOARCH Digital Chant Stand (DCS) service page and
gets one PDF for the whole service, in English, where every hymn is replaced by
its musical notation where available, and everything else (readings, litanies,
rubrics, prayers) is reproduced exactly as the DCS page shows it.

## 2. Scope

In scope:
- DCS service pages of the form `https://dcs.goarch.org/goa/dcs/h/s/YYYY/MM/DD/<service>/<lang>/index.html`
  where `<lang>` is `en` or `gr-en` (only the English column is used).
- English output only.
- A local desktop GUI and a backend usable without the GUI (CLI), so the
  pipeline can be tested and scripted.

Out of scope for v1:
- Greek output, other jurisdictions' DCS sites, DCS "books" (`/h/b/...`).
- Audio links (they are logged, never used).
- Editing or reordering the service.
- Caching downloaded notation between runs.

## 3. Inputs

| Input | Source | Validation |
|---|---|---|
| Service URL | GUI text field or CLI arg | Must match the URL pattern above. Anything else is rejected before any network call, with the reason shown. |
| Local notation PDFs | `hymn-sources/` at project root | Each file must open as a valid PDF. A file that matches a hymn but fails to open is an error for that hymn, logged, and resolution falls through to the next tier. |

## 4. Element classification

Every English cell (`td.rightCell`) of the service table is one of:

- **Hymn**: a `<p class="hymn">` or `<p class="heirmos">` (rule `hymns are hymn or heirmos rows`). Replaced by notation
  per section 5.
- **Media row**: a cell containing `div.media-group`. Not printed. Its notation
  links are attached to the hymn(s) it belongs to (see DESIGN.md §2.4).
- **Text**: everything else, including the Kontakion and Oikos (marked `reading` on DCS and read, not sung) (`reading`, `dialog`, `actor`, `dialogwithactor`,
  `designation`, `mode`, `verse`, `rubric`, `melody`, `greekmelody`, `mixed`,
  `chapverse`, `inaudible`, cover/credits classes, ...). Copied verbatim with the
  site's own styling.
- **Invisible scaffolding**: empty marker paragraphs (`bkmrk*`, `brc_*`,
  `erc_*`, `bmc_*`, `emc_*`). Skipped, counted in the log. (`break` paragraphs are
  copied like other text.)

Any paragraph class not in the known lists is copied as text and logged as a
WARNING (`unknown_class`) so new DCS markup is noticed, never silently
mishandled.

## 5. Hymn resolution priority

For each hymn, try these tiers in order (rule `try scores from hymn-sources, then byzantine,
then western, then text`). Stop at the first success. Without `then text`, a hymn no tier
covers is left out of the PDF and reported as `OMITTED`.

1. **LOCAL**: a file in `hymn-sources/` named
   `<first 5 words of hymn text> - Mode N.pdf` (rule `name hymn-sources files by the first
   5 words of the hymn`).
2. **DCS_BYZANTINE**: a Byzantine score linked from the hymn's media row on the
   DCS page, downloaded from `https://dcs.goarch.org/media/...`.
3. **DCS_WESTERN**: a Western score linked the same way.
4. **TEXT**: the hymn text, copied as-is, styled as on the site. The PDF has no
   marker for this (a `mark hymns printed as text for lack of a score` rule adds one); the log and report list each such hymn with the expected
   local file name.

When the page links several scores of the same kind (e.g. Dedes and
Theodoridis, or Magnificat C and F), the first one in page order is used.
The log lists the others. A personal preference goes in `hymn-sources/`, or in a
`prefer scores containing` rule in `preferences.txt` (§5.3), for every hymn or one hymn.

Every tier attempt is logged with its outcome (`hit`, `miss`, `error`) and
reason. A `miss` is normal (nothing there). An `error` (file exists but is
corrupt, HTTP 500, response is HTML not PDF, timeout) is a WARNING and is
surfaced in the GUI summary.

Note on "API": DCS has no notation API. Scores are static PDFs, and the page
itself lists exactly which ones exist for each hymn. Guessing URLs does not
work: probes for unlinked hymns (e.g. `.../oc/m3/d3/ma/b/kathisma32.pdf`) all
returned 404, and a Western score existing does not imply a Byzantine one at the
sibling `/b/` path. So tiers 2 and 3 only use links the page provides.

### 5.1 Local file name matching

- First 5 words come from the English hymn text after normalisation: drop the
  `[SAAS]`-style version tag, drop `*` (DCS line-break markers), drop
  punctuation, straighten curly quotes, collapse whitespace.
- Matching is case-insensitive and ignores punctuation in the file name too, so
  `When Gabriel had said to - Mode 1.pdf` matches
  `When Gabriel had said to you, “Rejoice!” ...`.
- Mode is written `Mode 1` to `Mode 8` (plagal modes map to 5 to 8: pl. 1 = 5,
  pl. 2 = 6, grave = 7, pl. 4 = 8). DCS already encodes this in the key
  `misc.ModeN`.
- The log records the exact expected file name for every hymn, hit or miss, so
  the user can drop in a file with the right name and re-run.
- Two files that match the same hymn is an error for that hymn (ambiguous); the
  tier fails with both names listed.
- Some hymns have no mode on the page (Trisagion, Cherubic Hymn, "Holy, holy,
  holy" in the Liturgy). For these the expected name is `<first 5 words> - Mode N.pdf`
  and a file with those first 5 words in any mode matches, as long as only one does
  (rule `let hymns with no mode use a hymn-sources file in any mode`).

### 5.2 Repeated hymns

A refrain repeated between verses (e.g. "Greater in honor..." six times in the
Magnificat) uses one score that already contains the verses and refrain. Rule: consecutive
hymns with the same DCS text key (library + topic, see DESIGN §2.2), separated only by `verse`/`designation`/`mode`
rows, form a **hymn group** (rule `score of any hymn includes its repeats and the verse or
designation or mode rows between them`). The group's notation is inserted once, at the first
occurrence; later members and the verses in between are not printed; the report lists
them in the group's `group_rows`. If the group resolves to TEXT, every member and
verse is printed as text. A repeat elsewhere in the service (the Apolytikion
near the end) is a new group and gets the notation again.

For "God is the Lord" and the Magnificat, whose scores include their psalm
verses, the verse rows directly before and after the hymn also join the group.
With a score they are not printed; as TEXT they print in place. This applies
only to these hymn keys (`score of ... includes verse rows around it` in `preferences.txt`).

The Lauds verses "Let everything that breathes" and "Praise Him, all you His angels"
share one score (`lauds01` and `lauds02` are the same file), so the second joins the
first's group (`score of ... includes next hymn` in `preferences.txt`). The silent Lauds and Vespers stichologia
(`psMA.lauds.stichologia.*`, `psVE.stichologia.*`, collapsed on the site) is not
printed (`leave out rows whose key contains` rules); the parse log line gives the count dropped.

A "Glory." / "Both now." / "Glory. Both now." heading is followed on DCS by the
full "Glory to the Father…" / "Both now and ever…" verse rows. Those verse rows
are not printed (`leave out verse rows ... right after` rule); the heading already says it. A doxology with no such heading
before it (Liturgy antiphons, Trisagion prayers) is printed. The parse log line
gives the count dropped.

Score pages watermarked "OLD VERSION" (superseded copies DCS appends to many Byzantine
scores) are skipped (rule `leave out score pages marked "OLD VERSION"`) and logged as
`marked_page`. A score with only such pages is a tier error (`marked_pages_only`) and the
next tier is tried.

### 5.3 Preferences (`preferences.txt`)

Every user decision is a rule in `preferences.txt` at the project root, not code. The
grammar is at the top of `preferences.py`. A rule file that does not parse fails the run
with the file and line number; a missing file is a WARNING and no rules apply. The
rules shipped today:

Divine Liturgy (`li`), user decision 2026-11-13. A `notate only` rule limits the tiers above
to these hymns. Every other hymn prints as text, with the reason `not_in_notate_only`.

- Every hymn whose key contains `Apolytikion` (including the Third Antiphon).
- Every hymn from the designation "Hymns after the Entrance" (`ti.HymnsAfterSmallEntrance`)
  up to the Trisagion: the Apolytikia, the saint's hymn and the Kontakion.
- The Cherubic Hymn. It always comes from `hymn-sources/cherubic-hymn - Mode 3.pdf`, and DCS
  scores are never tried (`uses only file`; plain `uses file` would fall back to DCS). That file holds both parts, so the second part ("Who is
  invisibly escorted...", after the Great Entrance) is not printed and is logged as
  `covered_by_group`. If the file is missing or unreadable, a WARNING is logged and
  both parts print as text.
- The parish Apolytikion (Transfiguration, "You were transfigured upon the mountain",
  Grave Mode) is inserted after the rubric "The Apolytikion of the parish church is sung."
  Its score is the Dedes Byzantine score on DCS (`me/m08/d06/ve/b/apolytikion1.pdf`).

Matins (`ma`): the Great Doxology links a DCS page listing several scores per mode; the
`prefers scores containing doxologymode` rule takes the one whose URL contains `doxologymode`.

## 6. Outputs

All written to `output/` (created if missing):

- `<date>_<Service>_<lang>.pdf`, e.g. `2026-10-24_Matins_en.pdf`.
- `<date>_<Service>_<lang>.log`: human-readable event log.
- `<date>_<Service>_<lang>.report.json`: one record per hymn (see DESIGN.md §5).

Date and service code come from the URL path. Service codes map to names
(`ma` Matins, `ve` Vespers, `li` Divine Liturgy, others listed in DESIGN.md);
an unmapped code is used raw and logged as a WARNING. An existing file with the
same name is overwritten; the log records that it did.

Text and notation share one page flow (US Letter):

- Score pages are never split or reordered. Their blank outer margins are
  trimmed, and blank bands taller than 0.75in inside a page are shortened to
  0.25in, so a short score shares a page with the text around it.
- Introductory rows (actor, designation, mode, melody, rubric, verse, the
  ...) never end a page: they move with what follows.
- Page margins are 0.5in. A score is printed at its original size where it
  fits; it is shrunk only to fit the text column, to fill a gap of more than
  25% of the page before it, or to fit on one page with the headings kept above
  it. It is never printed below 90% of its original size, so neume sizes stay
  close across hymns (user decision 2026-10-23, rule `shrink scores to no less than 90% of their size`).
- A score that fills a page even at 90% may run up to 30pt into the bottom
  page margin so the headings kept with it fit on its page (rule `let scores run up to 30pt ...`, user decision
  2026-10-23). If even that is not enough, the heading ends the previous page
  and a `heading_at_page_end` WARNING is logged.
- Any page (except the last) more than 25% empty is logged with its
  cause. Before a score page too tall for the gap even at 90% it is accepted
  (INFO `unavoidable_gap`, user decision 2026-10-23, rule `accept gaps before scores too tall
  to fit`); any other cause is a
  WARNING `large_gap`. A heading that still ends a page is a WARNING
  `heading_at_page_end`.

## 7. GUI

One window, three areas:

- **URL bar**: text field, Generate button. The button is disabled while a run
  is in progress.
- **Log panel**: streams log lines live. WARNING and ERROR lines are coloured.
  After a run, a summary line shows counts per tier and number of warnings.
- **PDF panel**: shows the generated PDF when the run finishes. Buttons to open
  the output folder and the log file.

A failed run shows the error in the log panel and a dialog. The PDF panel keeps
showing the previous result, labelled as stale.

## 8. Failure policy

Silent failure is a defect. Concretely:

- No bare `except:`; no `except Exception: pass`. Every caught exception is
  either re-raised as a typed error or logged with its traceback and turned
  into an explicit fallback whose reason is recorded.
- **Fatal** (run aborts, no PDF written): bad URL, page fetch fails, page has no
  `table#biTable`, no English cells found, zero hymns found, PDF assembly fails.
- **Per-hymn** (run continues): any tier error. The hymn falls to the next tier
  and the cause is recorded.
- Every run ends with a summary. A run with warnings is reported as
  "completed with N warnings", never as plain success.
- Any PDF that goes into the output is opened and parsed first (local and
  downloaded alike). A download whose bytes don't start with `%PDF` is an error
  even if the server said HTTP 200.

## 9. Acceptance criteria (against the saved fixture)

- 29 English hymn paragraphs detected (27 `hymn` + 2 `heirmos`), forming 24 hymn groups.
- 7 media rows detected and attached as in DESIGN.md §2.5.
- With an empty `hymn-sources/` and network on: "God is the Lord" and "When
  Gabriel had said..." resolve DCS_BYZANTINE; the Magnificat group resolves
  DCS_BYZANTINE; the Apolytikion (twice), the Exaposteilarion and its
  Theotokion resolve DCS_WESTERN; all others resolve TEXT.
- With network off: no crash; every DCS tier logs `error` with the network
  cause; output PDF still produced, with all hymns as TEXT, and the run is
  reported with warnings.
- Placing `hymn-sources/God is the Lord and - Mode 1.pdf` makes that hymn
  resolve LOCAL.

## 10. Decisions (2026-10-23)

1. Kontakion and Oikos before the Synaxarion are read: text, not hymns.
2. Multiple scores of one kind: take the first link in page order (what applies when no
   `prefer scores containing` rule matches).
3. The Magnificat score contains verses and refrain; the group rule in §5.2
   covers it with no special case.
4. TEXT-resolved hymns are listed in the log and report only, not marked in the PDF
   (changed from on-page flags, same day). `preferences.txt` leaves out the
   `mark hymns printed as text for lack of a score` rule.
