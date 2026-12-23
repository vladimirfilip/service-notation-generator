These are DCS pages (dcs.goarch.org) saved for the tests, with their text replaced:
`tests/scrub_fixture.py` removes scripts and comments and turns every run of more than five
words into placeholder words of the same length. The markup, keys, classes, links and short
labels ("Mode pl. 4", "Glory.") are kept, so parsing behaves as on the real page, but no hymn,
reading or rubric text is stored. Scrub any new fixture the same way before committing it.
