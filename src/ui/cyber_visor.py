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
THEME_FILE = Path.home() / ".config" / "zhilly-pc" / "visor_theme.json"

VISOR_THEMES = [
    ("cyber", "Cyber Visor"),
    ("jarvis", "JARVIS / Arc Reactor"),
    ("kitt", "KITT / Synthwave"),
    ("matrix", "Matrix / Retro CRT"),
    ("anime", "Anime / Kawaii Bot"),
    ("stealth", "Stealth / Ghost"),
    ("classic", "Classic Sprite"),
]

THEME_COLORS = {
    "cyber": "#00f0ff",
    "jarvis": "#38bdf8",
    "kitt": "#ff2a2a",
    "matrix": "#00ff66",
    "anime": "#ff7eb6",
    "stealth": "#cbd5e1",
}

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
        self._theme: str = self._load_theme()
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

    @staticmethod
    def _load_theme() -> str:
        if len(sys.argv) > 1 and sys.argv[1] in THEME_COLORS:
            return sys.argv[1]
        try:
            data = json.loads(THEME_FILE.read_text(encoding="utf-8"))
            t = str(data.get("theme") or "cyber").lower()
            if t in THEME_COLORS:
                return t
        except Exception:
            pass
        return "cyber"

    @staticmethod
    def _save_theme(theme: str) -> None:
        try:
            THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
            THEME_FILE.write_text(json.dumps({"theme": theme}), encoding="utf-8")
        except Exception:
            pass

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
                elif cmd.startswith("theme:"):
                    t_name = cmd.split(":", 1)[1].strip().lower()
                    if t_name in THEME_COLORS:
                        self._theme = t_name
                        self._save_theme(t_name)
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
        theme_menu = menu.addMenu("Tema")
        theme_actions = {}
        for key, title in VISOR_THEMES:
            act = theme_menu.addAction(title)
            act.setCheckable(True)
            act.setChecked(self._theme == key)
            theme_actions[act] = key
        mesh_menu = menu.addMenu("Zhilly Mesh (Ağ)")
        act_mesh_scan = mesh_menu.addAction("Ağdaki Cihazları Tara")
        act_mesh_name = mesh_menu.addAction("Cihaz Adını Değiştir...")
        act_mesh_wake = mesh_menu.addAction("Uyandırma Kelimesini Değiştir...")
        act_mesh_key = mesh_menu.addAction("Ağ Anahtarını Ayarla...")
        act_mesh_vis = mesh_menu.addAction("Ağda Görünürlüğü Aç / Kapat")
        quiet_menu = menu.addMenu("Sakin Mod (Sessiz HUD)")
        act_quiet_toggle = quiet_menu.addAction("Sakin Modu Aç / Kapat")
        act_quiet_read = quiet_menu.addAction("Ekranı Oku ve Anlat")
        act_quiet_listen = quiet_menu.addAction("Ekrandakini Dinle ve Anlat")
        act_quiet_ask = quiet_menu.addAction("Sakin Modda Soru Sor...")
        act_settings = menu.addAction("Ayarlar & Durum...")
        act_update = menu.addAction("Güncelle")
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
        elif chosen in theme_actions:
            t_key = theme_actions[chosen]
            if t_key in THEME_COLORS:
                self._theme = t_key
                self._save_theme(t_key)
            print(f"THEME_SET:{t_key}", flush=True)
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
        elif chosen == act_quiet_toggle:
            print("QUIET_TOGGLE", flush=True)
        elif chosen == act_quiet_read:
            print("QUIET_READ_SCREEN", flush=True)
        elif chosen == act_quiet_listen:
            print("QUIET_LISTEN_AUDIO", flush=True)
        elif chosen == act_quiet_ask:
            val, ok = QInputDialog.getText(self, "Zhilly Sakin Mod", "Sessizce sormak istediğin soru:")
            if ok and val.strip():
                print(f"QUIET_ASK:{val.strip()}", flush=True)
        elif chosen == act_settings:
            print("OPEN_SETTINGS", flush=True)
        elif chosen == act_update:
            print("UPDATE_APP", flush=True)
        elif chosen == act_quit:
            print("QUIT", flush=True)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        t = time.monotonic()

        base_hex = EMOTION_COLORS.get(self._emotion or "", THEME_COLORS.get(self._theme, "#00f0ff"))
        if self._state == "standby" and self._theme == "cyber":
            base_hex = "#38bdf8"
        neon = QColor(base_hex)
        glow = QColor(base_hex)
        glow.setAlpha(70 if self._state == "standby" else 110)

        w, h = self._w, self._h
        pad = 4
        br = 10

        if self._theme != "stealth":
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

        if self._theme == "matrix":
            p.setPen(QPen(QColor(0, 255, 102, 18), 1.0))
            for sy in range(8, h - 6, 4):
                p.drawLine(8, sy, w - 8, sy)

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

        if self._state in ("standby", "active_listen"):
            self._paint_standby_or_listen(p, t, w, h, cy, neon, glow)

        elif self._state == "active_thinking":
            elapsed = max(0, int(t - (self._thinking_since or t)))
            lbl = (self._thinking_label[:12] + "..") if len(self._thinking_label) > 14 else self._thinking_label
            bar_x, bar_y, bar_w, bar_h = 14.0, cy + 4.0, w - 28.0, 7.0

            p.setPen(QPen(neon, 1.0))
            p.setBrush(QColor(11, 18, 32, 175))
            p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 3.5, 3.5)

            pulse_w = 34.0
            pos_norm = 0.5 + 0.5 * math.sin(t * 4.2)
            px = bar_x + 1.0 + pos_norm * max(1.0, bar_w - pulse_w - 2.0)

            c1 = QColor(neon)
            c2 = QColor("#ff2a85") if self._theme in ("cyber", "anime") else QColor(neon).lighter(140)
            grad = QLinearGradient(px, bar_y, px + pulse_w, bar_y)
            grad.setColorAt(0.0, QColor(c1.red(), c1.green(), c1.blue(), 40))
            grad.setColorAt(0.35, QColor(c1.red(), c1.green(), c1.blue(), 235))
            grad.setColorAt(0.65, QColor(c2.red(), c2.green(), c2.blue(), 235))
            grad.setColorAt(1.0, QColor(c2.red(), c2.green(), c2.blue(), 40))

            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c2.red(), c2.green(), c2.blue(), 55))
            p.drawRoundedRect(QRectF(px - 2, bar_y - 1.5, pulse_w + 4, bar_h + 3), 4, 4)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(px, bar_y + 1, pulse_w, bar_h - 2), 2.5, 2.5)

            p.setPen(QColor("#e2e8f0"))
            p.setFont(QFont("Sans", 8, QFont.Bold))
            p.drawText(QRectF(8, 8, w - 16, 18), Qt.AlignCenter, f"{lbl} {elapsed}s")

        else:
            self._paint_speaking_theme(p, t, w, h, cy, neon, glow)

    def _paint_standby_or_listen(self, p: QPainter, t: float, w: int, h: int, cy: float, neon: QColor, glow: QColor) -> None:
        is_standby = self._state == "standby"
        peeking = is_standby and t < self._idle_peek_until
        blink = (not is_standby) and (t % 3.8) > 3.66

        if self._theme == "jarvis":
            cx = w / 2.0
            rings = ((12.0, 28.0),) if is_standby and not peeking else ((10.0, 55.0), (17.0, -40.0))
            for idx, (r, spd) in enumerate(rings):
                c = QColor(neon)
                if is_standby:
                    c.setAlpha(130 + int(50 * math.sin(t * 2.0)))
                p.setPen(QPen(c if idx == 0 else glow, 2.0, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                angle = int((t * spd) % 360) * 16
                p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), angle, 270 * 16)
            return

        if self._theme == "kitt":
            if is_standby and not peeking:
                pulse = 100 + int(55 * math.sin(t * 2.2))
                c = QColor(neon)
                c.setAlpha(pulse)
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(24, cy - 3, w - 48, 6), 3, 3)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(26, cy - 1.5, w - 52, 3), 1.5, 1.5)
            else:
                sx = w * 0.5 + math.sin(t * 3.0) * (w * 0.25)
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(sx - 18, cy - 5, 36, 10), 4, 4)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(sx - 14, cy - 3, 28, 6), 3, 3)
            return

        if self._theme == "matrix":
            eh = 4.0 if (is_standby and not peeking) or blink else 16.0
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 6.0 if peeking else 0.0
            p.setPen(Qt.NoPen)
            for ex in (w * 0.34 + dx, w * 0.66 + dx):
                p.setBrush(glow)
                p.drawRect(QRectF(ex - 13, cy - eh / 2 - 1, 26, eh + 2))
                p.setBrush(neon)
                p.drawRect(QRectF(ex - 11, cy - eh / 2, 22, eh))
            return

        if self._theme == "anime":
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 5.0 if peeking else 0.0
            if is_standby and not peeking:
                p.setPen(QPen(neon, 2.2, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                for ex in (w * 0.32, w * 0.68):
                    p.drawArc(QRectF(ex - 9, cy - 4, 18, 10), 15 * 16, 150 * 16)
            else:
                eh = 3.0 if blink else 18.0
                p.setPen(Qt.NoPen)
                for ex in (w * 0.32 + dx, w * 0.68 + dx):
                    p.setBrush(glow)
                    p.drawEllipse(QRectF(ex - 11, cy - eh / 2 - 2, 22, eh + 4))
                    p.setBrush(neon)
                    p.drawEllipse(QRectF(ex - 9, cy - eh / 2, 18, eh))
                    if eh > 6.0:
                        p.setBrush(QColor("#ffffff"))
                        p.drawEllipse(QRectF(ex - 5, cy - eh / 2 + 2, 5, 5))
                        p.setBrush(QColor(255, 105, 180, 70))
                        p.drawEllipse(QRectF(ex - 8, cy + 7, 16, 5))
            return

        if self._theme == "stealth":
            r = 2.5 if is_standby and not peeking else 4.0
            if blink:
                r = 1.5
            c = QColor(neon)
            c.setAlpha((100 + int(50 * math.sin(t * 2.0))) if is_standby else 200)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            for ex in (w * 0.38, w * 0.62):
                p.drawEllipse(QRectF(ex - r, cy - r, r * 2, r * 2))
            return

        if peeking:
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 6.0
            for ex in (w * 0.34 + dx, w * 0.66 + dx):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy - 7, 28, 14), 6, 6)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(ex - 12, cy - 5, 24, 10), 4, 4)
        elif is_standby:
            pulse = 110 + int(45 * math.sin(t * 2.0))
            c = QColor(neon)
            c.setAlpha(pulse)
            for ex in (w * 0.34, w * 0.66):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy - 4, 28, 8), 4, 4)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(ex - 12, cy - 2, 24, 4), 2, 2)
        else:
            eh = 3.0 if blink else 18.0
            for ex in (w * 0.34, w * 0.66):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy - eh / 2 - 2, 28, eh + 4), 7, 7)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(ex - 12, cy - eh / 2, 24, eh), 6, 6)

    def _paint_speaking_theme(self, p: QPainter, t: float, w: int, h: int, cy: float, neon: QColor, glow: QColor) -> None:
        lvl = max(0.38, self._smooth_level)
        if self._theme == "jarvis":
            cx = w / 2.0
            for idx, (base_r, spd) in enumerate(((10.0, 120.0), (16.0, -90.0), (22.0, 60.0))):
                r = base_r + idx * 1.5 * lvl * abs(math.sin(t * 9.0 + idx))
                p.setPen(QPen(neon if idx != 1 else glow, 2.2 - idx * 0.4, Qt.SolidLine, Qt.RoundCap))
                p.setBrush(Qt.NoBrush)
                angle = int((t * spd) % 360) * 16
                p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), angle, 250 * 16)
            return

        if self._theme == "kitt":
            segs = 11
            bw, gap = 7.0, 3.0
            total_w = segs * bw + (segs - 1) * gap
            sx = (w - total_w) / 2.0
            mid = (segs - 1) / 2.0
            p.setPen(Qt.NoPen)
            for i in range(segs):
                d = abs(i - mid) / mid
                amp = max(0.15, lvl * (0.55 + 0.45 * abs(math.sin(t * 15.0 + i * 0.7))))
                if (1.0 - d) <= amp + 0.15:
                    bh = max(5.0, 30.0 * (1.0 - d * 0.55) * amp)
                    bx = sx + i * (bw + gap)
                    p.setBrush(glow)
                    p.drawRect(QRectF(bx - 1, cy - bh / 2 - 1, bw + 2, bh + 2))
                    p.setBrush(QColor("#ff7b00") if i == int(mid) else neon)
                    p.drawRect(QRectF(bx, cy - bh / 2, bw, bh))
            return

        if self._theme == "matrix":
            cols = 13
            bw, gap = 5.0, 3.0
            total_w = cols * bw + (cols - 1) * gap
            sx = (w - total_w) / 2.0
            mid = (cols - 1) / 2.0
            p.setPen(Qt.NoPen)
            for i in range(cols):
                dist_norm = 1.0 - abs(i - mid) / (mid + 0.5)
                blocks = max(1, int(round(5 * dist_norm * lvl * (0.5 + 0.5 * abs(math.sin(t * 13.0 + i))))))
                bx = sx + i * (bw + gap)
                for b in range(blocks):
                    by = cy + 16.0 - (b + 1) * 6.0
                    p.setBrush(glow)
                    p.drawRect(QRectF(bx - 0.5, by - 0.5, bw + 1, 4.5))
                    p.setBrush(neon)
                    p.drawRect(QRectF(bx, by, bw, 3.5))
            return

        if self._theme == "anime":
            for ex in (w * 0.30, w * 0.70):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawEllipse(QRectF(ex - 11, cy - 11, 22, 22))
                p.setBrush(neon)
                p.drawEllipse(QRectF(ex - 9, cy - 9, 18, 18))
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(QRectF(ex - 5, cy - 6, 5, 5))
                p.setBrush(QColor(255, 105, 180, 90))
                p.drawEllipse(QRectF(ex - 8, cy + 7, 16, 5))
            mouth_h = 4.0 + 14.0 * lvl * abs(math.sin(t * 14.0))
            p.setBrush(neon)
            p.drawRoundedRect(QRectF(w * 0.5 - 7, cy + 3 - mouth_h / 2, 14, mouth_h), 5, 5)
            return

        if self._theme == "stealth":
            p.setPen(QPen(neon, 1.8, Qt.SolidLine, Qt.RoundCap))
            path = QPainterPath()
            pts = 20
            sx = 18.0
            span = w - 36.0
            for i in range(pts + 1):
                px = sx + span * (i / pts)
                env = math.sin(math.pi * (i / pts))
                py = cy + math.sin(t * 16.0 + i * 0.9) * (14.0 * lvl * env)
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            p.drawPath(path)
            return

        num_bars = 13
        bar_w = 4.0
        gap = 4.0
        total_w = num_bars * bar_w + (num_bars - 1) * gap
        start_x = (w - total_w) / 2.0
        mid = (num_bars - 1) / 2.0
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
