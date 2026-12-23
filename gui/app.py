import html
import logging
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (QApplication, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QSplitter, QTabWidget, QVBoxLayout, QWidget)

from gui.highlight import LOG, PREFS, Highlighter
from service_notation_generator.pipeline import ROOT, run

COLORS = {logging.WARNING: "#b36b00", logging.ERROR: "#c00", logging.CRITICAL: "#c00"}


class LogBridge(QObject):
    line = Signal(int, str)


class SignalHandler(logging.Handler):
    """Forwards log records from the worker thread to the GUI thread."""

    def __init__(self, bridge: LogBridge):
        super().__init__(logging.INFO)
        self.bridge = bridge

    def emit(self, record):
        self.bridge.line.emit(record.levelno, self.format(record))


class Worker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, url: str, sources: Path, prefs: Path, handler: logging.Handler):
        super().__init__()
        self.url, self.sources, self.prefs, self.handler = url, sources, prefs, handler

    def run(self):
        try:
            self.done.emit(run(self.url, sources_dir=self.sources, prefs_path=self.prefs,
                               extra_handler=self.handler))
        except Exception:  # run() should never raise; if it does, show it rather than lose it
            self.failed.emit(traceback.format_exc())


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Service Notation Generator")
        self.resize(1300, 850)
        self.worker = None
        self.last_summary = None

        self.url = QLineEdit(placeholderText="https://dcs.goarch.org/goa/dcs/h/s/YYYY/MM/DD/ma/en/index.html")
        self.url.returnPressed.connect(self.generate)
        self.go = QPushButton("Generate", clicked=self.generate)
        top = QHBoxLayout()
        top.addWidget(QLabel("DCS service URL:"))
        top.addWidget(self.url, 1)
        top.addWidget(self.go)

        # Same defaults as the command line's --sources and --prefs; the last choice is remembered.
        self.settings = QSettings("service-notation-generator", "gui")
        self.sources = QLineEdit(self.settings.value("sources", str(ROOT / "hymn-sources")))
        self.prefs = QLineEdit(self.settings.value("prefs", str(ROOT / "preferences.txt")))
        paths = QGridLayout()
        paths.addWidget(QLabel("Hymn sources folder:"), 0, 0)
        paths.addWidget(self.sources, 0, 1)
        paths.addWidget(QPushButton("Browse...", clicked=self._pick_sources), 0, 2)
        paths.addWidget(QLabel("Preferences file:"), 1, 0)
        paths.addWidget(self.prefs, 1, 1)
        paths.addWidget(QPushButton("Browse...", clicked=self._pick_prefs), 1, 2)

        self.log = QPlainTextEdit(readOnly=True)
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log.setStyleSheet("font-family: monospace; font-size: 9pt;")
        self.log_colors = Highlighter(self.log, LOG)
        self.summary = QLabel("No run yet.")
        self.summary.setWordWrap(True)
        log_box = QWidget()
        lv = QVBoxLayout(log_box)
        lv.setContentsMargins(0, 0, 0, 0)
        tabs = QTabWidget()
        tabs.addTab(self.log, "Log")
        # The rules as read when the PDF was generated; later edits to the file don't show here.
        self.prefs_used = QPlainTextEdit("No run yet.", readOnly=True)
        self.prefs_used.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.prefs_used.setStyleSheet("font-family: monospace; font-size: 9pt;")
        self.prefs_colors = Highlighter(self.prefs_used, PREFS)
        tabs.addTab(self.prefs_used, "Preferences used")
        lv.addWidget(tabs, 1)
        lv.addWidget(self.summary)

        self.doc = QPdfDocument(self)
        self.view = QPdfView()
        self.view.setDocument(self.doc)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.pdf_label = QLabel("")
        self.open_dir = QPushButton("Open output folder", clicked=lambda: self._open(ROOT / "output"))
        self.open_log = QPushButton("Open log", enabled=False,
                                    clicked=lambda: self._open(Path(self.last_summary.log_path)))
        bar = QHBoxLayout()
        bar.addWidget(self.pdf_label, 1)
        bar.addWidget(self.open_log)
        bar.addWidget(self.open_dir)
        pdf_box = QWidget()
        pv = QVBoxLayout(pdf_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.addLayout(bar)
        pv.addWidget(self.view, 1)

        split = QSplitter()
        split.addWidget(log_box)
        split.addWidget(pdf_box)
        split.setSizes([550, 750])

        root = QWidget()
        v = QVBoxLayout(root)
        v.addLayout(top)
        v.addLayout(paths)
        v.addWidget(split, 1)
        self.setCentralWidget(root)

        self.bridge = LogBridge()
        self.bridge.line.connect(self.append_log)
        self.handler = SignalHandler(self.bridge)

    def _pick_sources(self):
        d = QFileDialog.getExistingDirectory(self, "Hymn sources folder", self.sources.text())
        if d:
            self.sources.setText(d)

    def _pick_prefs(self):
        f, _ = QFileDialog.getOpenFileName(self, "Preferences file", self.prefs.text(),
                                           "Text files (*.txt);;All files (*)")
        if f:
            self.prefs.setText(f)

    def _open(self, path: Path):
        if not path.exists():
            QMessageBox.warning(self, "Not found", f"{path} does not exist yet.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def append_log(self, level: int, text: str):
        color = COLORS.get(level)
        body = html.escape(text).replace("\n", "<br>").replace(" ", "&nbsp;")
        self.log.appendHtml(f'<span style="color:{color}">{body}</span>' if color else body)

    def generate(self):
        if self.worker and self.worker.isRunning():
            return
        url = self.url.text().strip()
        if not url:
            return
        sources, prefs = Path(self.sources.text().strip()), Path(self.prefs.text().strip())
        self.settings.setValue("sources", str(sources))
        self.settings.setValue("prefs", str(prefs))
        try:
            self.prefs_used.setPlainText(f"# {prefs}\n\n{prefs.read_text(encoding='utf-8')}")
        except OSError as e:  # the run reports it too; show why the tab is empty
            self.prefs_used.setPlainText(f"# Cannot read {prefs}: {e}")
        self.log.clear()
        self.summary.setText("Running...")
        self.go.setEnabled(False)
        self.doc.close()  # release the file so the new run can overwrite it
        self.worker = Worker(url, sources, prefs, self.handler)
        self.worker.done.connect(self.finished)
        self.worker.failed.connect(self.crashed)
        self.worker.start()

    def finished(self, s):
        self.go.setEnabled(True)
        counts = ", ".join(f"{k}: {v}" for k, v in s.counts.items())
        if s.status == "failed":
            self.summary.setText(f"<b style='color:#c00'>FAILED</b>: {html.escape(s.error or '')}")
            self._show_previous()
            QMessageBox.critical(self, "Generation failed", s.error or "unknown error")
            if s.log_path:
                self.last_summary = s
                self.open_log.setEnabled(True)
            return
        self.last_summary = s
        self.open_log.setEnabled(True)
        warn = s.status == "completed_with_warnings"
        self.summary.setText(
            (f"<b style='color:#b36b00'>Completed with {len(s.warnings)} warning(s)</b>"
             if warn else "<b style='color:#080'>Completed</b>") + f" &middot; {counts}")
        self.doc.load(s.pdf_path)
        self.pdf_label.setText(Path(s.pdf_path).name)

    def _show_previous(self):
        prev = self.last_summary
        if prev and prev.pdf_path and Path(prev.pdf_path).exists():
            self.doc.load(prev.pdf_path)
            self.pdf_label.setText(f"<span style='color:#c00'>STALE (previous run):</span> {Path(prev.pdf_path).name}")
        else:
            self.pdf_label.setText("")

    def crashed(self, tb: str):
        self.go.setEnabled(True)
        self.append_log(logging.ERROR, tb)
        self.summary.setText("<b style='color:#c00'>CRASHED</b>, see log panel")
        self._show_previous()
        QMessageBox.critical(self, "Unexpected error", tb)


def main():
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
