"""User preferences: rules read from `preferences.txt` at the project root.

One rule per line. A line that starts with whitespace continues the rule above; comment
lines between continued lines are fine. `#` starts a comment. Quote words that contain spaces.
Write N% and Npt as one word: 90%, 30pt. Commas in lists are optional.
A rule that sets one value (try, hymns are, prefer, name, shrink, let) can be repeated: the
last one wins. Rules that list things (notate only, leave out, score of, uses, insert) add up.

  rule = [ "in" SERVICE { [","] SERVICE } ":" ] statement

SERVICE   DCS service code (li, ma, ve). Without "in ...:" a rule applies to every service.
KEY       a hymn's DCS text key, library|topic (docs/DESIGN.md §2.2), as the log and report show it.
HYMN      a KEY, or a NAME given to one by an earlier "define". Matched exactly.
CLASS     a DCS paragraph class (hymn, heirmos, verse, reading, ...).
TOPIC     the topic part of a key (after the "|"), matched exactly.
SOURCE    hymn-sources, byzantine, western or text.

Names
  "define" NAME "as" KEY
      Names a key for the rules below it. Applies to the whole file, so it takes no "in".

Which rows are hymns
  "hymns are" CLASS { "or" CLASS } "rows"
      Rows of these classes are hymns, replaced by notation; every other row is text.
      Without the rule: hymn or heirmos.

Which hymns get notation
  "notate only" SELECTOR { "or" SELECTOR }
      Only hymns matching a selector go through the sources; the rest print as text
      (reason not_in_notate_only). Several "notate only" rules add up.
      SELECTOR = "hymns whose key contains" TEXT
               | "hymns titled" TOPIC
                     the last designation row since the previous hymn holds a key with
                     exactly this topic
               | "hymns from" TEXT "until" TEXT
                     from the row containing the first TEXT up to (not including) the row
                     containing the second; a text row is searched in its HTML, a hymn in
                     its key
  A hymn with a "uses file" rule gets notation even if no "notate only" selector matches it.

Where scores come from
  "try scores from" SOURCE { [","] "then" SOURCE }
      Sources in order; the first with a score wins. hymn-sources = local files, byzantine /
      western = DCS scores linked from the page, text = print the hymn as text (always
      succeeds, so it must come last). A hymn no source covers is left out (OMITTED).
      Without the rule: hymn-sources, then byzantine, then western, then text.
  "hymn" HYMN "uses" [ "only" ] "file" FILE
      That file is tried first, whatever "try scores from" says, instead of matching by
      first words. A missing file is an error for that step. With "only", no DCS source is
      tried after it.
  "prefer scores containing" TEXT
  "hymn" HYMN "prefers scores containing" TEXT
      On DCS, take the first score whose URL contains TEXT, else the first, with a
      prefer_unmatched WARNING. When the score taken is a mode index page (Great Doxology),
      TEXT also picks among the PDFs listed in it. The per-hymn rule wins over the
      general one. Without either: the first score of a kind in page order.
  "name hymn-sources files by the first" N "words of the hymn"
      Local files are named "<first N words> - Mode M.pdf" (1 to 20). Without the rule: 5.
  "let hymns with no mode use a hymn-sources file in any mode"
      A hymn the page gives no mode matches a local file in any mode, if only one matches.
      Without the rule such a hymn never matches a local file by name.
  "leave out score pages marked" TEXT
      Score pages whose text contains TEXT are not printed; a score with only such pages
      counts as not found.

What a score already contains (those rows are not printed beside it)
  "score of" HYMN "includes" CLASS "rows around it"
      Rows of that class right before and after the hymn.
  "score of" HYMN "includes next hymn" HYMN
      The second hymn, right after the first (only "between" rows, see below, in between).
      With no score, both print as text.
  "score of" HYMN "includes later hymn" HYMN
      The second hymn, anywhere later: not printed when the first got a score, resolved as
      usual when it did not.
  "score of any hymn includes its repeats and the" CLASS { "or" CLASS } "rows between them"
      A hymn repeated right after itself, with only these rows between, joins the first: one
      score holds them all. With no score, all print as text. These classes are also the rows
      allowed between a "next hymn" pair. Without the rule repeats stay separate, and
      verse, designation and mode rows are allowed between a "next hymn" pair.

Rows that are not printed
  "leave out rows whose key contains" TEXT
      Rows whose DCS data-key contains TEXT.
  "leave out" CLASS "rows" TOPIC { "or" TOPIC } "right after" TOPIC { "or" TOPIC }
      Rows of that class whose topics are all listed, right after a row whose first topic is
      one of the "right after" topics. Rows left out by any rule, and invisible markers and
      media rows, do not count as being in between.

Text that is added
  "after rubric" TEXT "insert hymn" HYMN "in mode" N (1 to 8)
      "with" ("byzantine" | "western") "score" URL "and text" TEXT { TEXT }
      After every text row whose HTML contains TEXT, a hymn with this key, mode, DCS score
      and text.
  "mark hymns printed as text for lack of a score"
      Before a hymn that reached the "text" source, a line naming the hymn-sources file that
      would fill it. Hymns left as text by "notate only" are not marked. Without the rule: no mark.

Page layout
  "shrink scores to no less than" N "% of their size"
      A score may be shrunk to fill a gap or keep its headings on its page, never below N% of
      its original size (50 to 100). Without the rule: 100%, no shrinking.
  "let scores run up to" N "pt into the bottom margin to keep their headings"
      A score that fills a page even at its smallest size may run up to N pt into the bottom
      page margin so its headings fit above it (0 to 30). Without the rule: 0.
  "accept gaps before scores too tall to fit"
      A page more than 25% empty before a score too tall to move up is logged as INFO
      unavoidable_gap. Without the rule it is a WARNING large_gap, like any gap.
"""
import html
import logging
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from .errors import GeneratorError
from .fetch import Fetcher
from .models import Element, Hymn, HymnGroup, MediaLink, Resolution, TextElement
from .parse import TEXT_CLASSES
from .render import HANG_LIMIT
from .group import BETWEEN_CLASSES
from .parse import HYMN_CLASSES
from .resolve import DCS_KIND, DEFAULT_TIERS, resolve_group, text_only
from .sources.local import LocalSources

log = logging.getLogger("sng.prefs")


class PreferencesError(GeneratorError):
    pass


@dataclass
class Insert:
    after: str
    key: str
    mode: int
    kind: str
    url: str
    text: str


@dataclass
class Prefs:
    """The rules that apply to one service."""
    notate_only: list[tuple[str, ...]] | None = None  # None: every hymn goes through the tiers
    use_file: dict[str, tuple[str, bool]] = field(default_factory=dict)  # key -> (file name, only)
    prefer: dict[str, str] = field(default_factory=dict)         # key -> URL text
    prefer_all: str | None = None                                # URL text for every other hymn
    includes_rows: dict[str, str] = field(default_factory=dict)  # key -> row class
    includes_next: dict[str, str] = field(default_factory=dict)  # later key -> key whose score holds it
    includes_later: dict[str, str] = field(default_factory=dict) # later key -> key whose score holds it
    inserts: list[Insert] = field(default_factory=list)
    leave_out_keys: list[str] = field(default_factory=list)
    leave_out_after: list[tuple[str, frozenset, frozenset]] = field(default_factory=list)
    min_size: float = 1.0       # fraction of a score's original size
    max_hang: float = 0.0       # pt into the bottom margin
    accept_tall_gaps: bool = False
    hymn_classes: frozenset[str] = HYMN_CLASSES
    tiers: tuple[str, ...] = DEFAULT_TIERS
    skip_marks: list[str] = field(default_factory=list)
    group_repeats: bool = False
    between_classes: frozenset[str] = BETWEEN_CLASSES
    n_words: int = 5
    any_mode: bool = False
    mark_text: bool = False


@dataclass
class Rule:
    services: set[str] | None
    apply: object  # callable(Prefs) that records the rule


class Rules(list):
    def for_service(self, code: str) -> Prefs:
        p = Prefs()
        for r in self:
            if r.services is None or code in r.services:
                r.apply(p)
        return p


def load(path: Path) -> Rules:
    if not path.is_file():
        log.warning("preferences_missing: %s does not exist; no preferences applied", path)
        return Rules()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PreferencesError(f"{path}: {e}") from e
    rules = parse(text, str(path))
    log.info("preferences: %d rule(s) from %s", len(rules), path)
    return rules


def parse(text: str, origin: str = "<preferences>") -> Rules:
    logical: list[tuple[int, list[str]]] = []
    for n, line in enumerate(text.splitlines(), 1):
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError as e:  # unclosed quote
            raise PreferencesError(f"{origin}:{n}: {e}") from e
        if not tokens:
            continue
        if line[0].isspace():
            if not logical:
                raise PreferencesError(f"{origin}:{n}: indented line continues no rule")
            logical[-1][1].extend(tokens)
        else:
            logical.append((n, tokens))
    names: dict[str, str] = {}
    rules = (_rule(_Tokens(t, f"{origin}:{n}", names)) for n, t in logical)
    return Rules(r for r in rules if r)


class _Tokens:
    def __init__(self, tokens: list[str], where: str, names: dict[str, str]):
        self.t, self.i, self.where, self.names = tokens, 0, where, names

    def more(self) -> bool:
        return self.i < len(self.t)

    def peek(self) -> str | None:
        return self.t[self.i] if self.more() else None

    def take(self, *expect: str) -> str:
        want = " or ".join(f'"{e}"' for e in expect) or "a value"
        if not self.more():
            self.fail(f"expected {want} at end of rule")
        tok = self.t[self.i]
        if expect and tok not in expect:
            self.fail(f"expected {want}, got {tok!r}")
        self.i += 1
        return tok

    def words(self, phrase: str):
        for w in phrase.split():
            self.take(w)

    def key(self) -> str:
        tok = self.take()
        if "|" not in tok or " " in tok:
            self.fail(f"expected a key like library|topic, got {tok!r}")
        return tok

    def hymn(self) -> str:
        tok = self.take()
        if tok in self.names:
            return self.names[tok]
        if "|" not in tok or " " in tok:
            self.fail(f"{tok!r} is neither a defined name nor a key like library|topic")
        return tok

    def rest(self) -> str:
        if not self.more():
            self.fail("expected text at end of rule")
        s, self.i = " ".join(self.t[self.i:]), len(self.t)
        return s

    def end(self):
        if self.more():
            self.fail(f"unexpected {self.peek()!r} after a complete rule")

    def fail(self, msg: str):
        raise PreferencesError(f"{self.where}: {msg}")


def _scope(t: _Tokens) -> set[str] | None:
    if t.peek() != "in":
        return None
    t.take()
    parts: list[str] = []
    while not (parts and parts[-1].endswith(":")):
        if not t.more():
            t.fail("'in' needs ':' after the service codes, e.g. in li: or in ma, ve:")
        parts.append(t.take())
    codes = " ".join(parts)[:-1].replace(",", " ").split()
    if not codes or not all(re.fullmatch(r"[a-z]+", c) for c in codes):
        t.fail(f"bad service codes {' '.join(parts)!r}, write e.g. in li: or in ma, ve:")
    return set(codes)


def _rule(t: _Tokens) -> Rule | None:
    services = _scope(t)
    head = t.take("define", "hymns", "try", "prefer", "name", "notate", "hymn", "score", "after",
                  "leave", "mark", "shrink", "let", "accept")
    if head == "define":
        if services is not None:
            t.fail("define applies to the whole file; drop the 'in ...:'")
        name = t.take()
        t.take("as")
        key = t.key()
        t.end()
        if t.names.get(name, key) != key:
            t.fail(f"{name!r} is already defined as {t.names[name]}")
        t.names[name] = key
        return None
    if head == "hymns":
        t.take("are")
        classes = _alternatives(t)
        t.take("rows")
        apply = lambda p: setattr(p, "hymn_classes", classes)
    elif head == "try":
        t.words("scores from")
        tiers = [_source(t)]
        while t.more():
            t.take("then")
            tiers.append(_source(t))
        if len(set(tiers)) < len(tiers):
            t.fail("a source is listed twice")
        if "TEXT" in tiers[:-1]:
            t.fail("text always succeeds, so it must come last")
        apply = lambda p: setattr(p, "tiers", tuple(tiers))
    elif head == "prefer":
        t.words("scores containing")
        text = t.take()
        apply = lambda p: setattr(p, "prefer_all", text)
    elif head == "name":
        t.words("hymn-sources files by the first")
        n = _number(t, "", 1, 20)
        t.words("words of the hymn")
        apply = lambda p: setattr(p, "n_words", n)
    elif head == "mark":
        t.words("hymns printed as text for lack of a score")
        apply = lambda p: setattr(p, "mark_text", True)
    elif head == "notate":
        t.take("only")
        sels = [_selector(t)]
        while t.more():
            t.take("or")
            sels.append(_selector(t))
        def apply(p):
            p.notate_only = (p.notate_only or []) + sels
    elif head == "hymn":
        key = t.hymn()
        if t.take("uses", "prefers") == "uses":
            only = t.peek() == "only"
            if only:
                t.take()
            t.take("file")
            name = t.take()
            if "/" in name or "\\" in name:
                t.fail(f"file {name!r} must be a name in hymn-sources, not a path")
            apply = lambda p: p.use_file.__setitem__(key, (name, only))
        else:
            t.words("scores containing")
            text = t.take()
            apply = lambda p: p.prefer.__setitem__(key, text)
    elif head == "score" and t.t[t.i + 1:t.i + 2] == ["any"]:
        t.words("of any hymn includes its repeats and the")
        between = _alternatives(t)
        bad = sorted(between - TEXT_CLASSES)
        if bad:
            t.fail(f"expected the row classes allowed between repeats, e.g. verse or designation, got {bad[0]!r}")
        t.words("rows between them")
        def apply(p):
            p.group_repeats, p.between_classes = True, between
    elif head == "score":
        t.take("of")
        key = t.hymn()
        t.take("includes")
        what = t.take()
        if what in ("next", "later"):
            t.take("hymn")
            other = t.hymn()
            attr = f"includes_{what}"
            apply = lambda p: getattr(p, attr).__setitem__(other, key)
        elif what in TEXT_CLASSES:
            t.words("rows around it")
            apply = lambda p: p.includes_rows.__setitem__(key, what)
        else:
            t.fail(f'expected "next", "later" or a row class such as verse or reading, got {what!r}')
    elif head == "leave":
        t.take("out")
        what = t.take()
        if what == "score":
            t.words("pages marked")
            mark = t.take()
            apply = lambda p: p.skip_marks.append(mark)
        elif what == "rows":
            t.words("whose key contains")
            text = t.take()
            apply = lambda p: p.leave_out_keys.append(text)
        elif what in TEXT_CLASSES:
            t.take("rows")
            rows = _alternatives(t)
            t.words("right after")
            rule = (what, rows, _alternatives(t))
            apply = lambda p: p.leave_out_after.append(rule)
        else:
            t.fail(f'expected "rows", "score" or a row class such as verse or reading, got {what!r}')
    elif head == "shrink":
        t.words("scores to no less than")
        pct = _number(t, "%", 50, 100)
        t.words("of their size")
        apply = lambda p: setattr(p, "min_size", pct / 100)
    elif head == "let" and t.peek() == "hymns":
        t.words("hymns with no mode use a hymn-sources file in any mode")
        apply = lambda p: setattr(p, "any_mode", True)
    elif head == "let":
        t.words("scores run up to")
        pt = _number(t, "pt", 0, HANG_LIMIT)
        t.words("into the bottom margin to keep their headings")
        apply = lambda p: setattr(p, "max_hang", pt)
    elif head == "accept":
        t.words("gaps before scores too tall to fit")
        apply = lambda p: setattr(p, "accept_tall_gaps", True)
    else:
        t.take("rubric")
        after = t.take()
        t.words("insert hymn")
        key = t.hymn()
        t.words("in mode")
        mode = t.take()
        if not re.fullmatch("[1-8]", mode):
            t.fail(f"mode must be 1 to 8, got {mode!r}")
        t.take("with")
        kind = t.take("byzantine", "western")
        t.take("score")
        url = t.take()
        t.words("and text")
        ins = Insert(after, key, int(mode), kind, url, t.rest())
        apply = lambda p: p.inserts.append(ins)
    t.end()
    return Rule(services, apply)


SOURCES = {"hymn-sources": "LOCAL", **{k: t for t, k in DCS_KIND.items()}, "text": "TEXT"}


def _source(t: _Tokens) -> str:
    tok = t.take().rstrip(",")
    if tok not in SOURCES:
        t.fail(f"expected a source ({', '.join(SOURCES)}), got {tok!r}")
    return SOURCES[tok]


def _alternatives(t: _Tokens) -> frozenset[str]:
    """TOPIC { "or" TOPIC }"""
    items = {t.take()}
    while t.peek() == "or":
        t.take()
        items.add(t.take())
    return frozenset(items)


def _number(t: _Tokens, unit: str, lo: int, hi: int) -> int:
    tok = t.take()
    m = re.fullmatch(rf"(\d+){unit}", tok)
    if not m or not lo <= int(m.group(1)) <= hi:
        t.fail(f"expected a number from {lo} to {hi} written like {hi}{unit}, got {tok!r}")
    return int(m.group(1))


def _selector(t: _Tokens) -> tuple[str, ...]:
    t.take("hymns")
    kind = t.take("whose", "titled", "from")
    if kind == "whose":
        t.words("key contains")
        return "key", t.take()
    if kind == "titled":
        return "titled", t.take()
    start = t.take()
    t.take("until")
    return "section", start, t.take()


def insert_hymns(elements: list[Element], prefs: Prefs) -> list[Element]:
    out = []
    for e in elements:
        out.append(e)
        if not isinstance(e, TextElement):
            continue
        for ins in prefs.inserts:
            if ins.after in e.html:
                out.append(Hymn(row=e.row, cls="hymn", key=ins.key, text=ins.text,
                                html=f"<p class='hymn'>{html.escape(ins.text)}</p>", mode=ins.mode,
                                mode_row=None, media=[MediaLink(ins.kind, ins.url, "", "")]))
                log.info("inserted_hymn: %s after row %d", ins.key, e.row)
    return out


def resolve_all(segments: list[TextElement | HymnGroup], prefs: Prefs, local: LocalSources,
                fetcher: Fetcher) -> list[TextElement | Resolution]:
    items: list[TextElement | Resolution] = []
    sections = [s for s in prefs.notate_only or [] if s[0] == "section"]
    open_ = set()
    title = ""  # html of the designation row since the last hymn
    scored: dict[str, bool] = {}
    for s in segments:
        where = s.html if isinstance(s, TextElement) else s.first.key
        for sec in sections:
            if sec[1] in where:
                open_.add(sec)
            if sec[2] in where:
                open_.discard(sec)
        if isinstance(s, TextElement):
            if s.cls == "designation":
                title = s.html
            items.append(s)
            continue
        key = s.first.key
        holder = prefs.includes_later.get(key)
        if holder and scored.get(holder):
            log.info("covered_by_group: row=%d %s is in the score of %s", s.first.row, key, holder)
            title = ""
            continue
        prefer = prefs.prefer.get(key, prefs.prefer_all)
        if key in prefs.use_file:  # before notate only: naming a file asks for notation
            name, only = prefs.use_file[key]
            r = resolve_group(s, local, fetcher, fixed=local.folder / name, fixed_only=only,
                              prefer=prefer, tiers=prefs.tiers, skip_marks=prefs.skip_marks)
        elif prefs.notate_only is None or any(_matches(sel, key, title, open_)
                                              for sel in prefs.notate_only):
            r = resolve_group(s, local, fetcher, prefer=prefer, tiers=prefs.tiers,
                              skip_marks=prefs.skip_marks)
        else:
            r = text_only(s, "not_in_notate_only", local)
        scored[key] = r.score is not None
        title = ""
        items.append(r)
    return items


def _matches(sel, key: str, title: str, open_: set) -> bool:
    if sel[0] == "key":
        return sel[1] in key
    if sel[0] == "titled":
        return f'|{sel[1]}"' in title  # closing quote of data-key: exact topic, not a prefix
    return sel in open_
