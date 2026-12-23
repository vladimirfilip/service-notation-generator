# Service Notation Generator

A configurable notation generator for Eastern Orthodox chanters who chant the
Greek Orthodox Archdiocese of America (GOARCH) service order in English.

Give it the URL of a service on the GOARCH [Digital Chant Stand](https://dcs.goarch.org)
(Vespers, Matins or Divine Liturgy for a given day). It returns one PDF of the whole
service in English: readings, litanies and rubrics as DCS prints them, and each hymn
replaced by its score. Scores come from DCS (Byzantine or Western notation) or from
your own PDFs, in the order you choose. Which hymns get notation, which rows are left
out and how scores are laid out are rules in `preferences.txt`.

## Install

Needs Python 3.10 to 3.15 and the Pango library (used by WeasyPrint to make the PDF).
The installers set up both, then install the Python packages into `.venv`.

**Linux** (apt, dnf or pacman; asks for sudo):

    ./install.sh

**macOS** (needs [Homebrew](https://brew.sh)):

    ./install.sh

**Windows** (needs winget, included in Windows 10 and 11; installs Python 3.12 and MSYS2):

    powershell -ExecutionPolicy Bypass -File install.ps1

## Run

| | Linux / macOS | Windows |
|---|---|---|
| Desktop app | `./run.sh` | `run.bat` |
| Command line | `./run.sh <DCS URL>` | `run.bat <DCS URL>` |

A DCS URL looks like `https://dcs.goarch.org/goa/dcs/h/s/2026/10/24/ma/en/index.html`
(`en` or `gr-en`). Output goes to `output/<date>_<Service>_en.pdf`, with a `.log` and a
`.report.json` next to it. Command-line options: `./run.sh --help`.

In the desktop app, choose the hymn sources folder and the preferences file under the URL
(the app remembers them). The "Preferences used" tab shows the rules the last PDF was
generated with.

## Your own scores

Put PDFs in a `hymn-sources/` folder in the project, or choose another folder (in the app, or
`--sources <folder>` on the command line). Name them
`<first 5 words of the hymn> - Mode N.pdf`. Punctuation and case don't matter. For every
hymn printed as text, the log and report give the exact file name it looked for.

## Preferences

`preferences.txt` holds every choice about what goes into the PDF: which rows are hymns,
where scores come from and in what order, which Liturgy hymns get notation, the Cherubic
Hymn file, the parish Apolytikion, which Doxology score, and which rows are left out. The
grammar is at the top of `service_notation_generator/preferences.py`. Use another file
with `--prefs`.

## Development

    .venv/bin/python -m pytest    # no network needed

Design notes: `docs/SPEC.md`, `docs/DESIGN.md`.

## Copyright and license

The code is under the MIT license (`LICENSE`): anyone may use, change and share it, and it
comes with no warranty or liability.

This repository holds no liturgical texts or scores. The program downloads them from DCS
when you run it, and they stay the property of their copyright holders, so the PDFs it makes
are for your own use at the chant stand. The test pages in `tests/fixtures/` keep DCS markup
with the text replaced by placeholder words (see `tests/fixtures/README.md`).

Dependencies have their own licenses. PyMuPDF is AGPL-3.0: if you distribute this program
bundled with PyMuPDF, the AGPL applies to that bundle. PySide6 is LGPL-3.0.
