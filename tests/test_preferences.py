"""The preferences language (parse) and how its rules change a run (integration)."""
import json
import logging
import subprocess
import sys

import pymupdf
import pytest

from conftest import FIXTURES, FakeFetcher, make_pdf
from service_notation_generator.group import build_segments
from service_notation_generator.models import Hymn, HymnGroup, MediaLink, TextElement
from service_notation_generator.parse import parse_service
from service_notation_generator.pipeline import ROOT, run
from service_notation_generator.preferences import (Insert, Prefs, PreferencesError, insert_hymns,
                                                    load, parse, resolve_all)
from service_notation_generator.sources.dcs import pick_from_index
from service_notation_generator.sources.local import LocalSources

CHERUBIC = "eu.lichrysbasil|euLI.Key1102.text"
DOXOLOGY = "ho.ho03|hoMA.DoxologyGreatIntro.text"


# ---------- the shipped preferences.txt ----------

def test_project_file():
    rules = load(ROOT / "preferences.txt")
    li, ma, ve = (rules.for_service(s) for s in ("li", "ma", "ve"))
    assert li.notate_only == [("key", "Apolytikion"), ("titled", "ti.Apolytikion"),
                              ("section", "ti.HymnsAfterSmallEntrance", "hoLI.Trisagios")]
    assert li.use_file == {CHERUBIC: ("cherubic-hymn - Mode 3.pdf", True)}
    assert li.includes_later == {"eu.lichrysbasil|euLI.Key1123.text": CHERUBIC}
    assert not li.inserts  # the parish Apolytikion rule is a commented-out example
    assert ma.prefer == {DOXOLOGY: "doxologymode"} and not li.prefer
    for p in (li, ma, ve):  # what scores contain applies to every service
        assert p.includes_rows == {"liturgical.verses|psMA.beginning.v1.text": "verse",
                                   "he.h.m6|heHE.TinTimioteran.text": "verse", DOXOLOGY: "reading"}
        assert p.includes_next == {"liturgical.verses|psMA.lauds.v2.text": "liturgical.verses|psMA.lauds.v1.text"}
        assert p.leave_out_keys == ["|psMA.lauds.stichologia.", "|psVE.stichologia."]
        assert p.leave_out_after == [("verse", {"pr.GloryToTheFather.text", "pr.BothNowAndEver.text"},
                                      {"ti.Glory", "ti.BothNow", "ti.GloryBothNow"})]
        assert (p.min_size, p.max_hang, p.accept_tall_gaps) == (0.9, 30, True)
        assert p.hymn_classes == {"hymn", "heirmos"}
        assert p.tiers == ("LOCAL", "DCS_BYZANTINE", "DCS_WESTERN", "TEXT")
        assert p.skip_marks == ["OLD VERSION"] and p.group_repeats
        assert p.between_classes == {"verse", "designation", "mode"}
        assert (p.n_words, p.any_mode, p.mark_text, p.prefer_all) == (5, True, False, None)
    assert ve == Prefs(includes_rows=ve.includes_rows, includes_next=ve.includes_next,
                       leave_out_keys=ve.leave_out_keys, leave_out_after=ve.leave_out_after,
                       min_size=0.9, max_hang=30, accept_tall_gaps=True,
                       skip_marks=["OLD VERSION"], group_repeats=True, any_mode=True)


def test_missing_file_warns(tmp_path, caplog):
    assert load(tmp_path / "nope.txt").for_service("li") == Prefs()
    assert "preferences_missing" in caplog.text


# ---------- each statement ----------

@pytest.mark.parametrize("rule,expected", [
    ("notate only hymns whose key contains Apolytikion", {"notate_only": [("key", "Apolytikion")]}),
    ("notate only hymns titled ti.Apolytikion", {"notate_only": [("titled", "ti.Apolytikion")]}),
    ("notate only hymns from ti.A until hoLI.B", {"notate_only": [("section", "ti.A", "hoLI.B")]}),
    ("hymn a|b uses file \"x - Mode 3.pdf\"", {"use_file": {"a|b": ("x - Mode 3.pdf", False)}}),
    ("hymn a|b uses only file x.pdf", {"use_file": {"a|b": ("x.pdf", True)}}),
    ("prefer scores containing dedes", {"prefer_all": "dedes"}),
    ("name hymn-sources files by the first 3 words of the hymn", {"n_words": 3}),
    ("let hymns with no mode use a hymn-sources file in any mode", {"any_mode": True}),
    ("mark hymns printed as text for lack of a score", {"mark_text": True}),
    ("try scores from byzantine then text", {"tiers": ("DCS_BYZANTINE", "TEXT")}),
    ("hymn a|b prefers scores containing dedes", {"prefer": {"a|b": "dedes"}}),
    ("score of a|b includes verse rows around it", {"includes_rows": {"a|b": "verse"}}),
    ("score of a|b includes reading rows around it", {"includes_rows": {"a|b": "reading"}}),
    ("score of a|b includes next hymn c|d", {"includes_next": {"c|d": "a|b"}}),
    ("score of a|b includes later hymn c|d", {"includes_later": {"c|d": "a|b"}}),
    ("after rubric ru.X insert hymn p|A in mode 3 with western score http://u and text Hi \"there you\"",
     {"inserts": [Insert("ru.X", "p|A", 3, "western", "http://u", "Hi there you")]}),
    ("leave out rows whose key contains |psVE.stichologia.", {"leave_out_keys": ["|psVE.stichologia."]}),
    ("leave out verse rows pr.A or pr.B right after ti.G or ti.BN",
     {"leave_out_after": [("verse", frozenset({"pr.A", "pr.B"}), frozenset({"ti.G", "ti.BN"}))]}),
    ("leave out reading rows r.A right after ti.G", {"leave_out_after": [("reading", {"r.A"}, {"ti.G"})]}),
    ("shrink scores to no less than 90% of their size", {"min_size": 0.9}),
    ("shrink scores to no less than 100% of their size", {"min_size": 1.0}),
    ("let scores run up to 30pt into the bottom margin to keep their headings", {"max_hang": 30}),
    ("let scores run up to 0pt into the bottom margin to keep their headings", {"max_hang": 0}),
    ("accept gaps before scores too tall to fit", {"accept_tall_gaps": True}),
    ("hymns are hymn rows", {"hymn_classes": {"hymn"}}),
    ("hymns are hymn or heirmos or reading rows", {"hymn_classes": {"hymn", "heirmos", "reading"}}),
    ("try scores from western", {"tiers": ("DCS_WESTERN",)}),
    ("try scores from byzantine, then hymn-sources then western",
     {"tiers": ("DCS_BYZANTINE", "LOCAL", "DCS_WESTERN")}),
    ('leave out score pages marked "OLD VERSION"', {"skip_marks": ["OLD VERSION"]}),
    ("score of any hymn includes its repeats and the verse or mode rows between them",
     {"group_repeats": True, "between_classes": frozenset({"verse", "mode"})}),
])
def test_statement(rule, expected):
    assert parse(rule).for_service("ma") == Prefs(**expected)


def test_notate_only_rules_add_up():
    p = parse("notate only hymns titled t.A\nin ma: notate only hymns whose key contains K or hymns titled t.B")
    assert p.for_service("ma").notate_only == [("titled", "t.A"), ("key", "K"), ("titled", "t.B")]
    assert p.for_service("li").notate_only == [("titled", "t.A")]


@pytest.mark.parametrize("scope,hit,miss", [
    ("", ["li", "ma", "xx"], []),
    ("in li: ", ["li"], ["ma"]),
    ("in ma, ve: ", ["ma", "ve"], ["li"]),
    ("in ma,ve: ", ["ma", "ve"], ["li"]),
    ("in li : ", ["li"], ["ma"]),
])
def test_scope(scope, hit, miss):
    rules = parse(scope + "hymn a|b prefers scores containing x")
    assert all(rules.for_service(s).prefer for s in hit)
    assert not any(rules.for_service(s).prefer for s in miss)


def test_define_names_a_key():
    p = parse('define "Cherubic Hymn" as e|K1\n'
              'define Part2 as e|K2\n'
              'define Part2 as e|K2\n'  # same again is harmless
              'score of "Cherubic Hymn" includes later hymn Part2\n'
              'hymn e|K1 uses file c.pdf').for_service("li")
    assert p.includes_later == {"e|K2": "e|K1"} and p.use_file == {"e|K1": ("c.pdf", False)}


def test_continuation_comments_and_quotes():
    p = parse("""
# a comment
in li: after rubric "ru.X"   # trailing comment
    insert hymn p|A
    # a comment between continued lines
    in mode 7 with byzantine score "http://u#frag"
    and text "one # two" three
hymn a|b prefers scores containing x
""").for_service("li")
    assert p.inserts == [Insert("ru.X", "p|A", 7, "byzantine", "http://u#frag", "one # two three")]
    assert p.prefer == {"a|b": "x"}


@pytest.mark.parametrize("text,msg", [
    ("sing loudly", ':1: expected "define" or "hymns" or "try" or "prefer" or "name" or "notate"'),
    ("leave out stuff", 'expected "rows", "score" or a row class such as verse or reading, got \'stuff\''),
    ("leave out score pages", 'expected "marked" at end of rule'),
    ("hymns are hymn", 'expected "rows" at end of rule'),
    ("hymns are hymn and heirmos rows", 'expected "rows", got \'and\''),
    ("try scores from dcs", "expected a source (hymn-sources, byzantine, western, text), got 'dcs'"),
    ("try scores from text then western", "text always succeeds, so it must come last"),
    ("prefer dedes", 'expected "scores", got \'dedes\''),
    ("name hymn-sources files by the first five words of the hymn", "from 1 to 20 written like 20, got 'five'"),
    ("name hymn-sources files by the first 0 words of the hymn", "got '0'"),
    ("let hymns with no mode use any file", 'expected "a", got \'any\''),
    ("mark hymns printed as text", 'expected "for" at end of rule'),
    ("hymn a|b uses only x.pdf", 'expected "file", got \'x.pdf\''),
    ("score of any hymn includes its repeats and the verses rows between them",
     "allowed between repeats, e.g. verse or designation, got 'verses'"),
    ("try scores from byzantine, western", 'expected "then", got \'western\''),
    ("try scores from western then western", "a source is listed twice"),
    ("try scores", 'expected "from" at end of rule'),
    ("score of any hymn includes its repeats", 'expected "and" at end of rule'),
    ("score of any hymn includes its repeats and the rows between them", "e.g. verse or designation, got 'rows'"),
    ("leave out rows whose key has x", 'expected "contains", got \'has\''),
    ("leave out verse rows pr.A right before ti.G", 'expected "after", got \'before\''),
    ("leave out verse rows pr.A after ti.G", 'expected "right", got \'after\''),
    ("leave out verse rows pr.A right after", "expected a value at end of rule"),
    ("shrink scores to no less than 90 of their size", "from 50 to 100 written like 100%, got '90'"),
    ("shrink scores to no less than 40% of their size", "got '40%'"),
    ("shrink scores to no less than 101% of their size", "got '101%'"),
    ("shrink scores to no less than 90% of the page", 'expected "their", got \'the\''),
    ("let scores run up to 31pt into the bottom margin to keep their headings", "from 0 to 30 written like 30pt, got '31pt'"),
    ("let scores run up to 10 into the bottom margin to keep their headings", "got '10'"),
    ("let scores run up to 10pt into the margin to keep their headings", 'expected "bottom", got \'margin\''),
    ("accept gaps", 'expected "before" at end of rule'),
    ("accept gaps before scores too tall to fit please", "unexpected 'please'"),
    ("\n\nhymn a|b sings", ':3: expected "uses" or "prefers", got \'sings\''),
    ("notate only hymns whose key contains", "expected a value at end of rule"),
    ("notate only hymns titled a and hymns titled b", 'expected "or", got \'and\''),
    ("notate only songs titled a", 'expected "hymns", got \'songs\''),
    ("notate only hymns from a to b", 'expected "until", got \'to\''),
    ("  hymn a|b prefers scores containing x", "indented line continues no rule"),
    ('hymn a|b uses file "x', "No closing quotation"),
    ("hymn a|b uses file ../x.pdf", "not a path"),
    ("hymn Cherubic uses file x.pdf", "'Cherubic' is neither a defined name nor a key"),
    ("hymn a|b prefers x", 'expected "scores", got \'x\''),
    ("hymn a|b prefers scores containing x y", "unexpected 'y' after a complete rule"),
    ("score of a|b includes verses rows around it", "row class such as verse or reading, got 'verses'"),
    ("score of a|b includes verse rows", 'expected "around" at end of rule'),
    ("score of a|b includes next c|d", 'expected "hymn", got \'c|d\''),
    ("after rubric r insert hymn k|x in mode 9 with byzantine score u and text t", "mode must be 1 to 8, got '9'"),
    ("after rubric r insert hymn k|x in mode 7 with neumes score u and text t", 'expected "byzantine" or "western"'),
    ("after rubric r insert hymn k|x in mode 7 with western score u and text", "expected text at end of rule"),
    ("in li hymn a|b prefers scores containing x", "'in' needs ':' after the service codes"),
    ("in Li: hymn a|b prefers scores containing x", "bad service codes 'Li:'"),
    ("in : hymn a|b prefers scores containing x", "bad service codes ':'"),
    ("define X as notakey", "expected a key like library|topic, got 'notakey'"),
    ("in li: define X as a|b", "define applies to the whole file"),
    ("define X as a|b\ndefine X as c|d", ":2: 'X' is already defined as a|b"),
    ("hymn X prefers scores containing y\ndefine X as a|b", ":1: 'X' is neither a defined name"),
])
def test_errors_name_file_and_line(text, msg):
    with pytest.raises(PreferencesError) as e:
        parse(text, "prefs.txt")
    assert str(e.value).startswith("prefs.txt:") and msg in str(e.value), str(e.value)


# ---------- applying the rules ----------

def _text(row, cls, topic):
    return TextElement(row, cls, f'<p class="{cls}"><span class="kvp" data-key="x_en_US_y|{topic}">t</span></p>')


def _group(row, key, media=()):
    return HymnGroup([Hymn(row, "hymn", key, "Lorem ipsum dolor sit amet", "<p class='hymn'>x</p>",
                           1, None, list(media))])


def _resolve(segments, prefs, tmp_path, fetcher=None):
    items = resolve_all(segments, prefs, LocalSources(tmp_path), fetcher or FakeFetcher())
    return {i.group.first.row: i for i in items if hasattr(i, "group")}


def _notated(r):
    return r.attempts[0].reason != "not_in_notate_only"


def test_insert_hymns():
    ins = Insert("ru.X", "p|A", 7, "western", "http://u", "a < b")
    els = [_text(1, "rubric", "ru.Y"), _text(2, "rubric", "ru.X"), _text(3, "rubric", "ru.Z")]
    out = insert_hymns(els, Prefs(inserts=[ins]))
    assert [e.row for e in out] == [1, 2, 2, 3]
    h = out[2]
    assert (h.key, h.mode, h.text, h.media) == ("p|A", 7, "a < b", [MediaLink("western", "http://u", "", "")])
    assert "a &lt; b" in h.html
    assert insert_hymns(els, Prefs()) == els


def test_no_notate_only_notates_everything(tmp_path):
    res = _resolve([_group(1, "a|x"), _group(2, "b|y")], Prefs(), tmp_path)
    assert all(_notated(r) for r in res.values())


def test_notate_only_selectors(tmp_path):
    prefs = parse("notate only hymns whose key contains Apolytikion or hymns titled ti.Apolytikion"
                  " or hymns from ti.Start until hoLI.End").for_service("li")
    segs = [_group(1, "a|ocVE.Apolytikion.text"),  # key contains
            _group(2, "a|other"),                   # nothing
            _text(3, "designation", "ti.Apolytikion"), _group(4, "a|heGA.Saint"),  # titled
            _group(5, "a|after.title"),             # the title held for one hymn only
            _text(6, "designation", "ti.ApolytikionX"), _group(7, "a|prefix"),  # exact topic only
            _text(8, "rubric", "ti.Apolytikion"), _group(9, "a|not.designation"),  # titles are designations
            _text(10, "designation", "ti.Start"), _group(11, "a|in.section"), _group(12, "a|hoLI.End"),
            _group(13, "a|after.section")]
    res = _resolve(segs, prefs, tmp_path)
    assert {row for row, r in res.items() if _notated(r)} == {1, 4, 11}


def test_uses_file(tmp_path):
    (tmp_path / "chosen.pdf").write_bytes(make_pdf())
    (tmp_path / "Lorem ipsum dolor sit amet - Mode 1.pdf").write_bytes(make_pdf())
    prefs = Prefs(notate_only=[], use_file={"a|fixed": ("chosen.pdf", True), "a|gone": ("missing.pdf", True),
                                            "a|fallback": ("missing.pdf", False)})
    f = FakeFetcher()
    links = [MediaLink("byzantine", "http://dcs/x.pdf", "", "")]
    f.default_score = make_pdf()
    res = _resolve([_group(1, "a|fixed", links), _group(2, "a|gone", links), _group(3, "a|fallback", links)],
                   prefs, tmp_path, f)
    assert res[1].chosen == "LOCAL" and res[1].attempts[0].detail["path"].endswith("chosen.pdf")
    assert res[2].chosen == "TEXT" and res[2].attempts[0].reason == "unreadable_local"
    assert [a.tier for a in res[2].attempts] == ["LOCAL", "TEXT"]  # "only": DCS never tried
    assert f.requested == ["http://dcs/x.pdf"]  # only for row 3
    assert [a.tier for a in res[3].attempts] == ["LOCAL", "DCS_BYZANTINE"] and res[3].chosen == "DCS_BYZANTINE"
    # the local folder is not searched by first words for a hymn with its own file
    assert res[3].attempts[0].reason == "unreadable_local"


@pytest.mark.parametrize("scored", [True, False])
def test_includes_later_hymn(tmp_path, scored):
    if scored:
        (tmp_path / "Lorem ipsum dolor sit amet - Mode 1.pdf").write_bytes(make_pdf())
    prefs = Prefs(includes_later={"a|part2": "a|part1"})
    res = _resolve([_group(1, "a|part1"), _text(2, "dialog", "d"), _group(3, "a|part2")], prefs, tmp_path)
    assert (3 in res) is not scored  # left out only when part 1 got its score


def test_prefers_scores_containing(tmp_path, caplog):
    links = [MediaLink("byzantine", f"http://dcs/{c}/x.pdf", c, "") for c in ("dedes", "barrett")]
    f = FakeFetcher(default_score=make_pdf())
    res = _resolve([_group(1, "a|x", links)], Prefs(prefer={"a|x": "barrett"}), tmp_path, f)
    hit = res[1].attempts[1]
    assert hit.detail["url"] == "http://dcs/barrett/x.pdf"
    assert hit.detail["alternatives"] == ["http://dcs/dedes/x.pdf"]
    assert "prefer_unmatched" not in caplog.text
    res = _resolve([_group(1, "a|x", links)], Prefs(prefer={"a|x": "nobody"}), tmp_path, f)
    assert res[1].attempts[1].detail["url"] == "http://dcs/dedes/x.pdf"
    assert "prefer_unmatched" in caplog.text


def test_prefers_inside_mode_index(caplog):
    html = (FIXTURES / "doxology_index_en_w.html").read_text(encoding="utf-8")
    url = "https://dcs.goarch.org/media/m/mi/en/w/ho.ho03_ma_doxologygreat.html"
    assert pick_from_index(html, url, 8, "doxologymode").endswith("doxologymode8.pdf")
    assert "prefer_unmatched" not in caplog.text
    assert pick_from_index(html, url, 8, "nosuchscore").endswith("doxologymode8.pdf")
    assert "prefer_unmatched" in caplog.text


def _rows(*rows):
    return "<table id='biTable'>" + "".join(
        f"<tr><td class='rightCell'><p class='{cls}'><span class='kvp' data-key='x_en_US_y|{key}'>"
        f"{text}</span></p></td></tr>" for cls, key, text in rows) + "</table>"


def test_includes_rows_around_it():
    els = parse_service(_rows(("verse", "v.1", "Verse one"), ("hymn", "h.Refrain", "Refrain"),
                              ("verse", "v.2", "Verse two"), ("reading", "r.1", "Read")))
    plain = build_segments(els)
    assert [type(s).__name__ for s in plain] == ["TextElement", "HymnGroup", "TextElement", "TextElement"]
    rules = parse("score of x|h.Refrain includes verse rows around it").for_service("ma")
    segs = build_segments(els, rules.includes_rows)
    assert [len(s.items) if isinstance(s, HymnGroup) else s.cls for s in segs] == [3, "reading"]


def test_includes_next_hymn():
    rules = parse("score of x|v1 includes next hymn x|v2").for_service("ma")
    adjacent = parse_service(_rows(("hymn", "v1", "One"), ("verse", "s", "Verse"), ("hymn", "v2", "Two")))
    [g] = build_segments(adjacent, includes_next=rules.includes_next)
    assert [h.key for h in g.hymns] == ["x|v1", "x|v2"]
    assert len(build_segments(adjacent)) == 3
    apart = parse_service(_rows(("hymn", "v1", "One"), ("reading", "r", "Read"), ("hymn", "v2", "Two")))
    assert len(build_segments(apart, includes_next=rules.includes_next)) == 3  # only right after


def test_leave_out_rows():
    html = _rows(("mixed", "ti.GloryBothNow", "Glory. Both now."),
                 ("verse", "pr.GloryToTheFather.text", "Glory to the Father"),
                 ("verse", "pr.BothNowAndEver.text", "Both now and ever"),
                 ("verse", "pr.GloryToTheFather.text", "Glory again: no heading right above"),
                 ("hymn", "ocVE.Theotokion.text", "Virgin Theotokos"),
                 ("inaudible", "psVE.stichologia.v1.text", "Silent verse"),
                 ("verse", "pr.BothNowAndEver.text", "Both now, after a hymn"))
    assert len(parse_service(html)) == 7  # no rules: everything printed
    p = parse("leave out rows whose key contains |psVE.stichologia.\n"
              "leave out verse rows pr.GloryToTheFather.text or pr.BothNowAndEver.text"
              " right after ti.Glory or ti.GloryBothNow").for_service("ve")
    els = parse_service(html, p.leave_out_keys, p.leave_out_after)
    # row 3 follows rows the rule already left out ("Glory. Both now." has two verses), so it goes too
    assert [e.row for e in els] == [0, 4, 6]


def test_leave_out_needs_all_topics_listed():
    html = _rows(("mixed", "ti.Glory", "Glory."), ("verse", "pr.GloryToTheFather.text", "Glory"),
                 ("verse", "pr.Other.text", "Other"), ("hymn", "h.text", "Hymn"))
    p = parse("leave out verse rows pr.GloryToTheFather.text right after ti.Glory").for_service("ma")
    assert [e.row for e in parse_service(html, p.leave_out_keys, p.leave_out_after)] == [0, 2, 3]


def _layout_run(tmp_path, rules, caplog):
    """Text filling under half of page 1, then a score as tall as a page: it cannot move up."""
    from weasyprint import CSS
    from service_notation_generator import score
    from service_notation_generator.models import Resolution
    from service_notation_generator.render import render_document
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for y in range(40, 760, 30):
        page.insert_text((72, y), "neumes " * 10, fontsize=20)
    pages = score.prepare(doc.tobytes(), "tall")
    p = parse(rules).for_service("ma")
    text = [TextElement(i, "reading", f"<p class='reading'>{'line ' * 12}</p>") for i in range(12)]
    res = Resolution(_group(99, "a|x"), "LOCAL", pages, [], "fw", "x")
    caplog.clear()
    n = render_document(text + [res], CSS(string="p { font-size: 12pt; margin: 0 0 8pt 0 }"),
                        FakeFetcher(), tmp_path / "o.pdf", p.min_size, p.max_hang, p.accept_tall_gaps)
    return n, caplog.text


def test_layout_rules(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    n, logged = _layout_run(tmp_path, "", caplog)
    assert n == 2 and "large_gap" in logged and "unavoidable_gap" not in logged
    n, logged = _layout_run(tmp_path, "accept gaps before scores too tall to fit", caplog)
    assert n == 2 and "unavoidable_gap" in logged and "large_gap" not in logged
    n, logged = _layout_run(tmp_path, "shrink scores to no less than 50% of their size", caplog)
    assert n == 1 and "_gap" not in logged  # shrunk to fit under the text


@pytest.mark.parametrize("rule,hangs", [("", False),
                                        ("let scores run up to 30pt into the bottom margin to keep their headings", True),
                                        ("let scores run up to 10pt into the bottom margin to keep their headings", False)])
def test_hang_rule(rule, hangs):
    # a 713pt score page plus 20px of headings needs about 21pt of the bottom margin
    from weasyprint import CSS
    from service_notation_generator import score
    from service_notation_generator.render import Block, _hang, _Layout
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for y in range(40, 760, 30):
        page.insert_text((72, y), "neumes " * 10, fontsize=20)
    [sp] = score.prepare(doc.tobytes(), "tall")
    p = parse(rule).for_service("ma")
    lay = _Layout([Block(score=sp)], CSS(string=""), FakeFetcher(), p.min_size, p.max_hang)
    assert _hang(lay, 0, 20, "test") is hangs
    assert (0 in lay.hang) is hangs


def test_hymns_are_rows():
    html = _rows(("hymn", "h.1", "Sung"), ("reading", "k.Kontakion", "Read aloud"), ("heirmos", "h.2", "Heirmos"))
    assert [type(e).__name__ for e in parse_service(html)] == ["Hymn", "TextElement", "Hymn"]
    classes = parse("hymns are hymn or reading rows").for_service("ma").hymn_classes
    assert [type(e).__name__ for e in parse_service(html, hymn_classes=classes)] == ["Hymn", "Hymn", "TextElement"]


def test_score_of_any_hymn_includes_its_repeats():
    els = parse_service(_rows(("hymn", "r", "Refrain"), ("verse", "v1", "Verse"), ("hymn", "r", "Refrain"),
                              ("dialog", "d", "Litany"), ("hymn", "r", "Refrain")))
    assert [len(s.hymns) for s in build_segments(els) if isinstance(s, HymnGroup)] == [1, 1, 1]
    on = parse("score of any hymn includes its repeats and the verse rows between them").for_service("ma")
    segs = build_segments(els, group_repeats=on.group_repeats, between_classes=on.between_classes)
    assert [len(s.items) if isinstance(s, HymnGroup) else s.cls for s in segs] == [3, "dialog", 1]
    # a row class not listed ends the group
    mode_between = parse_service(_rows(("hymn", "r", "Refrain"), ("mode", "m", "Mode 1."), ("hymn", "r", "Refrain")))
    assert len(build_segments(mode_between, group_repeats=True, between_classes=on.between_classes)) == 3
    assert len(build_segments(mode_between, group_repeats=True, between_classes=frozenset({"mode"}))) == 1


@pytest.mark.parametrize("rule,tiers", [
    ("", ["LOCAL", "DCS_BYZANTINE"]),  # default order; byzantine hits
    ("try scores from western, then byzantine", ["DCS_WESTERN"]),
    ("try scores from byzantine", ["DCS_BYZANTINE"]),
    ("try scores from hymn-sources, then text", ["LOCAL", "TEXT"]),
    ("try scores from hymn-sources", ["LOCAL", "OMITTED"]),
    ("try scores from text", ["TEXT"]),
])
def test_try_scores_from(tmp_path, rule, tiers):
    links = [MediaLink(k, f"http://dcs/{k}.pdf", "", "") for k in ("byzantine", "western")]
    p = parse(rule).for_service("ma")
    res = _resolve([_group(1, "a|x", links)], p, tmp_path, FakeFetcher(default_score=make_pdf()))
    assert [a.tier for a in res[1].attempts] == tiers


def test_skip_marks_reach_both_sources(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "OLD VERSION", fontsize=30)
    marked = doc.tobytes()
    (tmp_path / "Lorem ipsum dolor sit amet - Mode 1.pdf").write_bytes(marked)
    links = [MediaLink("byzantine", "http://dcs/b.pdf", "", "")]
    f = FakeFetcher(default_score=marked)
    p = parse('leave out score pages marked "OLD VERSION"').for_service("ma")
    res = _resolve([_group(1, "a|x", links)], p, tmp_path, f)
    assert [(a.tier, a.reason) for a in res[1].attempts] == [
        ("LOCAL", "marked_pages_only"), ("DCS_BYZANTINE", "marked_pages_only"), ("DCS_WESTERN", "no_link"),
        ("TEXT", "fallback")]
    assert _resolve([_group(1, "a|x", links)], Prefs(), tmp_path, f)[1].chosen == "LOCAL"
    fixed = Prefs(use_file={"a|x": ("Lorem ipsum dolor sit amet - Mode 1.pdf", True)}, skip_marks=["OLD VERSION"])
    assert _resolve([_group(1, "a|x")], fixed, tmp_path, f)[1].attempts[0].reason == "marked_pages_only"


def test_prefer_everywhere_and_per_hymn(tmp_path):
    links = [MediaLink("byzantine", f"http://dcs/{c}/x.pdf", c, "") for c in ("dedes", "barrett", "thyateira")]
    p = parse("prefer scores containing barrett\nhymn a|y prefers scores containing thyateira").for_service("ma")
    res = _resolve([_group(1, "a|x", links), _group(2, "a|y", links)], p, tmp_path,
                   FakeFetcher(default_score=make_pdf()))
    assert res[1].attempts[1].detail["url"] == "http://dcs/barrett/x.pdf"
    assert res[2].attempts[1].detail["url"] == "http://dcs/thyateira/x.pdf"


def test_name_files_by_first_words_and_any_mode(tmp_path):
    (tmp_path / "Lorem ipsum dolor - Mode 2.pdf").write_bytes(make_pdf())
    five = LocalSources(tmp_path)
    assert five.expected_name("Lorem ipsum dolor sit amet", 2) == "Lorem ipsum dolor sit amet - Mode 2.pdf"
    assert five.find("Lorem ipsum dolor sit amet", 2) is None
    three = LocalSources(tmp_path, n_words=3)
    assert three.expected_name("Lorem ipsum dolor sit amet", 2) == "Lorem ipsum dolor - Mode 2.pdf"
    assert three.find("Lorem ipsum dolor sit amet", 2)
    assert three.find("Lorem ipsum dolor sit amet", None) is None  # no mode on the page
    assert LocalSources(tmp_path, 3, any_mode=True).find("Lorem ipsum dolor sit amet", None)
    g = _group(1, "a|x")
    g.first.mode = None
    r = resolve_all([g], Prefs(tiers=("LOCAL", "TEXT")), three, FakeFetcher())[0]
    assert (r.attempts[0].reason, r.expected_local_name) == ("no_mode", "Lorem ipsum dolor - Mode N.pdf")


def test_omitted_and_marked_text_blocks(tmp_path):
    from service_notation_generator.render import blocks_for
    p = parse("in li: notate only hymns titled ti.X").for_service("li")
    fallback, not_wanted = _resolve([_group(1, "a|x"), _group(2, "a|y")],
                                    Prefs(notate_only=[("key", "a|x")]), tmp_path).values()
    assert fallback.attempts[-1].reason == "fallback" and not_wanted.attempts[0].reason == "not_in_notate_only"
    assert len(blocks_for(fallback)) == 1 and len(blocks_for(not_wanted)) == 1
    marked = blocks_for(fallback, mark_text=True)
    assert len(marked) == 2 and "Lorem ipsum dolor sit amet - Mode 1.pdf" in marked[0].html
    assert len(blocks_for(not_wanted, mark_text=True)) == 1  # left as text on purpose: no mark
    omitted = _resolve([_group(1, "a|x")], Prefs(tiers=("LOCAL",)), tmp_path)[1]
    assert omitted.chosen == "OMITTED" and blocks_for(omitted) == []


# ---------- whole runs ----------

LI_URL = "https://dcs.goarch.org/goa/dcs/h/s/2026/11/14/li/gr-en/index.html"


def _run(tmp_path, prefs_text):
    prefs = tmp_path / "prefs.txt"
    if prefs_text is not None:
        prefs.write_text(prefs_text, encoding="utf-8")
    (tmp_path / "src").mkdir(exist_ok=True)
    f = FakeFetcher(default_score=make_pdf(), page=FIXTURES / "2026-11-14_li_gr-en.html")
    s = run(LI_URL, tmp_path / "out", tmp_path / "src", fetcher=f, prefs_path=prefs)
    hymns = json.loads(open(s.report_path).read())["hymns"] if s.status != "failed" else []
    return s, hymns, f


def test_run_without_liturgy_rules_notates_every_hymn(tmp_path):
    s, hymns, _ = _run(tmp_path, "# nothing\n")
    assert s.status != "failed"
    assert not any(h["attempts"][0]["reason"] == "not_in_notate_only" for h in hymns)
    assert not any(h["key"] == "parish|Apolytikion" for h in hymns)


def test_run_applies_custom_rules(tmp_path):
    s, hymns, _ = _run(tmp_path, """
in li: notate only hymns whose key contains Kontakion
in li: after rubric ru.LocalChurchApolytikionSung insert hymn mine|Kontakion in mode 2
    with western score https://dcs.goarch.org/media/m/x/w/mine.pdf and text "Our own hymn"
""")
    notated = [h["key"] for h in hymns if h["attempts"][0]["reason"] != "not_in_notate_only"]
    assert "mine|Kontakion" in notated and all("Kontakion" in k for k in notated)
    mine = next(h for h in hymns if h["key"] == "mine|Kontakion")
    assert (mine["chosen"], mine["mode"]) == ("DCS_WESTERN", 2)


def test_run_passes_page_and_layout_rules(tmp_path, monkeypatch):
    from service_notation_generator import pipeline
    seen = {}
    real_parse = pipeline.parse_service
    monkeypatch.setattr(pipeline, "parse_service",
                        lambda html, *a: seen.setdefault("parse", a) and real_parse(html, *a))
    monkeypatch.setattr(pipeline, "render_document", lambda items, css, f, out, *a: seen.setdefault("render", a))
    _run(tmp_path, "leave out rows whose key contains |x.\n"
                   "leave out verse rows pr.A right after ti.G\n"
                   "shrink scores to no less than 80% of their size\n"
                   "let scores run up to 12pt into the bottom margin to keep their headings\n"
                   "accept gaps before scores too tall to fit\n")
    assert seen["parse"] == (["|x."], [("verse", {"pr.A"}, {"ti.G"})], {"hymn", "heirmos"})
    assert seen["render"] == (0.8, 12, True, False)


def test_run_passes_hymn_and_source_rules(tmp_path, monkeypatch):
    from service_notation_generator import pipeline, preferences
    seen = {}
    real_build, real_resolve = pipeline.build_segments, preferences.resolve_group
    monkeypatch.setattr(pipeline, "build_segments", lambda els, *a: seen.setdefault("build", a) and real_build(els, *a))
    monkeypatch.setattr(preferences, "resolve_group",
                        lambda *a, **k: seen.setdefault("resolve", k) and real_resolve(*a, **k))
    _run(tmp_path, "try scores from western\nleave out score pages marked X\n"
                   "score of any hymn includes its repeats and the verse rows between them\n")
    assert seen["build"][2:] == (True, {"verse"})
    assert seen["resolve"]["tiers"] == ("DCS_WESTERN",) and seen["resolve"]["skip_marks"] == ["X"]


def test_run_without_text_source_leaves_hymns_out(tmp_path):
    s, hymns, _ = _run(tmp_path, "try scores from hymn-sources\n")
    assert s.counts["OMITTED"] == len(hymns) > 0 and s.counts["TEXT"] == 0
    assert {h["chosen"] for h in hymns} == {"OMITTED"}


def test_run_passes_local_file_rules(tmp_path, monkeypatch):
    from service_notation_generator import pipeline
    seen = {}
    monkeypatch.setattr(pipeline, "LocalSources", lambda folder, *a: seen.setdefault("local", a) and LocalSources(folder, *a))
    monkeypatch.setattr(pipeline, "render_document", lambda items, css, f, out, *a: seen.setdefault("render", a))
    _run(tmp_path, "name hymn-sources files by the first 4 words of the hymn\n"
                   "let hymns with no mode use a hymn-sources file in any mode\n"
                   "mark hymns printed as text for lack of a score\n")
    assert seen["local"] == (4, True) and seen["render"][-1] is True


def test_run_with_broken_rules_fails_before_fetching(tmp_path):
    s, _, f = _run(tmp_path, "# ok\nhymn a|b sings\n")
    assert s.status == "failed" and "PreferencesError" in s.error and "prefs.txt:2:" in s.error
    assert not f.requested and s.pdf_path is None


def test_run_with_missing_rules_warns(tmp_path):
    s, hymns, _ = _run(tmp_path, None)
    assert s.status == "completed_with_warnings"
    assert any("preferences_missing" in w for w in s.warnings)


def test_cli_prefs_option(tmp_path):
    bad = tmp_path / "bad.txt"
    bad.write_text("notate only everything\n", encoding="utf-8")
    p = subprocess.run([sys.executable, "-m", "service_notation_generator", LI_URL, "--prefs", str(bad),
                        "--out", str(tmp_path / "out")], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert p.returncode == 1
    assert "bad.txt:1:" in p.stdout + p.stderr
