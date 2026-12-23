import pytest

from conftest import FIXTURES, project_segments, project_parse
from service_notation_generator.errors import InvalidUrlError, PageStructureError
from service_notation_generator.models import Hymn, HymnGroup, Media
from service_notation_generator.parse import parse_service
from service_notation_generator.urlinfo import parse_url


@pytest.mark.parametrize("name", ["2026-10-24_ma_gr-en.html", "2026-10-24_ma_en.html"])
def test_fixture_counts(name):
    els = parse_service((FIXTURES / name).read_text(encoding="utf-8"))
    assert sum(isinstance(e, Hymn) for e in els) == 29
    assert sum(isinstance(e, Media) for e in els) == 7
    groups = [s for s in project_segments(els) if isinstance(s, HymnGroup)]
    assert len(groups) == 24
    assert sum(bool(g.first.media) for g in groups) == 7
    magnificat = next(g for g in groups if g.first.key == "he.h.m6|heHE.TinTimioteran.text")
    assert len(magnificat.hymns) == 6 and magnificat.first.mode == 8
    # verses belong to these scores: absorbed so they are not printed beside them
    assert [i.row for i in magnificat.items if not isinstance(i, Hymn)] == [156, 158, 160, 162, 164, 166]
    gitl = next(g for g in groups if g.first.key == "liturgical.verses|psMA.beginning.v1.text")
    assert [i.row for i in gitl.items] == [49, 50, 51, 52]
    # same topic key, different Octoechos day: must stay separate hymns
    assert [len(g.hymns) for g in groups if g.first.key.endswith("ocMA.Kathisma32.text")] == [1, 1, 1, 1]


def test_english_text_and_mode(fixture_html):
    els = parse_service(fixture_html)
    h = next(e for e in els if isinstance(e, Hymn))
    assert h.text.startswith("Non id qui Esse") and "SAAS" not in h.text
    assert h.mode == 1
    links = h.media if h.media else None
    assert links is None  # media is attached by build_segments, not parse
    project_segments(els)
    assert h.media[0].url == "https://dcs.goarch.org/media/m/dedes/en/oc/m1/d1/ma/b/godisthelord.pdf"


def test_no_table():
    with pytest.raises(PageStructureError):
        parse_service("<html><body>nothing</body></html>")


def test_unknown_class_warns(caplog):
    html = ("<table id='biTable'><tr><td class='rightCell'><p class='weird'>"
            "<span class='kvp' data-key='x_en_US_y|a.text'>Hi</span></p></td></tr>"
            "<tr><td class='rightCell'><p class='hymn'>"
            "<span class='kvp' data-key='x_en_US_y|b.text'>Sing</span></p></td></tr></table>")
    parse_service(html)
    assert "unknown_class" in caplog.text


def test_url():
    s = parse_url("https://dcs.goarch.org/goa/dcs/h/s/2026/10/24/ma/gr-en/index.html")
    assert s.stem() == "2026-10-24_Matins_en"
    for bad in ["https://example.com", "https://dcs.goarch.org/goa/dcs/h/s/2026/13/40/ma/en/index.html"]:
        with pytest.raises(InvalidUrlError):
            parse_url(bad)


def test_media_alias_key_attaches_to_hymn_below():
    # 2026-11-14 Matins: score row key is an '.MM.' alias of the hymn key
    html = ("<table id='biTable'><tr><td class='rightCell'>"
            "<span class='kvp' data-key='me.m11.d14_en_US_dedes|meVE.MM.GeneralApolytikion1.text'>"
            "<div class='media-group'><a href='#' data-jqm-dropdown='#dd1' title='To view a Western score, click here.'></a>"
            "<div id='dd1'><ul><li><a href='js/viewer/web/viewer.html?file=/media/m/dedes/en/me/m11/d14/ve/w/generalapolytikion1.pdf'>"
            "</a></li></ul></div></div></span></td></tr>"
            "<tr><td class='rightCell'><p class='hymn'>"
            "<span class='kvp' data-key='me.m11.d14_en_US_dedes|meVE.Apolytikion1.text'>O holy Apostle Philip</span></p></td></tr></table>")
    [g] = project_segments(parse_service(html))
    assert [l.kind for l in g.first.media] == ["western"]


def test_doxology_absorbs_reading_rows():
    # 2026-11-14 Matins: only the intro is a hymn row; the score covers the reading rows after it
    def row(cls, key, text):
        return (f"<tr><td class='rightCell'><p class='{cls}'>"
                f"<span class='kvp' data-key='ho.ho03_en_US_dedes|{key}'>{text}</span></p></td></tr>")
    html = ("<table id='biTable'>" + row("hymn", "hoMA.DoxologyGreatIntro.text", "Glory be to You")
            + row("reading", "hoMA.DoxologyVerse02.text", "We praise You")
            + row("reading", "hoMA.DoxologyVerse03.text", "Lord King")
            + row("designation", "x.title", "Apolytikion") + "</table>")
    segs = project_segments(parse_service(html))
    assert [len(s.items) if isinstance(s, HymnGroup) else s.cls for s in segs] == [3, "designation"]


def test_lauds_verses_share_score_and_stichologia_dropped():
    # 2026-11-14 Matins: the lauds01 score already holds verse 2; the silent stichologia is not printed
    def row(cls, key, text):
        return (f"<tr><td class='rightCell'><p class='{cls}'>"
                f"<span class='kvp' data-key='liturgical.verses_en_US_saas|{key}'>{text}</span></p></td></tr>")
    html = ("<table id='biTable'>" + row("hymn", "psMA.lauds.v1.text", "Let everything that breathes")
            + row("hymn", "psMA.lauds.v2.text", "Praise Him, all you His angels")
            + row("inaudible", "psMA.lauds.stichologia.v32.text", "Praise Him, sun and moon")
            + row("designation", "x.title", "Stichera") + "</table>")
    segs = project_segments(project_parse(html))
    assert [len(s.hymns) if isinstance(s, HymnGroup) else s.cls for s in segs] == [2, "designation"]


def test_doxology_after_heading_dropped():
    # 2026-12-19 Matins: "Glory. Both now." then the full verses; the Liturgy antiphon doxology stays
    def row(cls, key, text):
        return (f"<tr><td class='rightCell'><p class='{cls}'>"
                f"<span class='kvp' data-key='x_en_US_goa|{key}'>{text}</span></p></td></tr>")
    html = ("<table id='biTable'>" + row("mixed", "ti.GloryBothNow", "Glory. Both now.")
            + row("verse", "pr.GloryToTheFather.text", "Glory to the Father")
            + row("verse", "pr.BothNowAndEver.text", "Both now and ever")
            + row("hymn", "ocVE.ApolTheotokionVM.text", "Virgin Theotokos")
            + row("verse", "pr.GloryToTheFather.text", "Glory to the Father")
            + "</table>")
    els = project_parse(html)
    assert [e.cls for e in els] == ["mixed", "hymn", "verse"]
