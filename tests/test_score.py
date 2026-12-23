from conftest import make_pdf
from service_notation_generator.score import prepare


def test_large_blank_band_collapsed_and_margins_trimmed():
    (p,) = prepare(make_pdf(), "test")
    assert p.collapsed == 1
    assert p.height < 150 and p.width < 400  # was 792 x 612 with a ~600pt blank band


def test_old_version_pages_skipped():
    # 2026-11-14 Matins: lauds01.pdf page 2 is a superseded copy watermarked "OLD  VERSION"
    import pymupdf
    import pytest
    from service_notation_generator.errors import NotationError
    doc = pymupdf.open(stream=make_pdf(pages=2), filetype="pdf")
    doc[1].insert_text((72, 400), "OLD  VERSION", fontsize=40)
    assert [p.source_page for p in prepare(doc.tobytes(), "test")] == [1, 2]  # no rule: kept
    assert [p.source_page for p in prepare(doc.tobytes(), "test", ["OLD VERSION"])] == [1]
    doc.delete_page(0)
    with pytest.raises(NotationError, match="marked_pages_only"):
        prepare(doc.tobytes(), "test", ["OLD VERSION"])
