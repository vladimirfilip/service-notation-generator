import logging
import re
import unicodedata
from pathlib import Path

from ..errors import NotationError

log = logging.getLogger("sng.local")

NAME_RE = re.compile(r"^(.*\S)\s+-\s+Mode\s+([1-8])$", re.IGNORECASE)


def words(text: str) -> list[str]:
    """Words of text with DCS markers, quotes and punctuation removed, case kept."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[‘’ʼ'`]", "", text)  # apostrophes join: "humanity’s" -> "humanitys"
    text = re.sub(r"[^\w\s]", " ", text)  # '*', commas, curly double quotes, ...
    return text.split()


def first_words(text: str, n: int = 5) -> str:
    return " ".join(words(text)[:n])


class LocalSources:
    """n_words: how many first words of a hymn name its file ("name hymn-sources files by").
    any_mode: a hymn with no mode on the page matches a file in any mode, if only one does."""

    def __init__(self, folder: Path, n_words: int = 5, any_mode: bool = False):
        self.folder, self.n_words, self.any_mode = folder, n_words, any_mode
        self.index: dict[tuple[str, int], list[Path]] = {}
        if not folder.is_dir():
            log.warning("hymn_sources_missing: %s does not exist; LOCAL tier will always miss", folder)
            return
        for p in sorted(folder.iterdir()):
            if p.suffix.lower() != ".pdf":
                log.warning("hymn_sources_ignored: %s is not a .pdf", p.name)
                continue
            m = NAME_RE.match(p.stem)
            if not m:
                log.warning("hymn_sources_bad_name: %r does not match '<first %d words> - Mode N.pdf'", p.name, n_words)
                continue
            key = (" ".join(words(m.group(1))).lower(), int(m.group(2)))
            self.index.setdefault(key, []).append(p)
        log.info("hymn-sources: %d usable file(s) in %s", sum(map(len, self.index.values())), folder)

    def first_words(self, text: str) -> str:
        return first_words(text, self.n_words)

    def expected_name(self, text: str, mode: int | None) -> str:
        return f"{self.first_words(text)} - Mode {mode or 'N'}.pdf"

    def find(self, text: str, mode: int | None) -> tuple[bytes, Path] | None:
        """None = no file. Raises NotationError if ambiguous or unreadable.

        mode None (page gives none, e.g. Cherubic Hymn): any mode if any_mode, if only one file matches."""
        w = self.first_words(text).lower()
        if mode is None and not self.any_mode:
            return None
        if mode is None:
            paths = [p for (fw, _), ps in self.index.items() if fw == w for p in ps]
        else:
            paths = self.index.get((w, mode), [])
        if not paths:
            return None
        if len(paths) > 1:
            raise NotationError("ambiguous_local", ", ".join(p.name for p in paths))
        try:
            data = paths[0].read_bytes()
        except OSError as e:
            raise NotationError("unreadable_local", f"{paths[0]}: {e}") from e
        return data, paths[0]
