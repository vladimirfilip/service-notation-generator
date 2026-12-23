"""Syntax colours for the Log and Preferences used tabs."""
import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

# Each group name is a style in STYLES. At any position the first alternative that matches wins.
LOG = re.compile(r"""
    (?P<dim>^\d{4}-\d\d-\d\d\s\d\d:\d\d:\d\d\.\d{3})
  | (?P<bold>\b(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)\b)
  | (?P<logger>(?<=\s)(?:sng\.\w+|weasyprint)\b)
  | (?P<string>(?<!\w)(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")(?!\w))
  | (?P<ref>https?://[^\s;,'"]+|[^\s=|'"(]+\|[^\s'",)]+)
  | (?P<keyword>\b[a-z]+(?:_[a-z]+)+(?=:)|\b(?:LOCAL|DCS_BYZANTINE|DCS_WESTERN|TEXT|OMITTED)\b)
  | (?P<name>\b\w+(?==))
  | (?P<good>\bhit(?=\s{3}))
  | (?P<dim2>\b(?:miss|skipped)(?=\s))
  | (?P<bad>\berror(?=\s{3}))
  | (?P<number>(?<![\w.-])\d+(?:%|pt|ms)?(?![\w-]))
""", re.VERBOSE)

# The grammar is at the top of service_notation_generator/preferences.py.
PREFS = re.compile(r"""
    (?P<dim>\#.*)
  | (?P<string>"(?:\\.|[^"\\])*"|'[^']*')
  | (?P<name>^in\s[^:"'\#]*:)
  | (?P<keyword>(?:^|(?<=:\s))(?:define|hymns|try|prefer|name|notate|hymn|score|after|leave|mark|shrink|let|accept)(?!\S)
      |(?<!\S)(?:as|or|then|only|until|with|and)(?!\S))
  | (?P<logger>(?<!\S)(?:hymn-sources|byzantine|western|text)(?=,|\s|$))
  | (?P<ref>[^\s"'\#|.]*[|.][^\s"'\#]+)
  | (?P<number>(?<!\S)\d+(?:%|pt)?(?!\S))
""", re.VERBOSE)

# style: (colour on a light background, colour on a dark one); None keeps the line's own colour
STYLES = {
    "dim": ("#6a737d", "#8b949e"),
    "dim2": ("#6a737d", "#8b949e"),
    "bold": None,
    "logger": ("#6f42c1", "#d2a8ff"),
    "string": ("#22683a", "#7ee787"),
    "ref": ("#0550ae", "#79c0ff"),
    "keyword": ("#a0306f", "#ff9bce"),
    "name": ("#0b6e75", "#56d4dd"),
    "good": ("#22683a", "#7ee787"),
    "bad": ("#c00000", "#ff7b72"),
    "number": ("#8a4600", "#ffa657"),
}


class Highlighter(QSyntaxHighlighter):
    def __init__(self, edit, pattern: re.Pattern):
        super().__init__(edit.document())
        self.pattern = pattern
        dark = edit.palette().base().color().lightness() < 128
        self.formats = {}
        for style, colors in STYLES.items():
            f = self.formats[style] = QTextCharFormat()
            if colors:
                f.setForeground(QColor(colors[dark]))
            if style in ("bold", "keyword"):
                f.setFontWeight(QFont.Weight.Bold)

    def highlightBlock(self, text):
        for m in self.pattern.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self.formats[m.lastgroup])
