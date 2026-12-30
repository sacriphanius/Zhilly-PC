import json
import math
import queue
import sys
import threading
import time
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[1])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from i18n import tr

from PyQt5.QtCore import QPoint, QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QCursor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QTextCursor
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

POS_FILE = Path.home() / ".config" / "xiaozhi-cardputer" / "eyes_pos.json"
THEME_FILE = Path.home() / ".config" / "zhilly-pc" / "visor_theme.json"
SIZE_FILE = Path.home() / ".config" / "zhilly-pc" / "visor_size.json"

SIZE_PRESETS = {
    "small": (120, 48),
    "normal": (148, 60),
    "large": (192, 78),
}

VISOR_THEMES = [
    ("cyber", "Cyber Visor"),
    ("jarvis", "JARVIS / Arc Reactor"),
    ("kitt", "KITT / Synthwave"),
    ("matrix", "Matrix / Retro CRT"),
    ("anime", "Anime / Kawaii Bot"),
    ("netrunner", "Netrunner / Glitch"),
    ("hal", "HAL-9000 / Cyclops"),
    ("pipboy", "Pip-Boy / Amber CRT"),
    ("stealth", "Stealth / Ghost"),
    ("classic", "Classic Sprite"),
]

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


class _ToastBanner(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._title = ""
        self._body = ""
        self._color = "#00f0ff"
        self._until = 0.0
        self._qr_pixmap: QPixmap | None = None
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.resize(290, 68)

    def _build_qr_pixmap(self, data: str, size: int = 140) -> QPixmap | None:
        if not data:
            return None
        try:
            import qrcode

            qr = qrcode.QRCode(border=2, box_size=4)
            qr.add_data(data)
            qr.make(fit=True)
            pil_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
            pil_img = pil_img.resize((size, size))
            raw = pil_img.tobytes("raw", "RGB")
            qimg = QImage(raw, size, size, size * 3, QImage.Format_RGB888).copy()
            return QPixmap.fromImage(qimg)
        except Exception:
            return None

    def show_toast(
        self,
        title: str,
        body: str,
        color: str,
        anchor: QPoint,
        anchor_w: int,
        duration: float = 4.5,
        qr_data: str = "",
    ) -> None:
        self._title = title[:42]
        self._body = body[:110]
        self._color = color
        self._until = time.monotonic() + max(1.5, duration)
        self._qr_pixmap = self._build_qr_pixmap(qr_data, size=140)
        self.resize(290, 224 if self._qr_pixmap is not None else 68)
        screen = QApplication.primaryScreen().availableGeometry()
        tx = max(screen.left() + 8, min(anchor.x() + (anchor_w - self.width()) // 2, screen.right() - self.width() - 8))
        ty = anchor.y() - self.height() - 8
        if ty < screen.top() + 8:
            ty = anchor.y() + 68
        self.move(tx, ty)
        self.show()
        self.update()

    def tick(self) -> None:
        if self.isVisible() and time.monotonic() > self._until:
            self.hide()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        neon = QColor(self._color)
        p.setPen(QPen(neon, 1.4))
        p.setBrush(QColor(8, 14, 26, 236))
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 9, 9)
        p.setPen(neon)
        p.setFont(QFont("Sans", 8, QFont.Bold))
        p.drawText(QRectF(10, 6, self.width() - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, self._title)
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Sans", 8))
        body_h = 40 if self._qr_pixmap is not None else (self.height() - 30)
        p.drawText(QRectF(10, 24, self.width() - 20, body_h), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self._body)
        if self._qr_pixmap is not None:
            qx = (self.width() - self._qr_pixmap.width()) // 2
            p.drawPixmap(qx, 70, self._qr_pixmap)


class _TerminalInput(QLineEdit):
    def __init__(self, on_history, on_escape, parent=None) -> None:
        super().__init__(parent)
        self._on_history = on_history
        self._on_escape = on_escape

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Up:
            self._on_history(-1)
            return
        if event.key() == Qt.Key_Down:
            self._on_history(1)
            return
        if event.key() == Qt.Key_Escape:
            self._on_escape()
            return
        super().keyPressEvent(event)


class CyberVisorWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._size_key: str = self._load_size()
        self._w, self._h = SIZE_PRESETS[self._size_key]
        self._state = "standby"
        self._emotion: str | None = None
        self._level: float = 0.0
        self._smooth_level: float = 0.0
        self._idle_sound_on: bool = True
        self._idle_peek_until: float = 0.0
        self._pet_until: float = 0.0
        self._pet_last_x: int | None = None
        self._pet_dir: int = 0
        self._pet_flips: int = 0
        self._pet_reset_at: float = 0.0
        self._focus_rem: int = 0
        self._focus_total: int = 0
        self._net_mode: bool = False
        self._breath_phase: str = ""
        self._breath_prog: float = 0.0
        self._transfer_pct: int | None = None
        self._transfer_label: str = ""
        self._transfer_until: float = 0.0
        self._thinking_label: str = tr("DÜŞÜNÜYOR", "THINKING")
        self._thinking_since: float = 0.0
        self._theme: str = self._load_theme()
        self._drag_start: QPoint | None = None
        self._win_start: QPoint | None = None
        self._moved = False
        self._cmds: "queue.Queue[str]" = queue.Queue()
        self._terminal_mode = False
        self._eye_pos: QPoint | None = None
        self._history: list[str] = []
        self._history_idx: int = -1
        self._reply_anchor_pos: int | None = None
        self._gaze_x: float = 0.0
        self._gaze_y: float = 0.0
        self._toast = _ToastBanner()

        self.setWindowTitle("Zhilly")
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.resize(self._w, self._h)
        self._build_terminal_ui()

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

    @staticmethod
    def _load_size() -> str:
        try:
            data = json.loads(SIZE_FILE.read_text(encoding="utf-8"))
            s = str(data.get("size") or "normal").lower()
            if s in SIZE_PRESETS:
                return s
        except Exception:
            pass
        return "normal"

    def _apply_size(self, size_key: str) -> None:
        if size_key not in SIZE_PRESETS:
            return
        self._size_key = size_key
        self._w, self._h = SIZE_PRESETS[size_key]
        try:
            SIZE_FILE.parent.mkdir(parents=True, exist_ok=True)
            SIZE_FILE.write_text(json.dumps({"size": size_key}), encoding="utf-8")
        except Exception:
            pass
        if not self._terminal_mode:
            self.resize(self._w, self._h)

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
                    self._thinking_label = lbl or tr("DÜŞÜNÜYOR", "THINKING")
                    if self._thinking_since == 0.0:
                        self._thinking_since = time.monotonic()
                elif cmd == "activity_clear":
                    self._thinking_label = tr("DÜŞÜNÜYOR", "THINKING")
                    self._thinking_since = 0.0
                elif cmd.startswith("theme:"):
                    t_name = cmd.split(":", 1)[1].strip().lower()
                    if t_name in THEME_COLORS:
                        self._theme = t_name
                        self._save_theme(t_name)
                        self._apply_terminal_theme()
                elif cmd.startswith("quiet_status:"):
                    try:
                        msg = json.loads(cmd.split(":", 1)[1])
                    except Exception:
                        msg = cmd.split(":", 1)[1]
                    self._set_terminal_reply(str(msg), new_turn=True)
                elif cmd.startswith("quiet_reply:"):
                    try:
                        msg = json.loads(cmd.split(":", 1)[1])
                    except Exception:
                        msg = cmd.split(":", 1)[1]
                    self._set_terminal_reply(str(msg), new_turn=False)
                elif cmd == "focus_clear":
                    self._focus_rem = 0
                    self._focus_total = 0
                elif cmd.startswith("focus:"):
                    parts = cmd.split(":", 2)
                    try:
                        self._focus_rem = max(0, int(parts[1]))
                        self._focus_total = max(0, int(parts[2]))
                    except (IndexError, ValueError):
                        pass
                elif cmd == "net_mode:on":
                    self._net_mode = True
                elif cmd == "net_mode:off":
                    self._net_mode = False
                elif cmd == "breath_clear":
                    self._breath_phase = ""
                    self._breath_prog = 0.0
                elif cmd.startswith("breath:"):
                    parts = cmd.split(":", 2)
                    self._breath_phase = parts[1].strip().lower() if len(parts) > 1 else ""
                    try:
                        self._breath_prog = max(0.0, min(1.0, float(parts[2])))
                    except (IndexError, ValueError):
                        self._breath_prog = 0.0
                elif cmd.startswith("toast:"):
                    try:
                        payload = json.loads(cmd.split(":", 1)[1])
                        self._toast.show_toast(
                            str(payload.get("title") or "Zhilly"),
                            str(payload.get("body") or ""),
                            THEME_COLORS.get(self._theme, "#00f0ff"),
                            self.pos(),
                            self.width(),
                            float(payload.get("duration") or 4.5),
                            str(payload.get("qr_data") or ""),
                        )
                    except Exception:
                        pass
                elif cmd in ("standby", "active_listen", "active_thinking", "active_speaking"):
                    if cmd == "active_thinking" and self._state != "active_thinking":
                        self._thinking_since = time.monotonic()
                        if not self._thinking_label:
                            self._thinking_label = tr("DÜŞÜNÜYOR", "THINKING")
                    elif cmd != "active_thinking":
                        self._thinking_since = 0.0
                        self._thinking_label = tr("DÜŞÜNÜYOR", "THINKING")
                    self._state = cmd
                    if cmd == "standby":
                        self._emotion = None
                        self._level = 0.0
        except queue.Empty:
            pass
        self._smooth_level += (self._level - self._smooth_level) * 0.45
        if not self._terminal_mode and self._state in ("standby", "active_listen"):
            c_pos = QCursor.pos()
            center = self.mapToGlobal(QPoint(self._w // 2, self._h // 2))
            dx = max(-1.0, min(1.0, (c_pos.x() - center.x()) / 320.0))
            dy = max(-1.0, min(1.0, (c_pos.y() - center.y()) / 240.0))
            scale_g = 0.45 if self._state == "standby" else 1.0
            tx, ty = dx * 5.5 * scale_g, dy * 3.0 * scale_g
            self._gaze_x += (tx - self._gaze_x) * 0.22
            self._gaze_y += (ty - self._gaze_y) * 0.22
        else:
            self._gaze_x *= 0.8
            self._gaze_y *= 0.8
        self._toast.tick()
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
            return
        if not self._terminal_mode:
            now = time.monotonic()
            if now > self._pet_reset_at:
                self._pet_flips = 0
                self._pet_dir = 0
            x = event.x()
            if self._pet_last_x is not None:
                dx = x - self._pet_last_x
                if abs(dx) >= 4:
                    d = 1 if dx > 0 else -1
                    if self._pet_dir != 0 and d != self._pet_dir:
                        self._pet_flips += 1
                        self._pet_reset_at = now + 1.0
                        if self._pet_flips >= 4:
                            self._pet_until = now + 1.6
                            self._pet_flips = 0
                    self._pet_dir = d
                    self._pet_reset_at = now + 1.0
            self._pet_last_x = x

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            if self._moved:
                if not self._terminal_mode:
                    try:
                        POS_FILE.parent.mkdir(parents=True, exist_ok=True)
                        POS_FILE.write_text(json.dumps({"x": self.x(), "y": self.y()}), encoding="utf-8")
                    except Exception:
                        pass
            elif not self._terminal_mode:
                print("CLICK", flush=True)
            self._drag_start = None
            self._win_start = None

    def _build_terminal_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 10)
        layout.setSpacing(6)

        self._term_box = QFrame(self)
        box_layout = QVBoxLayout(self._term_box)
        box_layout.setContentsMargins(8, 6, 8, 8)
        box_layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(6)
        self._term_title = QLabel("ZHILLY // QUIET TERMINAL", self._term_box)
        self._term_title.setFont(QFont("Monospace", 9, QFont.Bold))
        header.addWidget(self._term_title, 1)

        self._btn_screen = QPushButton(tr("Ekran", "Screen"), self._term_box)
        self._btn_screen.setToolTip(tr("Ekranı Oku ve Anlat (/ekran)", "Read & Explain Screen (/screen)"))
        self._btn_screen.setFixedHeight(20)
        self._btn_screen.clicked.connect(
            lambda: self._trigger_quick_cmd("QUIET_READ_SCREEN", tr("Ekran okunuyor...", "Reading screen..."))
        )
        header.addWidget(self._btn_screen)

        self._btn_listen = QPushButton(tr("Dinle", "Listen"), self._term_box)
        self._btn_listen.setToolTip(tr("Ekrandakini Dinle ve Anlat (/dinle)", "Listen & Explain Audio (/listen)"))
        self._btn_listen.setFixedHeight(20)
        self._btn_listen.clicked.connect(
            lambda: self._trigger_quick_cmd("QUIET_LISTEN_AUDIO", tr("Sistem sesi dinleniyor...", "Listening to audio..."))
        )
        header.addWidget(self._btn_listen)

        self._btn_close = QPushButton("×", self._term_box)
        self._btn_close.setToolTip(tr("Göz moduna dön (Esc)", "Return to eye mode (Esc)"))
        self._btn_close.setFixedSize(22, 20)
        self._btn_close.clicked.connect(self._exit_terminal_mode)
        header.addWidget(self._btn_close)
        box_layout.addLayout(header)

        self._term_log = QTextEdit(self._term_box)
        self._term_log.setReadOnly(True)
        self._term_log.setFont(QFont("Monospace", 9))
        self._term_log.setPlaceholderText(
            tr("Sakin mod sorunuzu aşağıya yazın... (/ekran, /dinle, /temizle)", "Type your quiet mode question below... (/screen, /listen, /clear)")
        )
        box_layout.addWidget(self._term_log, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._term_prompt = QLabel(">_", self._term_box)
        self._term_prompt.setFont(QFont("Monospace", 10, QFont.Bold))
        input_row.addWidget(self._term_prompt)

        self._term_input = _TerminalInput(self._navigate_history, self._exit_terminal_mode, self._term_box)
        self._term_input.setFont(QFont("Monospace", 10))
        self._term_input.setPlaceholderText(tr("Soru yaz ve Enter'a bas...", "Type a question and press Enter..."))
        self._term_input.returnPressed.connect(self._submit_terminal_input)
        input_row.addWidget(self._term_input, 1)
        box_layout.addLayout(input_row)

        layout.addWidget(self._term_box)
        self._term_box.hide()
        self._apply_terminal_theme()

    def _apply_terminal_theme(self) -> None:
        accent = THEME_COLORS.get(self._theme, "#00f0ff")
        self._term_box.setStyleSheet(
            f"QFrame {{ background-color: rgba(8, 14, 26, 238); border: 1px solid {accent}; border-radius: 10px; }}"
        )
        self._term_title.setStyleSheet(f"color: {accent}; border: none; background: transparent;")
        self._term_prompt.setStyleSheet(f"color: {accent}; border: none; background: transparent;")
        btn_css = (
            f"QPushButton {{ background: rgba(15, 23, 42, 220); color: {accent}; "
            f"border: 1px solid {accent}; border-radius: 4px; padding: 0 6px; font-size: 10px; font-family: monospace; }}"
            f"QPushButton:hover {{ background: {accent}; color: #050a14; }}"
        )
        self._btn_screen.setStyleSheet(btn_css)
        self._btn_listen.setStyleSheet(btn_css)
        self._btn_close.setStyleSheet(
            f"QPushButton {{ background: rgba(15, 23, 42, 220); color: {accent}; "
            f"border: 1px solid {accent}; border-radius: 4px; font-size: 13px; font-weight: bold; }}"
            f"QPushButton:hover {{ background: #ef4444; color: #ffffff; border-color: #ef4444; }}"
        )
        self._term_log.setStyleSheet(
            f"QTextEdit {{ background-color: rgba(5, 10, 20, 210); color: #e2e8f0; "
            f"border: 1px solid rgba(148, 163, 184, 70); border-radius: 6px; padding: 4px; }}"
        )
        self._term_input.setStyleSheet(
            f"QLineEdit {{ background-color: rgba(5, 10, 20, 225); color: #f8fafc; "
            f"border: 1px solid {accent}; border-radius: 6px; padding: 4px 8px; }}"
        )

    def _enter_terminal_mode(self) -> None:
        if self._terminal_mode:
            self.activateWindow()
            self.raise_()
            self._term_input.setFocus()
            return
        self._terminal_mode = True
        self._eye_pos = self.pos()
        tw, th = 420, 220
        screen = QApplication.primaryScreen().availableGeometry()
        nx = max(screen.left() + 8, min(self.x() - (tw - self._w) // 2, screen.right() - tw - 8))
        ny = max(screen.top() + 8, min(self.y() - (th - self._h), screen.bottom() - th - 8))
        self.resize(tw, th)
        self.move(nx, ny)
        self._apply_terminal_theme()
        self._term_box.show()
        self.activateWindow()
        self.raise_()
        self._term_input.setFocus()
        print("QUIET_TERMINAL_OPEN", flush=True)

    def _exit_terminal_mode(self) -> None:
        if not self._terminal_mode:
            return
        self._terminal_mode = False
        self._term_box.hide()
        self.resize(self._w, self._h)
        if self._eye_pos is not None:
            self.move(self._eye_pos)
            self._eye_pos = None
        print("QUIET_TERMINAL_CLOSE", flush=True)

    def _navigate_history(self, step: int) -> None:
        if not self._history:
            return
        if self._history_idx == -1:
            self._history_idx = len(self._history)
        nxt = max(0, min(len(self._history), self._history_idx + step))
        self._history_idx = nxt
        if nxt >= len(self._history):
            self._term_input.clear()
        else:
            self._term_input.setText(self._history[nxt])

    def _append_log_line(self, prefix: str, text: str, color: str) -> None:
        cursor = self._term_log.textCursor()
        cursor.movePosition(QTextCursor.End)
        if self._term_log.toPlainText():
            cursor.insertText("\n")
        safe_prefix = prefix.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        safe_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        cursor.insertHtml(f'<span style="color:{color};font-weight:bold;">{safe_prefix}</span> {safe_text}')
        self._term_log.setTextCursor(cursor)
        self._term_log.ensureCursorVisible()

    def _set_terminal_reply(self, text: str, new_turn: bool = False) -> None:
        accent = THEME_COLORS.get(self._theme, "#00f0ff")
        cursor = self._term_log.textCursor()
        if new_turn or self._reply_anchor_pos is None:
            cursor.movePosition(QTextCursor.End)
            if self._term_log.toPlainText():
                cursor.insertText("\n")
            self._reply_anchor_pos = cursor.position()
        else:
            cursor.setPosition(self._reply_anchor_pos)
            cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
        safe_text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        cursor.insertHtml(f'<span style="color:{accent};font-weight:bold;">zhilly &gt;</span> {safe_text}')
        self._term_log.setTextCursor(cursor)
        self._term_log.ensureCursorVisible()

    def _trigger_quick_cmd(self, cmd: str, label: str) -> None:
        self._reply_anchor_pos = None
        self._append_log_line("sen >", f"[{label}]", "#94a3b8")
        print(cmd, flush=True)
        self._term_input.setFocus()

    def _submit_terminal_input(self) -> None:
        text = self._term_input.text().strip()
        if not text:
            return
        self._term_input.clear()
        self._history.append(text)
        self._history_idx = -1
        low = text.lower()
        if low in ("/kapat", "/exit", "/quit"):
            self._exit_terminal_mode()
            return
        if low in ("/temizle", "/clear"):
            self._term_log.clear()
            self._reply_anchor_pos = None
            return
        if low in ("/ekran", "/screen"):
            self._trigger_quick_cmd("QUIET_READ_SCREEN", tr("Ekranı Oku", "Read Screen"))
            return
        if low in ("/dinle", "/listen"):
            self._trigger_quick_cmd("QUIET_LISTEN_AUDIO", tr("Sesi Dinle", "Listen Audio"))
            return
        self._reply_anchor_pos = None
        self._append_log_line(tr("sen >", "you >"), text, "#94a3b8")
        print(f"QUIET_ASK:{text}", flush=True)
        self._term_input.setFocus()

    def _show_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        accent = THEME_COLORS.get(self._theme, "#00f0ff")
        menu.setStyleSheet(
            f"QMenu {{ background-color: #0b1220; color: #e2e8f0; border: 1px solid {accent}; }}"
            f"QMenu::item:selected {{ background-color: {accent}; color: #050a14; }}"
        )
        act_toggle = menu.addAction(tr("Dinle / Uyut", "Listen / Sleep"))
        lbl_idle = (
            tr("Boşta Sesler: Açık", "Idle Sounds: On")
            if self._idle_sound_on
            else tr("Boşta Sesler: Kapalı", "Idle Sounds: Off")
        )
        act_idle = menu.addAction(lbl_idle)
        act_term = menu.addAction(tr("Terminali Gizle / Göster", "Hide / Show Terminal"))
        act_hide = menu.addAction(tr("Gözleri Gizle", "Hide Eyes"))
        theme_menu = menu.addMenu(tr("Tema", "Theme"))
        theme_actions = {}
        for key, title in VISOR_THEMES:
            act = theme_menu.addAction(title)
            act.setCheckable(True)
            act.setChecked(self._theme == key)
            theme_actions[act] = key
        size_menu = menu.addMenu(tr("Boyut", "Size"))
        size_actions = {}
        for s_key, s_lbl in (("small", tr("Küçük", "Small")), ("normal", tr("Normal", "Normal")), ("large", tr("Büyük", "Large"))):
            act = size_menu.addAction(s_lbl)
            act.setCheckable(True)
            act.setChecked(self._size_key == s_key)
            size_actions[act] = s_key
        mesh_menu = menu.addMenu(tr("Zhilly Mesh (Ağ)", "Zhilly Mesh (Network)"))
        act_mesh_scan = mesh_menu.addAction(tr("Ağdaki Cihazları Tara", "Scan Network Devices"))
        act_mesh_name = mesh_menu.addAction(tr("Cihaz Adını Değiştir...", "Rename Device..."))
        act_mesh_wake = mesh_menu.addAction(tr("Uyandırma Kelimesini Değiştir...", "Change Wake Word..."))
        act_mesh_key = mesh_menu.addAction(tr("Ağ Anahtarını Ayarla...", "Set Network Key..."))
        act_mesh_vis = mesh_menu.addAction(tr("Ağda Görünürlüğü Aç / Kapat", "Toggle Network Visibility"))
        quiet_menu = menu.addMenu(tr("Sakin Mod (Sessiz HUD)", "Quiet Mode (Silent HUD)"))
        act_quiet_toggle = quiet_menu.addAction(tr("Sakin Modu Aç / Kapat", "Toggle Quiet Mode"))
        act_quiet_read = quiet_menu.addAction(tr("Ekranı Oku ve Anlat", "Read & Explain Screen"))
        act_quiet_listen = quiet_menu.addAction(tr("Ekrandakini Dinle ve Anlat", "Listen & Explain Audio"))
        act_quiet_ask = quiet_menu.addAction(tr("Sakin Modda Soru Sor...", "Ask in Quiet Mode..."))
        act_settings = menu.addAction(tr("Ayarlar & Durum...", "Settings & Status..."))
        act_net_mode = menu.addAction(tr("Ağ Modu (Aç / Kapat)", "Network Mode (On / Off)"))
        act_update = menu.addAction(tr("Güncelle", "Update"))
        menu.addSeparator()
        act_quit = menu.addAction(tr("Çıkış", "Quit"))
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
                self._apply_terminal_theme()
            print(f"THEME_SET:{t_key}", flush=True)
        elif chosen in size_actions:
            self._apply_size(size_actions[chosen])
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
            self._enter_terminal_mode()
        elif chosen == act_settings:
            print("OPEN_SETTINGS", flush=True)
        elif chosen == act_net_mode:
            print("NET_MODE_TOGGLE", flush=True)
        elif chosen == act_update:
            print("UPDATE_APP", flush=True)
        elif chosen == act_quit:
            print("QUIT", flush=True)

    def paintEvent(self, _event) -> None:
        if self._terminal_mode:
            return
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

        if self._theme in ("matrix", "pipboy"):
            p.setPen(QPen(QColor(neon.red(), neon.green(), neon.blue(), 18), 1.0))
            for sy in range(8, h - 6, 4):
                p.drawLine(8, sy, w - 8, sy)

        if self._focus_total > 0 and self._focus_rem > 0:
            frac = max(0.0, min(1.0, self._focus_rem / float(self._focus_total)))
            bar_w = max(4.0, (w - 28.0) * frac)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(neon.red(), neon.green(), neon.blue(), 55))
            p.drawRoundedRect(QRectF(14, 3.5, w - 28, 2.2), 1, 1)
            p.setBrush(neon)
            p.drawRoundedRect(QRectF(14, 3.5, bar_w, 2.2), 1, 1)
            m_f, s_f = divmod(self._focus_rem, 60)
            p.setPen(QColor(neon.red(), neon.green(), neon.blue(), 190))
            p.setFont(QFont("Monospace", 7, QFont.Bold))
            p.drawText(QRectF(w - 46, 5, 36, 12), Qt.AlignRight | Qt.AlignTop, f"{m_f:02d}:{s_f:02d}")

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

        if self._breath_phase:
            self._paint_breathing(p, w, h, cy, QColor(THEME_COLORS.get(self._theme, "#00f0ff")))
            return

        if self._net_mode:
            self._paint_net_mode(p, t, w, h, cy, QColor(THEME_COLORS.get(self._theme, "#00f0ff")))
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

    def _paint_breathing(self, p: QPainter, w: int, h: int, cy: float, neon: QColor) -> None:
        glow = QColor(neon)
        glow.setAlpha(70)
        if self._breath_phase == "inhale":
            r = 6.0 + 16.0 * self._breath_prog
            lbl = tr("NEFES AL", "INHALE")
        elif self._breath_phase == "exhale":
            r = 22.0 - 16.0 * self._breath_prog
            lbl = tr("NEFES VER", "EXHALE")
        else:
            r = 22.0
            lbl = tr("TUT", "HOLD")
        cx = w * 0.30
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QRectF(cx - r - 3, cy - r - 3, (r + 3) * 2, (r + 3) * 2))
        p.setBrush(neon)
        p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Sans", 9, QFont.Bold))
        p.drawText(QRectF(w * 0.50, 8, w * 0.45, h - 16), Qt.AlignCenter, lbl)

    def _paint_net_mode(self, p: QPainter, t: float, w: int, h: int, cy: float, neon: QColor) -> None:
        glow = QColor(neon)
        glow.setAlpha(75)
        lx, rx = 20.0, w - 42.0
        mw, mh = 22.0, 15.0
        my = cy - mh / 2.0 - 2.0

        for px in (lx, rx):
            p.setPen(QPen(glow, 3.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(px, my, mw, mh), 2.5, 2.5)
            p.setPen(QPen(neon, 1.6))
            p.setBrush(QColor(11, 18, 32, 200))
            p.drawRoundedRect(QRectF(px, my, mw, mh), 2.5, 2.5)
            p.drawLine(QPoint(int(px + mw * 0.5), int(my + mh)), QPoint(int(px + mw * 0.5), int(my + mh + 4)))
            p.drawLine(QPoint(int(px + 5), int(my + mh + 4)), QPoint(int(px + mw - 5), int(my + mh + 4)))

        x1, x2 = lx + mw + 4.0, rx - 4.0
        ly = my + mh * 0.5
        p.setPen(QPen(QColor(neon.red(), neon.green(), neon.blue(), 80), 1.4, Qt.DotLine))
        p.drawLine(QPoint(int(x1), int(ly)), QPoint(int(x2), int(ly)))

        pos = 0.5 + 0.5 * math.sin(t * 4.2)
        seg_w = 14.0
        sx = x1 + pos * max(2.0, (x2 - x1) - seg_w)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawRoundedRect(QRectF(sx - 2, ly - 3, seg_w + 4, 6), 3, 3)
        p.setBrush(neon)
        p.drawRoundedRect(QRectF(sx, ly - 1.5, seg_w, 3), 1.5, 1.5)

    def _paint_emotion_eyes(self, p: QPainter, w: int, cy: float, neon: QColor, glow: QColor, emo: str) -> None:
        if emo in ("happy", "pet"):
            p.setPen(QPen(neon, 2.8, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            for ex in (w * 0.34, w * 0.66):
                p.drawArc(QRectF(ex - 11, cy - 6, 22, 16), 20 * 16, 140 * 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 105, 180, 65))
            for ex in (w * 0.30, w * 0.70):
                p.drawEllipse(QRectF(ex - 8, cy + 5, 16, 5))
            return
        if emo == "angry":
            for idx, ex in enumerate((w * 0.34, w * 0.66)):
                p.setPen(QPen(neon, 3.0, Qt.SolidLine, Qt.RoundCap))
                tilt = 5.0 if idx == 0 else -5.0
                p.drawLine(QPoint(int(ex - 11), int(cy - tilt)), QPoint(int(ex + 11), int(cy + tilt)))
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 10, cy + 1, 20, 7), 3, 3)
            return
        if emo == "winking":
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(w * 0.34 - 14, cy - 11, 28, 22), 7, 7)
            p.setBrush(neon)
            p.drawRoundedRect(QRectF(w * 0.34 - 12, cy - 9, 24, 18), 6, 6)
            p.setPen(QPen(neon, 2.8, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(w * 0.66 - 11, cy - 5, 22, 14), 20 * 16, 140 * 16)
            return
        if emo in ("shocked", "surprised"):
            for ex in (w * 0.34, w * 0.66):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawEllipse(QRectF(ex - 14, cy - 14, 28, 28))
                p.setBrush(neon)
                p.drawEllipse(QRectF(ex - 11, cy - 11, 22, 22))
                p.setBrush(QColor("#080e1a"))
                p.drawEllipse(QRectF(ex - 4, cy - 4, 8, 8))
            return
        if emo in ("sad", "cry", "crying"):
            for idx, ex in enumerate((w * 0.34, w * 0.66)):
                p.setPen(QPen(neon, 2.6, Qt.SolidLine, Qt.RoundCap))
                tilt = -4.0 if idx == 0 else 4.0
                p.drawLine(QPoint(int(ex - 11), int(cy - tilt)), QPoint(int(ex + 11), int(cy + tilt)))

    def _paint_standby_or_listen(self, p: QPainter, t: float, w: int, h: int, cy: float, neon: QColor, glow: QColor) -> None:
        is_standby = self._state == "standby"
        peeking = is_standby and t < self._idle_peek_until
        petting = t < self._pet_until
        late_night = time.localtime().tm_hour >= 23 or time.localtime().tm_hour < 6
        blink_period = 2.6 if (is_standby and late_night) else 3.8
        blink = (not is_standby) and (t % blink_period) > (blink_period - 0.14)

        if petting:
            self._paint_emotion_eyes(p, w, cy, neon, glow, "pet")
            return

        if not is_standby and self._emotion in ("happy", "angry", "winking", "shocked", "surprised", "sad", "cry", "crying"):
            if self._theme not in ("jarvis", "kitt", "hal"):
                self._paint_emotion_eyes(p, w, cy, neon, glow, self._emotion)
                return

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
            dx = (math.sin((self._idle_peek_until - t) * 7.0) * 6.0 if peeking else self._gaze_x)
            dy = 0.0 if (is_standby and not peeking) or blink else self._gaze_y
            p.setPen(Qt.NoPen)
            for ex in (w * 0.34 + dx, w * 0.66 + dx):
                p.setBrush(glow)
                p.drawRect(QRectF(ex - 13, cy + dy - eh / 2 - 1, 26, eh + 2))
                p.setBrush(neon)
                p.drawRect(QRectF(ex - 11, cy + dy - eh / 2, 22, eh))
            return

        if self._theme == "anime":
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 5.0 if peeking else self._gaze_x
            dy = self._gaze_y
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
                    p.drawEllipse(QRectF(ex - 11, cy + dy - eh / 2 - 2, 22, eh + 4))
                    p.setBrush(neon)
                    p.drawEllipse(QRectF(ex - 9, cy + dy - eh / 2, 18, eh))
                    if eh > 6.0:
                        p.setBrush(QColor("#ffffff"))
                        p.drawEllipse(QRectF(ex - 5 + dx * 0.35, cy + dy - eh / 2 + 2, 5, 5))
                        p.setBrush(QColor(255, 105, 180, 70))
                        p.drawEllipse(QRectF(ex - 8, cy + 7, 16, 5))
            return

        if self._theme == "hal":
            cx = w / 2.0
            r = 14.0 if is_standby and not peeking else 18.0
            pulse = 160 + int(60 * math.sin(t * 2.5))
            p.setPen(QPen(QColor("#94a3b8"), 2.0))
            p.setBrush(QColor(30, 6, 8, 220))
            p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(neon.red(), neon.green(), neon.blue(), pulse))
            p.drawEllipse(QRectF(cx - r * 0.65, cy - r * 0.65, r * 1.3, r * 1.3))
            p.setBrush(QColor("#ffb300"))
            p.drawEllipse(QRectF(cx - 3.5, cy - 3.5, 7, 7))
            p.setBrush(QColor(255, 255, 255, 170))
            p.drawEllipse(QRectF(cx - r * 0.42, cy - r * 0.48, 4.5, 3.0))
            return

        if self._theme == "netrunner":
            eh = 4.0 if (is_standby and not peeking) or blink else 16.0
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 6.0 if peeking else self._gaze_x
            dy = 0.0 if (is_standby and not peeking) or blink else self._gaze_y
            glitch = (int(t * 10) % 23 == 0)
            p.setPen(Qt.NoPen)
            for ex in (w * 0.34 + dx, w * 0.66 + dx):
                if glitch:
                    p.setBrush(QColor(0, 240, 255, 170))
                    p.drawRect(QRectF(ex - 14, cy + dy - eh / 2, 24, eh))
                p.setBrush(glow)
                p.drawRect(QRectF(ex - 13, cy + dy - eh / 2 - 1, 26, eh + 2))
                p.setBrush(neon)
                p.drawRect(QRectF(ex - 11 + (2 if glitch else 0), cy + dy - eh / 2, 22, eh))
            return

        if self._theme == "pipboy":
            eh = 5.0 if (is_standby and not peeking) or blink else 15.0
            dx = math.sin((self._idle_peek_until - t) * 7.0) * 6.0 if peeking else self._gaze_x
            dy = 0.0 if (is_standby and not peeking) or blink else self._gaze_y
            for ex in (w * 0.34 + dx, w * 0.66 + dx):
                p.setPen(QPen(neon, 1.8))
                p.setBrush(QColor(neon.red(), neon.green(), neon.blue(), 45))
                p.drawRoundedRect(QRectF(ex - 12, cy + dy - eh / 2, 24, eh), 3, 3)
                p.drawLine(QPoint(int(ex - 4), int(cy + dy)), QPoint(int(ex + 4), int(cy + dy)))
            return

        if self._theme == "stealth":
            r = 2.5 if is_standby and not peeking else 4.0
            if blink:
                r = 1.5
            c = QColor(neon)
            c.setAlpha((100 + int(50 * math.sin(t * 2.0))) if is_standby else 200)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            for ex in (w * 0.38 + self._gaze_x * 0.6, w * 0.62 + self._gaze_x * 0.6):
                p.drawEllipse(QRectF(ex - r, cy + self._gaze_y * 0.6 - r, r * 2, r * 2))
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
            for ex in (w * 0.34 + self._gaze_x * 0.5, w * 0.66 + self._gaze_x * 0.5):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy + self._gaze_y * 0.5 - 4, 28, 8), 4, 4)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(ex - 12, cy + self._gaze_y * 0.5 - 2, 24, 4), 2, 2)
        else:
            eh = 3.0 if blink else 18.0
            for ex in (w * 0.34 + self._gaze_x, w * 0.66 + self._gaze_x):
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(QRectF(ex - 14, cy + self._gaze_y - eh / 2 - 2, 28, eh + 4), 7, 7)
                p.setBrush(neon)
                p.drawRoundedRect(QRectF(ex - 12, cy + self._gaze_y - eh / 2, 24, eh), 6, 6)

    def _paint_mini_eq(self, p: QPainter, t: float, w: int, h: int, neon: QColor, glow: QColor, lvl: float) -> None:
        bars = 9
        bw, gap = 4.0, 3.0
        sx = (w - (bars * bw + (bars - 1) * gap)) / 2.0
        p.setPen(Qt.NoPen)
        for i in range(bars):
            wave = 0.35 + 0.65 * abs(math.sin(t * 15.0 + i * 0.9))
            bh = max(1.5, 5.0 * lvl * wave)
            bx = sx + i * (bw + gap)
            by = h - 4.0 - bh
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(bx - 0.5, by - 0.5, bw + 1, bh + 1), 1.0, 1.0)
            p.setBrush(neon)
            p.drawRoundedRect(QRectF(bx, by, bw, bh), 1.0, 1.0)

    def _paint_speaking_theme(self, p: QPainter, t: float, w: int, h: int, cy: float, neon: QColor, glow: QColor) -> None:
        lvl = max(0.38, self._smooth_level)
        if self._theme in ("anime", "stealth"):
            self._paint_mini_eq(p, t, w, h, neon, glow, lvl)
        if self._theme == "jarvis":
            cx = w / 2.0
            core_r = 2.8 + 4.6 * lvl
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QRectF(cx - (core_r + 2.2), cy - (core_r + 2.2), (core_r + 2.2) * 2, (core_r + 2.2) * 2))
            p.setBrush(neon)
            p.drawEllipse(QRectF(cx - core_r, cy - core_r, core_r * 2, core_r * 2))
            for idx, (base_r, spd) in enumerate(((10.5, 120.0), (16.5, -90.0), (22.5, 60.0))):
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

        if self._theme == "hal":
            cx = w / 2.0
            r = 16.0 + 4.5 * lvl
            p.setPen(QPen(QColor("#cbd5e1"), 2.2))
            p.setBrush(QColor(40, 6, 8, 230))
            p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            p.setPen(Qt.NoPen)
            p.setBrush(neon)
            p.drawEllipse(QRectF(cx - r * 0.65, cy - r * 0.65, r * 1.3, r * 1.3))
            p.setBrush(QColor("#ffd000"))
            p.drawEllipse(QRectF(cx - (3.0 + 3.0 * lvl), cy - (3.0 + 3.0 * lvl), (3.0 + 3.0 * lvl) * 2, (3.0 + 3.0 * lvl) * 2))
            return

        if self._theme == "netrunner":
            cols = 13
            bw, gap = 5.0, 3.0
            total_w = cols * bw + (cols - 1) * gap
            sx = (w - total_w) / 2.0
            p.setPen(Qt.NoPen)
            for i in range(cols):
                bh = max(4.0, 32.0 * lvl * (0.4 + 0.6 * abs(math.sin(t * 17.0 + i * 1.1))))
                bx = sx + i * (bw + gap)
                p.setBrush(QColor(0, 240, 255, 160))
                p.drawRect(QRectF(bx - 1.5, cy - bh / 2, bw, bh))
                p.setBrush(neon)
                p.drawRect(QRectF(bx + 1.0, cy - bh / 2, bw, bh))
            return

        if self._theme == "pipboy":
            p.setPen(QPen(neon, 2.0))
            path = QPainterPath()
            sx, span, pts = 16.0, w - 32.0, 24
            for i in range(pts + 1):
                px = sx + span * (i / pts)
                py = cy + math.sin(t * 18.0 + i * 0.8) * (15.0 * lvl * math.sin(math.pi * (i / pts)))
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            p.drawPath(path)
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
