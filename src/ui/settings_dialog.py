import json
import shutil
import subprocess
import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[1])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from i18n import get_lang, set_lang, tr

from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

NODE_CONFIG_PATH = Path.home() / ".config" / "zhilly-pc" / "mesh_node.json"
THEME_FILE = Path.home() / ".config" / "zhilly-pc" / "visor_theme.json"
THEMES = ["cyber", "jarvis", "kitt", "matrix", "anime", "netrunner", "hal", "pipboy", "stealth", "classic"]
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


def _get_cmd_out(cmd: list[str]) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=2.0)
        return (r.stdout or "").strip() or "-"
    except Exception:
        return "-"


class SettingsDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(tr("Zhilly PC — Ayarlar & Durum", "Zhilly PC — Settings & Status"))
        self.setMinimumWidth(420)
        cur_theme = "cyber"
        if THEME_FILE.exists():
            try:
                cur_theme = str(json.loads(THEME_FILE.read_text(encoding="utf-8")).get("theme") or "cyber")
            except Exception:
                pass
        accent = THEME_COLORS.get(cur_theme, "#00f0ff")

        self.setStyleSheet(
            f"QDialog {{ background-color: #080e1a; color: #e2e8f0; border: 1px solid {accent}; }}"
            f"QLineEdit, QComboBox {{ background-color: #0f172a; color: #f8fafc; border: 1px solid {accent}; padding: 5px; border-radius: 5px; }}"
            f"QPushButton {{ background-color: rgba(15, 23, 42, 230); color: {accent}; border: 1px solid {accent}; padding: 6px 12px; border-radius: 5px; font-weight: bold; }}"
            f"QPushButton:hover {{ background-color: {accent}; color: #050a14; }}"
        )

        self._node_data = {}
        if NODE_CONFIG_PATH.exists():
            try:
                self._node_data = json.loads(NODE_CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass

        layout = QVBoxLayout(self)
        hdr = QLabel(tr("ZHILLY // AYARLAR & DURUM", "ZHILLY // SETTINGS & STATUS"))
        hdr.setStyleSheet(f"color: {accent}; font-weight: bold; font-family: monospace; font-size: 12px; padding-bottom: 4px;")
        layout.addWidget(hdr)
        form = QFormLayout()

        self._lbl_id = QLabel(str(self._node_data.get("node_id") or "-"))
        self._ed_name = QLineEdit(str(self._node_data.get("name") or ""))
        self._ed_wake = QLineEdit(", ".join(self._node_data.get("wake_words") or ["zilli"]))
        self._ed_key = QLineEdit(str(self._node_data.get("mesh_key") or "zhilly-mesh"))
        self._ed_key.setEchoMode(QLineEdit.Password)
        self._chk_vis = QCheckBox(tr("Ağda Görünür", "Visible on Network"))
        self._chk_vis.setChecked(bool(self._node_data.get("visible", True)))

        self._cmb_theme = QComboBox()
        self._cmb_theme.addItems(THEMES)
        if cur_theme in THEMES:
            self._cmb_theme.setCurrentText(cur_theme)

        self._cmb_lang = QComboBox()
        self._cmb_lang.addItem("Türkçe (TR)", "tr")
        self._cmb_lang.addItem("English (EN)", "en")
        self._cmb_lang.setCurrentIndex(1 if get_lang() == "en" else 0)

        sink = _get_cmd_out(["pactl", "get-default-sink"]) if shutil.which("pactl") else "pw-cat"
        src = _get_cmd_out(["pactl", "get-default-source"]) if shutil.which("pactl") else "pw-cat"
        vosk_ok = (Path.home() / ".cache" / "vosk" / "vosk-model-small-tr-0.3").exists() or (
            Path.home() / ".cache" / "vosk" / "vosk-model-small-en-us-0.15"
        ).exists()

        def _led_lbl(ok: bool, text: str) -> QLabel:
            dot = '<span style="color:#22c55e;">●</span>' if ok else '<span style="color:#ef4444;">●</span>'
            lbl = QLabel(f"{dot} {text}")
            return lbl

        form.addRow("Mesh Node ID:", self._lbl_id)
        form.addRow(tr("Cihaz Adı:", "Device Name:"), self._ed_name)
        form.addRow(tr("Uyandırma Kelimesi:", "Wake Word:"), self._ed_wake)
        form.addRow(tr("Mesh Anahtarı:", "Mesh Key:"), self._ed_key)
        form.addRow(tr("Görünürlük:", "Visibility:"), self._chk_vis)
        form.addRow(tr("Göz Teması:", "Eye Theme:"), self._cmb_theme)
        form.addRow(tr("Dil / Language:", "Language / Dil:"), self._cmb_lang)
        form.addRow(tr("Hoparlör (Sink):", "Speaker (Sink):"), _led_lbl(sink != "-", sink[:44]))
        form.addRow(tr("Mikrofon (Source):", "Microphone (Source):"), _led_lbl(src != "-", src[:44]))
        form.addRow("Vosk Wake Model:", _led_lbl(vosk_ok, tr("Hazır", "Ready") if vosk_ok else tr("Eksik", "Missing")))
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_doc = QPushButton(tr("Sistem Tanı", "System Doctor"))
        btn_upd = QPushButton(tr("Güncelle", "Update"))
        btn_save = QPushButton(tr("Kaydet", "Save"))
        btn_doc.clicked.connect(self._run_doctor)
        btn_upd.clicked.connect(self._run_update)
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_doc)
        btn_row.addWidget(btn_upd)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _run_doctor(self) -> None:
        main_py = Path(__file__).resolve().parents[1] / "main.py"
        r = subprocess.run([sys.executable, str(main_py), "--doctor"], capture_output=True, text=True)
        QMessageBox.information(self, "Zhilly Sistem Tanı", (r.stdout or r.stderr)[-1800:])

    def _run_update(self) -> None:
        upd = shutil.which("zilli-update")
        if not upd:
            QMessageBox.warning(self, "Güncelleme", "zilli-update bulunamadı; önce ./install.sh çalıştırın.")
            return
        r = subprocess.run([upd], capture_output=True, text=True)
        QMessageBox.information(self, "Zhilly Güncelleme", (r.stdout or r.stderr)[-1500:])

    def _save(self) -> None:
        name = self._ed_name.text().strip()
        words = [w.strip().lower() for w in self._ed_wake.text().split(",") if w.strip()] or ["zilli"]
        key = self._ed_key.text().strip() or "zhilly-mesh"
        theme = self._cmb_theme.currentText()

        self._node_data["name"] = name or self._node_data.get("name", "zhilly")
        self._node_data["wake_words"] = words
        self._node_data["mesh_key"] = key
        self._node_data["visible"] = self._chk_vis.isChecked()
        NODE_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        NODE_CONFIG_PATH.write_text(json.dumps(self._node_data, indent=2, ensure_ascii=False), encoding="utf-8")

        set_lang(self._cmb_lang.currentData())
        print(f"SETTINGS_SAVED:{theme}", flush=True)
        self.accept()


def main() -> None:
    app = QApplication(sys.argv)
    dlg = SettingsDialog()
    dlg.exec_()


if __name__ == "__main__":
    main()
