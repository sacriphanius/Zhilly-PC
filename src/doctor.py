import importlib
import shutil
import sys
from pathlib import Path

from audio.pipewire_io import _pw_cat_supports_raw


def run_doctor() -> int:
    checks: list[tuple[str, bool, str]] = []

    py_ok = sys.version_info >= (3, 10)
    checks.append(("Python >= 3.10", py_ok, f"{sys.version.split()[0]}"))

    for mod, pkg in (
        ("aiohttp", "aiohttp"),
        ("websockets", "websockets"),
        ("numpy", "numpy"),
        ("PIL", "Pillow"),
        ("PyQt5.QtWidgets", "python3-pyqt5"),
        ("tkinter", "python3-tk"),
        ("vosk", "vosk"),
        ("shazamio", "shazamio"),
    ):
        try:
            importlib.import_module(mod)
            checks.append((f"Python: {mod}", True, "kurulu"))
        except Exception as exc:
            checks.append((f"Python: {mod}", False, f"eksik ({pkg}: {exc})"))

    try:
        from audio.opus_codec import OpusCodec

        c = OpusCodec()
        c.close()
        checks.append(("Codec: libopus", True, "hazır"))
    except Exception as exc:
        checks.append(("Codec: libopus", False, f"eksik (libopus0: {exc})"))

    for tool, hint in (
        ("pw-cat", "pipewire-bin"),
        ("parec", "pulseaudio-utils"),
        ("ffmpeg", "ffmpeg"),
        ("tesseract", "tesseract-ocr"),
        ("xdotool", "xdotool"),
        ("wmctrl", "wmctrl"),
        ("scrot", "scrot"),
        ("notify-send", "libnotify-bin"),
        ("playerctl", "playerctl"),
    ):
        path = shutil.which(tool)
        checks.append((f"CLI: {tool}", bool(path), path or f"eksik ({hint})"))

    raw_flag = _pw_cat_supports_raw()
    checks.append(("PipeWire pw-cat --raw", True, "destekli" if raw_flag else "gerekmiyor (1.0.0)"))

    vosk_root = Path.home() / ".cache" / "vosk"
    tr_model = vosk_root / "vosk-model-small-tr-0.3"
    en_model = vosk_root / "vosk-model-small-en-us-0.15"
    if tr_model.exists():
        checks.append(("Vosk Model", True, str(tr_model)))
    elif en_model.exists():
        checks.append(("Vosk Model", True, str(en_model)))
    else:
        checks.append(("Vosk Model", False, f"bulunamadı ({vosk_root})"))

    print("\n=== Zhilly PC Sistem Tanı Raporu (--doctor) ===")
    failures = 0
    for name, ok, detail in checks:
        tag = "[OK]" if ok else "[EKSIK]"
        if not ok:
            failures += 1
        print(f"  {tag:8s} {name:26s} -> {detail}")
    print(f"\nSonuç: {len(checks) - failures}/{len(checks)} kontrol başarılı.")
    if failures:
        print("Eksikler için './install.sh' betiğini çalıştırabilirsiniz.")
    return 0 if failures == 0 else 1
