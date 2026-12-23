import pytest

from conftest import make_pdf
from service_notation_generator import score
from service_notation_generator.errors import NotationError
from service_notation_generator.sources.local import LocalSources


def test_expected_name(tmp_path):
    expected_name = LocalSources(tmp_path).expected_name
    assert expected_name("When Gabriel had said to you, “Rejoice!”", 1) == "When Gabriel had said to - Mode 1.pdf"
    assert expected_name("O only God * who reposes * in", 3) == "O only God who reposes - Mode 3.pdf"
    assert expected_name("came humanity’s salvation through her", 2) == "came humanitys salvation through her - Mode 2.pdf"


def test_find(tmp_path):
    (tmp_path / "when gabriel had said, to - Mode 1.pdf").write_bytes(make_pdf())
    src = LocalSources(tmp_path)
    data, path = src.find("When Gabriel had said to you", 1)
    assert data.startswith(b"%PDF")
    assert src.find("When Gabriel had said to you", 2) is None


def test_ambiguous_and_corrupt(tmp_path, caplog):
    (tmp_path / "A b c d e - Mode 1.pdf").write_bytes(make_pdf())
    (tmp_path / "a B c d e - mode 1.pdf").write_bytes(make_pdf())
    (tmp_path / "Bad bad bad bad bad - Mode 2.pdf").write_bytes(b"not a pdf")
    (tmp_path / "no mode here.pdf").write_bytes(make_pdf())
    src = LocalSources(tmp_path)
    assert "hymn_sources_bad_name" in caplog.text
    with pytest.raises(NotationError, match="ambiguous_local"):
        src.find("A b c d e f", 1)
    data, _ = src.find("Bad bad bad bad bad", 2)
    with pytest.raises(NotationError, match="not_a_pdf"):
        score.prepare(data, "bad")


def test_blank_pdf_rejected(tmp_path):
    (tmp_path / "A b c d e - Mode 1.pdf").write_bytes(make_pdf(ink=False))
    data, _ = LocalSources(tmp_path).find("A b c d e", 1)
    with pytest.raises(NotationError, match="blank_pdf"):
        score.prepare(data, "blank")
