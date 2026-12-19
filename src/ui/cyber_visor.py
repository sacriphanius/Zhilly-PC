import json
import math
import queue
import sys
import threading
import time
from pathlib import Path

from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu, QWidget

POS_FILE = Path.home() / ".config" / "xiaozhi-cardputer" / "eyes_pos.json"

EMOTION_COLORS = {
    "angry": "#ff2a6d",
    "sad": "#8b5cf6",
    "crying": "#8b5cf6",
    "cry": "#8b5cf6",
    "shocked": "#facc15",
    "surprised": "#facc15",
    "happy": "#00f0ff",
    "confused": "#38bdf8",
    "winking": "#05d9e8",
}


class CyberVisorWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._w = 148
        self._h = 60
        self._state = "standby"
        self._emotion: str | None = None
        self._level: float = 0.0
        self._smooth_level: float = 0.0
        self._idle_sound_on: bool = True
        self._idle_peek_until: float = 0.0
        self._transfer_pct: int | None = None
        self._transfer_label: str = ""
        self._transfer_until: float = 0.0
        self._thinking_label: str = "DÜŞÜNÜYOR"
        self._thinking_since: float = 0.0
        self._drag_start: QPoint | None = None
        self._win_start: QPoint | None = None
        self._moved = False
        self._cmds: "queue.Queue[str]" = queue.Queue()

        self.setWindowTitle("Zhilly")
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(self._w, self._h)

        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.right() - self._w - 20
        y = screen.bottom() - self._h - 20
        try:
            saved = json.loads(POS_FILE.read_text(encoding="utf-8"))
            x = max(0, min(int(saved["x"]), screen.right() - self._w))
            y = max(0, min(int(saved["y"]), screen.bottom() - self._h))
        except Exception:
            pass
        self.move(x, y)

        threading.Thread(target=self._stdin_reader, daemon=True).start()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(33)

    def _stdin_reader(self) -> None:
        for line in sys.stdin:
            self._cmds.put(line.strip())
        self._cmds.put("__quit__")

    def _on_tick(self) -> None:
        try:
            while True:
                cmd = self._cmds.get_nowait()
                if cmd == "__quit__":
                    QApplication.quit()
                    return
                if cmd.startswith("emotion:"):
                    self._emotion = cmd.split(":", 1)[1].strip().lower()
                elif cmd == "clear_emotion":
                    self._emotion = None
                elif cmd.startswith("level:"):
                    try:
                        self._level = max(0.0, min(1.0, float(cmd.split(":", 1)[1])))
                    except ValueError:
                        pass
                elif cmd == "idle_peek":
                    self._idle_peek_until = time.monotonic() + 1.1
                elif cmd == "idle_sound:on":
                    self._idle_sound_on = True
                elif cmd == "idle_sound:off":
                    self._idle_sound_on = False
                elif cmd.startswith("transfer:"):
                    parts = cmd.split(":", 2)
                    try:
                        pct = max(0, min(100, int(parts[1])))
                    except (IndexError, ValueError):
                        pct = 0
                    self._transfer_pct = pct
                    self._transfer_label = parts[2] if len(parts) > 2 else ""
                    self._transfer_until = time.monotonic() + (1.8 if pct >= 100 else 15.0)
                elif cmd == "transfer_clear":
                    self._transfer_pct = None
                    self._transfer_label = ""
                elif cmd.startswith("activity:"):
                    lbl = cmd.split(":", 1)[1].strip()
                    self._thinking_label = lbl or "DÜŞÜNÜYOR"
                    if self._thinking_since == 0.0:
                        self._thinking_since = time.monotonic()
                elif cmd == "activity_clear":
                    self._thinking_label = "DÜŞÜNÜYOR"
                    self._thinking_since = 0.0
                elif cmd in ("standby", "active_listen", "active_thinking", "active_speaking"):
                    if cmd == "active_thinking" and self._state != "active_thinking":
                        self._thinking_since = time.monotonic()
                        if not self._thinking_label:
                            self._thinking_label = "DÜŞÜNÜYOR"
                    elif cmd != "active_thinking":
                        self._thinking_since = 0.0
                        self._thinking_label = "DÜŞÜNÜYOR"
                    self._state = cmd
                    if cmd == "standby":
                        self._emotion = None
                        self._level = 0.0
        except queue.Empty:
            pass
        self._smooth_level += (self._level - self._smooth_level) * 0.45
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_start = event.globalPos()
            self._win_start = self.pos()
            self._moved = False
        elif event.button() == Qt.RightButton:
            self._show_menu(event.globalPos())

    def mouseMoveEvent(self, event) -> None:
        if self._drag_start is not None and self._win_start is not None:
            delta = event.globalPos() - self._drag_start
            if self._moved or abs(delta.x()) > 5 or abs(delta.y()) > 5:
                self._moved = True
                self.move(self._win_start + delta)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            if self._moved:
                try:
                    POS_FILE.parent.mkdir(parents=True, exist_ok=True)
                    POS_FILE.write_text(json.dumps({"x": self.x(), "y": self.y()}), encoding="utf-8")
                except Exception:
                    pass
            else:
                print("CLICK", flush=True)
            self._drag_start = None
            self._win_start = None

    def _show_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #0b1220; color: #e2e8f0; border: 1px solid #00f0ff; }"
            "QMenu::item:selected { background-color: #0e7490; }"
        )
        act_toggle = menu.addAction("Dinle / Uyut")
        lbl_idle = "Boşta Sesler: Açık" if self._idle_sound_on else "Boşta Sesler: Kapalı"
        act_idle = menu.addAction(lbl_idle)
        act_term = menu.addAction("Terminali Gizle / Göster")
        act_hide = menu.addAction("Gözleri Gizle")
        mesh_menu = menu.addMenu("Zhilly Mesh (Ağ)")
        act_mesh_scan = mesh_menu.addAction("Ağdaki Cihazları Tara")
        act_mesh_name = mesh_menu.addAction("Cihaz Adını Değiştir...")
        act_mesh_wake = mesh_menu.addAction("Uyandırma Kelimesini Değiştir...")
        act_mesh_key = mesh_menu.addAction("Ağ Anahtarını Ayarla...")
        act_mesh_vis = mesh_menu.addAction("Ağda Görünürlüğü Aç / Kapat")
        menu.addSeparator()
        act_quit = menu.addAction("Çıkış")
        chosen = menu.exec_(pos)
        if chosen == act_toggle:
            print("CLICK", flush=True)
        elif chosen == act_idle:
            self._idle_sound_on = not self._idle_sound_on
            print("TOGGLE_IDLE_SOUND", flush=True)
        elif chosen == act_term:
            print("TOGGLE_TERMINAL", flush=True)
        elif chosen == act_hide:
            print("HIDE", flush=True)
            QApplication.quit()
        elif chosen == act_mesh_scan:
            print("MESH_SCAN", flush=True)
        elif chosen == act_mesh_name:
            val, ok = QInputDialog.getText(self, "Zhilly Mesh", "Yeni cihaz adı:")
            if ok and val.strip():
                print(f"MESH_SET_NAME:{val.strip()}", flush=True)
        elif chosen == act_mesh_wake:
            val, ok = QInputDialog.getText(
                self,
                "Zhilly Uyandırma",
                "Yeni uyandırma kelimesi (varsayılan: zilli):",
            )
            if ok and val.strip():
                print(f"MESH_SET_WAKE:{val.strip()}", flush=True)
        elif chosen == act_mesh_key:
            val, ok = QInputDialog.getText(
                self,
                "Zhilly Mesh Güvenlik",
                "Ortak ağ anahtarı (Mesh Key):",
                QLineEdit.Password,
            )
            if ok and val.strip():
                print(f"MESH_SET_KEY:{val.strip()}", flush=True)
        elif chosen == act_mesh_vis:
            print("MESH_TOGGLE_VISIBLE", flush=True)
        elif chosen == act_quit:
            print("QUIT", flush=True)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = time.monotonic()

        base_hex = EMOTION_COLORS.get(self._emotion or "", "#00f0ff")
        if self._state == "standby":
            base_hex = "#38bdf8"
        neon = QColor(base_hex)
        glow = QColor(base_hex)
        glow.setAlpha(70 if self._state == "standby" else 110)

        w, h = self._w, self._h
        pad = 4
        br = 10


        for alpha, width in ((55, 5.0), (220 if self._state != "standby" else 140, 2.0)):
            c = QColor(neon)
            c.setAlpha(alpha)
            p.setPen(QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            path = QPainterPath()

            path.moveTo(pad, pad + br)
            path.lineTo(pad, pad)
            path.lineTo(pad + br, pad)

            path.moveTo(w - pad - br, pad)
            path.lineTo(w - pad, pad)
            path.lineTo(w - pad, pad + br)

            path.moveTo(pad, h - pad - br)
            path.lineTo(pad, h - pad)
            path.lineTo(pad + br, h - pad)

            path.moveTo(w - pad - br, h - pad)
            path.lineTo(w - pad, h - pad)
            path.lineTo(w - pad, h - pad - br)
            p.drawPath(path)

        cy = h / 2.0
        if self._transfer_pct is not None and t > self._transfer_until:
            self._transfer_pct = None
            self._transfer_label = ""

        if self._transfer_pct is not None:
            pct = self._transfer_pct
            bar_x, bar_y, bar_w, bar_h = 14.0, cy + 2.0, w - 28.0, 10.0
            fill_w = max(4.0, bar_w * (pct / 100.0)) if pct > 0 else 0.0
            p.setPen(QPen(neon, 1.2))
            p.setBrush(QColor(11, 18, 32, 180))
            p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 4, 4)
            if fill_w > 0:
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(bar_x, bar_y - 1, fill_w, bar_h + 2), 4, 4)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(bar_x + 1, bar_y + 1, max(2.0, fill_w - 2), bar_h - 2), 3, 3)
            p.setPen(QColor("#e2e8f0"))
            p.setFont(QFont("Sans", 8, QFont.Bold))
            lbl = (self._transfer_label[:12] + "..") if len(self._transfer_label) > 14 else self._transfer_label
            header = f"{lbl} {pct}%".strip()
            p.drawText(QRectF(8, 8, w - 16, 18), Qt.AlignCenter, header)
            return

        if self._state == "standby":
            if t < self._idle_peek_until:
                dx = math.sin((self._idle_peek_until - t) * 7.0) * 6.0
                for ex in (w * 0.34 + dx, w * 0.66 + dx):
                    p.setPen(Qt.NoPen)
                    p.setBrush(glow)
                    p.drawRoundedRect(QRectF(ex - 14, cy - 7, 28, 14), 6, 6)
                    p.setBrush(neon)
                    p.drawRoundedRect(QRectF(ex - 12, cy - 5, 24, 10), 4, 4)
            else:
                pulse = 110 + int(45 * math.sin(t * 2.0))
                c = QColor(neon)
                c.setAlpha(pulse)
                for ex in (w * 0.34, w * 0.66):
                    p.setPen(Qt.NoPen)
                    p.setBrush(glow)
                    p.drawRoundedRect(QRectF(ex - 14, cy - 4, 28, 8), 4, 4)
                    p.setBrush(c)
                    p.drawRoundedRect(QRectF(ex - 12, cy - 2, 24, 4), 2, 2)

        elif self._state == "active_listen":
            blink = (t % 3.8) > 3.66
            eh = 3.0 if blink else 18.0
            for ex in (w * 0.34, w * 0.66):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy - eh / 2 - 2, 28, eh + 4), 7, 7)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(ex - 12, cy - eh / 2, 24, eh), 6, 6)

        elif self._state == "active_thinking":
            elapsed = max(0, int(t - (self._thinking_since or t)))
            lbl = (self._thinking_label[:12] + "..") if len(self._thinking_label) > 14 else self._thinking_label
            bar_x, bar_y, bar_w, bar_h = 14.0, cy + 4.0, w - 28.0, 7.0

            p.setPen(QPen(QColor("#00f0ff"), 1.0))
            p.setBrush(QColor(11, 18, 32, 175))
            p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 3.5, 3.5)

            pulse_w = 34.0
            pos_norm = 0.5 + 0.5 * math.sin(t * 4.2)
            px = bar_x + 1.0 + pos_norm * max(1.0, bar_w - pulse_w - 2.0)

            grad = QLinearGradient(px, bar_y, px + pulse_w, bar_y)
            grad.setColorAt(0.0, QColor(0, 240, 255, 40))
            grad.setColorAt(0.35, QColor(0, 240, 255, 235))
            grad.setColorAt(0.65, QColor(255, 42, 133, 235))
            grad.setColorAt(1.0, QColor(255, 42, 133, 40))

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 42, 133, 55))
            p.drawRoundedRect(QRectF(px - 2, bar_y - 1.5, pulse_w + 4, bar_h + 3), 4, 4)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(px, bar_y + 1, pulse_w, bar_h - 2), 2.5, 2.5)

            p.setPen(QColor("#e2e8f0"))
            p.setFont(QFont("Sans", 8, QFont.Bold))
            p.drawText(QRectF(8, 8, w - 16, 18), Qt.AlignCenter, f"{lbl} {elapsed}s")

        else:
            num_bars = 13
            bar_w = 4.0
            gap = 4.0
            total_w = num_bars * bar_w + (num_bars - 1) * gap
            start_x = (w - total_w) / 2.0
            mid = (num_bars - 1) / 2.0
            lvl = max(0.38, self._smooth_level)
            p.setPen(Qt.NoPen)
            for i in range(num_bars):
                dist_norm = 1.0 - abs(i - mid) / (mid + 0.5)
                wave = 0.45 + 0.55 * abs(math.sin(t * 14.0 + i * 0.85))
                bh = max(4.0, 36.0 * dist_norm * lvl * wave)
                bx = start_x + i * (bar_w + gap)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(bx - 1, cy - bh / 2 - 1, bar_w + 2, bh + 2), 2.5, 2.5)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(bx, cy - bh / 2, bar_w, bh), 2, 2)


def main() -> None:
    app = QApplication(sys.argv)
    win = CyberVisorWidget()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
