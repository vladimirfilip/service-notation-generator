import logging
import re
from datetime import date

from .errors import InvalidUrlError
from .models import ServiceId

log = logging.getLogger("sng.urlinfo")

URL_RE = re.compile(
    r"^https://dcs\.goarch\.org/goa/dcs/h/s/(\d{4})/(\d{2})/(\d{2})/([a-z0-9]+)/(en|gr-en)/index\.html$"
)

# shortcut: only codes seen on DCS so far; extend as new services are used.
SERVICE_NAMES = {
    "ma": "Matins",
    "ve": "Vespers",
    "li": "Divine Liturgy",
    "co": "Compline",
    "gh": "Great Hours",
}


def parse_url(url: str) -> ServiceId:
    url = url.strip()
    m = URL_RE.match(url)
    if not m:
        raise InvalidUrlError(
            f"Not a DCS service URL: {url!r}. Expected "
            "https://dcs.goarch.org/goa/dcs/h/s/YYYY/MM/DD/<service>/<en|gr-en>/index.html"
        )
    y, mo, d, code, lang = m.groups()
    try:
        day = date(int(y), int(mo), int(d))
    except ValueError as e:
        raise InvalidUrlError(f"Invalid date in URL {url!r}: {e}") from e
    name = SERVICE_NAMES.get(code)
    if name is None:
        log.warning("unmapped_service_code: %r, using it raw in file names", code)
        name = code.upper()
    return ServiceId(url=url, date=day, service_code=code, service_name=name, lang=lang)
