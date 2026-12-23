from gui.highlight import LOG, PREFS, STYLES


def tokens(pattern, text):
    return [(m.lastgroup, m.group()) for m in pattern.finditer(text)]


def test_every_style_exists():
    assert set(LOG.groupindex) | set(PREFS.groupindex) == set(STYLES)


def test_prefs_rule():
    assert tokens(PREFS, 'in li: hymn "Cherubic # Hymn" uses only file "c - Mode 3.pdf"  # it\'s fixed') == [
        ("name", "in li:"), ("keyword", "hymn"), ("string", '"Cherubic # Hymn"'), ("keyword", "only"),
        ("string", '"c - Mode 3.pdf"'), ("dim", "# it's fixed")]


def test_prefs_sources_keys_numbers():
    assert tokens(PREFS, "try scores from hymn-sources, then text") == [
        ("keyword", "try"), ("logger", "hymn-sources"), ("keyword", "then"), ("logger", "text")]
    assert tokens(PREFS, "    or hymns titled ti.Glory") == [("keyword", "or"), ("ref", "ti.Glory")]
    assert tokens(PREFS, "shrink scores to no less than 90% of their size") == [
        ("keyword", "shrink"), ("number", "90%")]


def test_log_record():
    text = ("2026-12-23 17:24:04.844 INFO    sng.resolve  row=51 key=me.m12|meH1.text first_words='Prepare O'\n"
            "    LOCAL         miss    no_file        {'expected': 'a.pdf'} 0ms")
    expected = [
        ("dim", "2026-12-23 17:24:04.844"), ("bold", "INFO"), ("logger", "sng.resolve"),
        ("name", "row"), ("number", "51"), ("name", "key"), ("ref", "me.m12|meH1.text"),
        ("name", "first_words"), ("string", "'Prepare O'"), ("keyword", "LOCAL"), ("dim2", "miss"),
        ("string", "'expected'"), ("string", "'a.pdf'"), ("number", "0ms")]
    assert tokens(LOG, text) == expected
    # The log panel shows spaces as no-break spaces and puts a record's lines in one block.
    nbsp = "\N{NO-BREAK SPACE}"
    shown = text.replace(" ", nbsp).replace("\n", "\N{LINE SEPARATOR}")
    assert [(s, t.replace(nbsp, " ")) for s, t in tokens(LOG, shown)] == expected
