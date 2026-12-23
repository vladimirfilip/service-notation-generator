from dataclasses import dataclass, field
from datetime import date
from typing import Literal

Tier = Literal["LOCAL", "DCS_BYZANTINE", "DCS_WESTERN", "TEXT", "OMITTED"]
TIERS: tuple[Tier, ...] = ("LOCAL", "DCS_BYZANTINE", "DCS_WESTERN", "TEXT", "OMITTED")


@dataclass(frozen=True)
class ServiceId:
    url: str
    date: date
    service_code: str
    service_name: str
    lang: str

    def stem(self) -> str:
        lang = "en"  # output is always English, whatever the source page pairs it with
        return f"{self.date.isoformat()}_{self.service_name.replace(' ', '')}_{lang}"


@dataclass(frozen=True)
class MediaLink:
    kind: Literal["byzantine", "western", "audio"]
    url: str
    composer: str
    item_id: str


@dataclass
class TextElement:
    row: int
    cls: str
    html: str


@dataclass
class Hymn:
    row: int
    cls: str
    key: str
    text: str
    html: str
    mode: int | None
    mode_row: int | None
    media: list[MediaLink] = field(default_factory=list)


@dataclass
class Media:
    row: int
    key: str
    links: list[MediaLink]


Element = TextElement | Hymn | Media


@dataclass
class HymnGroup:
    """One or more hymns sharing a text key, plus the verses between them.

    A single score covers the whole group (e.g. Magnificat refrain + verses)."""
    items: list[TextElement | Hymn]

    @property
    def hymns(self) -> list[Hymn]:
        return [i for i in self.items if isinstance(i, Hymn)]

    @property
    def first(self) -> Hymn:
        return self.hymns[0]


@dataclass
class TierAttempt:
    tier: Tier
    outcome: Literal["hit", "miss", "error", "skipped"]
    reason: str
    detail: dict = field(default_factory=dict)
    ms: int = 0


@dataclass
class Resolution:
    group: HymnGroup
    chosen: Tier
    score: list | None  # list[score.ScorePage] when notation was found
    attempts: list[TierAttempt]
    first_words: str
    expected_local_name: str


@dataclass
class RunSummary:
    status: Literal["completed", "completed_with_warnings", "failed"]
    service: ServiceId | None
    pdf_path: str | None
    log_path: str | None
    report_path: str | None
    counts: dict
    warnings: list[str]
    error: str | None = None
