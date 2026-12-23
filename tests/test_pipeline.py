import json

import pymupdf

from conftest import FIXTURES, GR_EN_URL, FakeFetcher, make_pdf
from service_notation_generator.errors import FetchError
from service_notation_generator.pipeline import ROOT, run

BYZ_GITL = "https://dcs.goarch.org/media/m/dedes/en/oc/m1/d1/ma/b/godisthelord.pdf"


def _run(tmp_path, fetcher, sources=None):
    sources = sources or tmp_path / "hymn-sources"
    sources.mkdir(exist_ok=True)
    return run(GR_EN_URL, tmp_path / "out", sources, fetcher=fetcher)


def test_all_scores_available(tmp_path):
    s = _run(tmp_path, FakeFetcher(default_score=make_pdf(2)))
    assert s.status != "failed"
    assert all("large_gap" in w for w in s.warnings), s.warnings  # pagination-dependent, nothing else
    assert not any("heading_at_page_end" in w for w in s.warnings)
    assert {k: v for k, v in s.counts.items() if k != "warnings"} == {
        "LOCAL": 0, "DCS_BYZANTINE": 3, "DCS_WESTERN": 4, "TEXT": 17, "OMITTED": 0}
    assert s.pdf_path.endswith("2026-10-24_Matins_en.pdf")
    assert len(pymupdf.open(s.pdf_path).get_toc()) == 7  # one bookmark per score
    report = json.loads(open(s.report_path).read())
    assert len(report["hymns"]) == 24


def test_network_down_falls_back_to_text(tmp_path):
    s = _run(tmp_path, FakeFetcher(default_score=FetchError("x", "network_error", "down")))
    assert s.status == "completed_with_warnings"
    assert s.counts["TEXT"] == 24 and s.pdf_path


def test_html_instead_of_pdf_falls_through_to_western(tmp_path):
    f = FakeFetcher(scores={BYZ_GITL: b"<html>oops</html>"}, default_score=make_pdf())
    s = _run(tmp_path, f)
    report = json.loads(open(s.report_path).read())
    gitl = report["hymns"][0]
    assert gitl["chosen"] == "DCS_WESTERN"
    assert [(a["tier"], a["outcome"], a["reason"]) for a in gitl["attempts"][:2]] == [
        ("LOCAL", "miss", "no_file"), ("DCS_BYZANTINE", "error", "not_a_pdf")]
    assert s.status == "completed_with_warnings"


def test_local_wins(tmp_path):
    src = tmp_path / "hymn-sources"
    src.mkdir()
    (src / "Non id qui Esse sed - Mode 1.pdf").write_bytes(make_pdf())
    f = FakeFetcher(default_score=make_pdf())
    s = _run(tmp_path, f, src)
    assert s.counts["LOCAL"] == 1
    assert BYZ_GITL not in f.requested


def test_bad_url_fails_without_files(tmp_path):
    s = run("https://example.com/x", tmp_path / "out", tmp_path, fetcher=FakeFetcher())
    assert s.status == "failed" and "InvalidUrlError" in s.error
    assert not (tmp_path / "out").exists()


def test_broken_page_fails_with_log(tmp_path):
    f = FakeFetcher()
    f.page = "<html></html>"
    s = _run(tmp_path, f)
    assert s.status == "failed" and "PageStructureError" in s.error
    assert s.pdf_path is None
    assert "biTable" in open(s.log_path).read()


LI_URL = "https://dcs.goarch.org/goa/dcs/h/s/2026/11/14/li/gr-en/index.html"


def _liturgy(tmp_path, cherubic: bool):
    sources = tmp_path / "hymn-sources"
    sources.mkdir()
    if cherubic:
        (sources / "cherubic-hymn - Mode 3.pdf").write_bytes(make_pdf(3))
    # The project file plus a parish Apolytikion, which it only has as a commented-out example.
    prefs = tmp_path / "preferences.txt"
    prefs.write_text((ROOT / "preferences.txt").read_text(encoding="utf-8") +
                     'in li: after rubric ru.LocalChurchApolytikionSung insert hymn "parish Apolytikion"'
                     ' in mode 7 with byzantine score https://dcs.goarch.org/media/x.pdf and text "Lorem ipsum"\n',
                     encoding="utf-8")
    f = FakeFetcher(default_score=make_pdf(), page=FIXTURES / "2026-11-14_li_gr-en.html")
    s = run(LI_URL, tmp_path / "out", sources, fetcher=f, prefs_path=prefs)
    return s, json.loads(open(s.report_path).read())["hymns"], f


def test_liturgy_expands_only_apolytikia_kontakion_cherubic(tmp_path):
    s, hymns, f = _liturgy(tmp_path, cherubic=True)
    scored = {h["row"]: h["chosen"] for h in hymns if h["chosen"] != "TEXT"}
    # Apolytikion (Antiphon 3 and after Entrance), parish Apolytikion, Kontakion, Cherubic Hymn
    assert scored == {163: "DCS_WESTERN", 192: "DCS_WESTERN", 197: "DCS_BYZANTINE",
                      208: "DCS_WESTERN", 310: "LOCAL"}
    assert next(h for h in hymns if h["row"] == 197)["mode"] == 7
    assert 322 not in {h["row"] for h in hymns}  # second half is in the Cherubic Hymn file
    assert all(h["attempts"][0]["reason"] == "not_in_notate_only"
               for h in hymns if h["row"] not in scored)
    assert not any("cherubicmode" in u for u in f.requested)  # DCS Cherubic scores never used
    assert all("large_gap" in w for w in s.warnings), s.warnings


def test_liturgy_cherubic_missing_is_warned(tmp_path):
    s, hymns, _ = _liturgy(tmp_path, cherubic=False)
    rows = {h["row"]: h for h in hymns}
    assert rows[310]["chosen"] == rows[322]["chosen"] == "TEXT"
    assert rows[310]["attempts"][0]["reason"] == "unreadable_local"
    assert any("row=310" in w for w in s.warnings)


def test_liturgy_antiphon3_apolytikion_by_designation(tmp_path):
    # Antiphon 3 Apolytikion for the Saint: key heGA.KaiTroponMetochos.text1 has no "Apolytikion",
    # only the designation above it does.
    sources = tmp_path / "hymn-sources"
    sources.mkdir()
    (sources / "Pariatur s officia amet qui - Mode 4.pdf").write_bytes(make_pdf())
    f = FakeFetcher(default_score=make_pdf(), page=FIXTURES / "2026-12-19_li_gr-en.html")
    s = run("https://dcs.goarch.org/goa/dcs/h/s/2026/12/19/li/gr-en/index.html",
            tmp_path / "out", sources, fetcher=f)
    rows = {h["row"]: h["chosen"] for h in json.loads(open(s.report_path).read())["hymns"]}
    assert rows[162] == rows[197] == "LOCAL"
    assert rows[188] == "TEXT"  # Entrance Hymn: designation is not an Apolytikion
