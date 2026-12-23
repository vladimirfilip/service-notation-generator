import json
import logging
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import log as logsetup
from . import preferences
from .errors import GeneratorError
from .fetch import Fetcher
from .group import build_segments
from .models import TIERS, Resolution, RunSummary, ServiceId
from .parse import parse_service
from .render import load_site_css, render_document
from .sources.local import LocalSources
from .urlinfo import parse_url

log = logging.getLogger("sng.pipeline")

ROOT = Path(__file__).resolve().parent.parent


def run(url: str, out_dir: Path = ROOT / "output", sources_dir: Path = ROOT / "hymn-sources",
        fetcher: Fetcher | None = None, extra_handler: logging.Handler | None = None,
        prefs_path: Path = ROOT / "preferences.txt") -> RunSummary:
    """Generate the service PDF. Never raises: every outcome is in the returned summary."""
    fetcher = fetcher or Fetcher()
    collector = logsetup.Collector()
    handlers = [collector] + ([extra_handler] if extra_handler else [])
    for h in handlers:
        logsetup.attach(h)
    sid: ServiceId | None = None
    paths = {}
    resolutions: list[Resolution] = []
    started = datetime.now()
    status, error = "failed", None
    try:
        sid = parse_url(url)
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = {ext: out_dir / f"{sid.stem()}{ext}" for ext in (".pdf", ".log", ".report.json")}
        fh = logging.FileHandler(paths[".log"], mode="w", encoding="utf-8")
        handlers.append(fh)
        logsetup.attach(fh)
        log.info("run start: %s -> %s", url, paths[".pdf"])
        if paths[".pdf"].exists():
            log.info("existing %s will be overwritten", paths[".pdf"].name)

        resolutions = _generate(sid, paths[".pdf"], sources_dir, fetcher, prefs_path)
        status = "completed_with_warnings" if collector.messages else "completed"
    except GeneratorError as e:
        error = f"{type(e).__name__}: {e}"
        log.error("run failed: %s", error)
    except Exception as e:  # a bug: report it loudly rather than lose it in a thread
        error = f"unexpected {type(e).__name__}: {e}"
        log.exception("run failed with unexpected error")
    counts = {t: sum(r.chosen == t for r in resolutions) for t in TIERS}
    counts["warnings"] = len(collector.messages)
    log.info("run %s: %s", status.replace("_", " "),
             ", ".join(f"{k}={v}" for k, v in counts.items()))
    if paths and not _write_report(paths[".report.json"], sid, started, status, error, counts,
                                   resolutions, collector.messages) and status == "completed":
        status = "completed_with_warnings"
    for h in handlers:
        logsetup.detach(h)
        if isinstance(h, logging.FileHandler):
            h.close()
    return RunSummary(
        status=status, service=sid,
        pdf_path=str(paths[".pdf"]) if status != "failed" else None,
        log_path=str(paths[".log"]) if paths else None,
        report_path=str(paths[".report.json"]) if paths else None,
        counts=counts, warnings=collector.messages, error=error,
    )


def _generate(sid: ServiceId, pdf_path: Path, sources_dir: Path, fetcher: Fetcher,
              prefs_path: Path) -> list[Resolution]:
    prefs = preferences.load(prefs_path).for_service(sid.service_code)  # bad rule file fails before any fetch
    page = parse_service(fetcher.get_text(sid.url), prefs.leave_out_keys, prefs.leave_out_after,
                         prefs.hymn_classes)
    elements = preferences.insert_hymns(page, prefs)
    segments = build_segments(elements, prefs.includes_rows, prefs.includes_next, prefs.group_repeats,
                              prefs.between_classes)
    local = LocalSources(sources_dir, prefs.n_words, prefs.any_mode)
    css = load_site_css(fetcher)
    items = preferences.resolve_all(segments, prefs, local, fetcher)
    render_document(items, css, fetcher, pdf_path, prefs.min_size, prefs.max_hang, prefs.accept_tall_gaps,
                    prefs.mark_text)
    return [i for i in items if isinstance(i, Resolution)]


def _write_report(path, sid, started, status, error, counts, resolutions, warnings):
    hymns = []
    for r in resolutions:
        h = r.group.first
        hymns.append({
            "row": h.row, "key": h.key, "class": h.cls, "mode": h.mode, "mode_from_row": h.mode_row,
            "first_words": r.first_words, "expected_local_name": r.expected_local_name,
            "group_rows": [i.row for i in r.group.items], "chosen": r.chosen,
            "attempts": [asdict(a) for a in r.attempts],
            "media_available": [asdict(m) for m in h.media],
        })
    report = {
        "service": {"url": sid.url, "date": sid.date.isoformat(), "service": sid.service_name,
                    "lang": sid.lang},
        "started": started.isoformat(timespec="seconds"),
        "finished": datetime.now().isoformat(timespec="seconds"),
        "status": status, "error": error, "counts": counts, "hymns": hymns, "warnings": warnings,
    }
    try:
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except OSError as e:
        log.error("could not write report %s: %s", path, e)
        return False
