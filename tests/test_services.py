"""Regression checks on Vespers and Liturgy pages (different markup from Matins)."""
import logging

from conftest import FIXTURES, make_pdf, project_segments, project_parse
from service_notation_generator.models import HymnGroup
from service_notation_generator.parse import parse_service
from service_notation_generator.sources.local import LocalSources


def groups(name):
    service = name.split("_")[1]
    segs = project_segments(project_parse((FIXTURES / name).read_text(encoding="utf-8"), service), service)
    return {g.first.row: g for g in segs if isinstance(g, HymnGroup)}


def test_vespers(caplog):
    caplog.set_level(logging.INFO)
    g = groups("2026-10-24_ve_gr-en.html")
    assert len(g) == 24
    assert sum(bool(x.first.media) for x in g.values()) == 19
    # "Sticheron 1." designations must not reset the mode of the resurrection stichera
    assert all(g[r].first.mode == 4 for r in (143, 147, 151, 155, 159, 163, 186))
    assert "WARNING" not in caplog.text
    assert caplog.text.count("unused_media") == 2  # litany Kyrie, stichologia
    assert "28 rows left out by key" in caplog.text


def test_liturgy(caplog):
    caplog.set_level(logging.INFO)
    g = groups("2026-10-25_li_gr-en.html")
    assert len(g) == 34
    assert g[133].first.media  # placeholder media above verse 1 of Antiphon 2
    assert g[165].first.media  # media row with no key at all
    assert len(g[105].hymns) == 4 and len(g[133].hymns) == 3  # antiphon refrains grouped
    # fixed hymns have no mode on the page; must not inherit the prokeimenon's
    assert all(g[r].first.mode is None for r in (232, 317, 421, 466))
    assert g[204].first.mode == 4
    assert "WARNING" not in caplog.text
    assert caplog.text.count("unused_media") == 5


def test_local_any_mode(tmp_path):
    (tmp_path / "Let us who mystically represent - Mode 8.pdf").write_bytes(make_pdf())
    assert LocalSources(tmp_path).find("Let us who mystically represent the Cherubim", None) is None
    src = LocalSources(tmp_path, any_mode=True)
    assert src.find("Let us who mystically represent the Cherubim", None)
    assert src.find("Let us who mystically represent the Cherubim", 4) is None
