import pytest

from conftest import FIXTURES
from service_notation_generator.errors import NotationError
from service_notation_generator.sources.dcs import pick_from_index

INDEX_URL = "https://dcs.goarch.org/media/m/mi/en/w/ho.ho03_ma_doxologygreat.html"
HTML = (FIXTURES / "doxology_index_en_w.html").read_text(encoding="utf-8")
SCORES = "https://dcs.goarch.org/media/m/dedes/en/ho/ho03/w/"


@pytest.mark.parametrize("mode,pdf", [(2, "doxologymode2.pdf"), (7, "doxologymode7.pdf"),
                                      (8, "doxologymode8.pdf")])
def test_picks_first_score_of_mode(mode, pdf):
    assert pick_from_index(HTML, INDEX_URL, mode) == SCORES + pdf


@pytest.mark.parametrize("html,mode,reason", [(HTML, None, "index_needs_mode"),
                                              (HTML.replace("Mode pl. 4", "Mode pl 4"), 9, "index_mode_missing"),
                                              ("<html></html>", 1, "index_unparsed"),
                                              (HTML.replace("Mode 3", "Mode X"), 3, "index_mode_missing")])
def test_index_failures(html, mode, reason):
    with pytest.raises(NotationError) as e:
        pick_from_index(html, INDEX_URL, mode)
    assert e.value.reason == reason


def test_label_without_dot():
    html = HTML.replace("Mode pl. 4", "Mode pl 4")  # Byzantine index spelling
    assert pick_from_index(html, INDEX_URL, 8) == SCORES + "doxologymode8.pdf"
