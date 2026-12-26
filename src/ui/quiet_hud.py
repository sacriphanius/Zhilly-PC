import json
import queue
import sys
import threading
import time
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[1])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from i18n import tr

from PyQt5.QtCore import QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget

THEME_COLORS = {
    "cyber": "#00f0ff",
    "jarvis": "#38bdf8",
    "kitt": "#ff2a2a",
    "matrix": "#00ff66",
    "anime": "#ff7eb6",
    "netrunner": "#ff0055",
    "hal": "#ff1e1e",
    "pipboy": "#ffb000",
    "stealth": "#cbd5e1",
    "classic": "#00f0ff",
}


class QuietHudWidget(QWidget):
    def __init__(self, initial_theme: str = "cyber") -> None:
        super().__init__()
        self._theme = initial_theme if initial_theme in THEME_COLORS else "cyber"
        self._text = tr(
            "Sakin Mod aktif — yanıtlar burada sessizce gösterilir.",
            "Quiet Mode active — replies appear here silently.",
        )
        self._pages: list[str] = [self._text]
        self._page_idx = 0
        self._last_page_switch = time.monotonic()
        self._hovered = False
        self._opacity = 0.0
        self._copied_until = 0.0
        self._cmds: "queue.Queue[str]" = queue.Queue()

        screen = QApplication.primaryScreen().availableGeometry()
        self._w = max(520, min(980, int(screen.width() * 0.72)))
        self._h = 64

        self.setWindowTitle("Zhilly Sakin Mod")
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.resize(self._w, self._h)
        x = screen.left() + (screen.width() - self._w) // 2
        y = screen.top() + 12
        self.move(x, y)

        self._repaginate()
        threading.Thread(target=self._stdin_reader, daemon=True).start()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(60)

    def _stdin_reader(self) -> None:
        for line in sys.stdin:
            self._cmds.put(line.rstrip("\n"))
        self._cmds.put("__quit__")

    def _repaginate(self) -> None:
        font = QFont("Sans", 10)
        fm = QFontMetrics(font)
        max_w = self._w - 170
        words = self._text.replace("\n", " ").split()
        if not words:
            self._pages = [""]
            self._page_idx = 0
            return
        lines: list[str] = []
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            if fm.horizontalAdvance(cand) <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        pages = []
        for i in range(0, len(lines), 2):
            pages.append("\n".join(lines[i : i + 2]))
        self._pages = pages or [""]
        self._page_idx = 0
        self._last_page_switch = time.monotonic()

    def _on_tick(self) -> None:
        changed = False
        try:
            while True:
                cmd = self._cmds.get_nowait()
                if cmd == "__quit__":
                    QApplication.quit()
                    return
                if cmd.startswith("show:"):
                    payload = cmd.split(":", 1)[1]
                    try:
                        self._text = str(json.loads(payload))
                    except Exception:
                        self._text = payload
                    self._repaginate()
                    if not self.isVisible():
                        self._opacity = 0.05
                        self.setWindowOpacity(self._opacity)
                    self.show()
                    changed = True
                elif cmd.startswith("theme:"):
                    t_key = cmd.split(":", 1)[1].strip().lower()
                    if t_key in THEME_COLORS:
                        self._theme = t_key
                        changed = True
                elif cmd == "hide":
                    self.hide()
        except queue.Empty:
            pass

        if self.isVisible() and self._opacity < 1.0:
            self._opacity = min(1.0, self._opacity + 0.16)
            self.setWindowOpacity(self._opacity)
            changed = True

        if len(self._pages) > 1 and not self._hovered:
            now = time.monotonic()
            if (now - self._last_page_switch) >= 4.5:
                self._page_idx = (self._page_idx + 1) % len(self._pages)
                self._last_page_switch = now
                changed = True

        if changed or self.isVisible():
            self.update()

    def enterEvent(self, _event) -> None:
        self._hovered = True

    def leaveEvent(self, _event) -> None:
        self._hovered = False

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            x, y = event.x(), event.y()
            if x >= self._w - 30 and y <= 28:
                self.hide()
                print("HUD_CLOSED", flush=True)
            elif self._w - 86 <= x < self._w - 32 and y <= 28:
                QApplication.clipboard().setText(self._text)
                self._copied_until = time.monotonic() + 1.5
                self.update()
            elif len(self._pages) > 1 and y >= 28 and 10 <= x <= 34:
                self._page_idx = (self._page_idx - 1) % len(self._pages)
                self._last_page_switch = time.monotonic()
                self.update()
            elif len(self._pages) > 1 and y >= 28 and 96 <= x <= 120:
                self._page_idx = (self._page_idx + 1) % len(self._pages)
                self._last_page_switch = time.monotonic()
                self.update()
            elif len(self._pages) > 1:
                self._page_idx = (self._page_idx + 1) % len(self._pages)
                self._last_page_switch = time.monotonic()
                self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        neon = QColor(THEME_COLORS.get(self._theme, "#00f0ff"))
        glow = QColor(neon)
        glow.setAlpha(65)

        w, h = self._w, self._h
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(11, 18, 32, 222))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 10, 10)

        p.setPen(QPen(glow, 3.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 10, 10)

        p.setPen(QPen(neon, 1.4))
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 10, 10)

        p.setPen(neon)
        p.setFont(QFont("Sans", 8, QFont.Bold))
        p.drawText(QRectF(12, 6, 110, 20), Qt.AlignLeft | Qt.AlignVCenter, tr("ZHILLY • SAKİN", "ZHILLY • QUIET"))

        if len(self._pages) > 1:
            p.setPen(neon)
            p.setFont(QFont("Sans", 9, QFont.Bold))
            p.drawText(QRectF(10, 30, 22, 22), Qt.AlignCenter, "<")
            p.drawText(QRectF(96, 30, 22, 22), Qt.AlignCenter, ">")
            p.setPen(QColor("#94a3b8"))
            p.setFont(QFont("Sans", 8))
            p.drawText(
                QRectF(32, 30, 64, 22),
                Qt.AlignCenter,
                f"{self._page_idx + 1}/{len(self._pages)}",
            )

        p.setPen(QColor("#f1f5f9"))
        p.setFont(QFont("Sans", 10))
        page_text = self._pages[self._page_idx] if self._pages else ""
        p.drawText(
            QRectF(126, 8, w - 218, h - 16),
            Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap,
            page_text,
        )

        copied = time.monotonic() < self._copied_until
        p.setPen(QPen(neon if copied else QColor("#475569"), 1.0))
        p.setBrush(QColor(15, 23, 42, 200))
        p.drawRoundedRect(QRectF(w - 86, 6, 52, 20), 4, 4)
        p.setPen(neon if copied else QColor("#cbd5e1"))
        p.setFont(QFont("Sans", 7, QFont.Bold))
        p.drawText(
            QRectF(w - 86, 6, 52, 20),
            Qt.AlignCenter,
            tr("Kopyalandı", "Copied") if copied else tr("Kopyala", "Copy"),
        )

        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Sans", 10, QFont.Bold))
        p.drawText(QRectF(w - 28, 6, 20, 20), Qt.AlignCenter, "×")


def main() -> None:
    app = QApplication(sys.argv)
    theme = sys.argv[1] if len(sys.argv) > 1 else "cyber"
    win = QuietHudWidget(initial_theme=theme)
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
