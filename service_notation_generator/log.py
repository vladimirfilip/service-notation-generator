import logging

FMT = logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(name)-12s %(message)s", "%Y-%m-%d %H:%M:%S")
WATCHED = ("sng", "weasyprint")  # weasyprint logs missing images/fonts as warnings


class Collector(logging.Handler):
    """Keeps WARNING+ messages of a run so the summary and report can list them."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record):
        self.messages.append(f"{record.levelname} {record.name}: {record.getMessage().splitlines()[0]}")


def attach(handler: logging.Handler, level=logging.DEBUG):
    if handler.formatter is None:
        handler.setFormatter(FMT)
    if handler.level == logging.NOTSET:
        handler.setLevel(level)
    for name in WATCHED:
        lg = logging.getLogger(name)
        lg.setLevel(logging.DEBUG if name == "sng" else logging.WARNING)
        lg.addHandler(handler)


def detach(handler: logging.Handler):
    for name in WATCHED:
        logging.getLogger(name).removeHandler(handler)
