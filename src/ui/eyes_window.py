import base64
import io
import json
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parents[1])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from i18n import tr

from PIL import Image

POS_FILE = Path.home() / ".config" / "xiaozhi-cardputer" / "eyes_pos.json"
ASSET_DIR = Path(__file__).resolve().parents[2] / "assets" / "eyes"


SCREEN_W = 190
CANVAS_H = 120
EYE_X = 16
SCALE = 0.8
FPS = 20

STATE_ANIM = {
    "standby": "sleep",
    "active_listen": "neutral",
    "active_thinking": "confused",
    "active_speaking": "happy",
}

EMOTION_MAP = {
    "happy": "happy",
    "laughing": "happy",
    "funny": "happy",
    "loving": "happy",
    "confident": "happy",
    "sad": "sad",
    "crying": "cry",
    "cry": "cry",
    "angry": "angry",
    "confused": "confused",
    "thinking": "confused",
    "shocked": "shocked",
    "surprised": "shocked",
    "winking": "winking",
    "neutral": "neutral",
    "sleepy": "sleep",
    "sleep": "sleep",
}


def _png_photo(img: Image.Image) -> tk.PhotoImage:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))


def _load_animation(name: str, with_listen_icon: bool) -> list[tk.PhotoImage]:
    files = sorted((ASSET_DIR / name).glob("*.png"))
    listen_files = sorted((ASSET_DIR / "listen").glob("*.png")) if with_listen_icon else []
    out = []
    out_w, out_h = int(SCREEN_W * SCALE), int(CANVAS_H * SCALE)
    for i, f in enumerate(files):
        eye = Image.open(f).convert("RGBA")
        canvas = Image.new("RGBA", (SCREEN_W, CANVAS_H), (0, 0, 0, 255))
        y = (CANVAS_H - eye.height) // 2 + 10
        canvas.alpha_composite(eye, (EYE_X, y))
        mirrored = eye.transpose(Image.FLIP_LEFT_RIGHT)
        canvas.alpha_composite(mirrored, (SCREEN_W - EYE_X - eye.width, y))
        if listen_files:
            icon = Image.open(listen_files[i % len(listen_files)]).convert("RGBA")
            canvas.alpha_composite(icon, ((SCREEN_W - icon.width) // 2, 4))
        out.append(_png_photo(canvas.resize((out_w, out_h), Image.LANCZOS)))
    return out


def main() -> None:
    root = tk.Tk()
    root.title("Zhilly")
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg="#000000")

    w, h = int(SCREEN_W * SCALE), int(CANVAS_H * SCALE)
    x = root.winfo_screenwidth() - w - 20
    y = root.winfo_screenheight() - h - 60
    try:
        saved = json.loads(POS_FILE.read_text())
        x = max(0, min(int(saved["x"]), root.winfo_screenwidth() - w))
        y = max(0, min(int(saved["y"]), root.winfo_screenheight() - h))
    except Exception:
        pass
    root.geometry(f"{w}x{h}+{x}+{y}")

    label = tk.Label(root, bg="#000000", bd=0, highlightthickness=0)
    label.pack(fill="both", expand=True)

    animations = {
        "standby": _load_animation(STATE_ANIM["standby"], False),
        "active_listen": _load_animation(STATE_ANIM["active_listen"], True),
        "active_thinking": _load_animation(STATE_ANIM["active_thinking"], False),
        "active_speaking": _load_animation(STATE_ANIM["active_speaking"], False),
    }
    for anim_name in set(EMOTION_MAP.values()):
        if anim_name not in animations:
            animations[anim_name] = _load_animation(anim_name, False)

    drag = {"sx": 0, "sy": 0, "wx": 0, "wy": 0, "moved": False}

    def on_press(event: tk.Event) -> str:
        drag.update(sx=event.x_root, sy=event.y_root, wx=root.winfo_x(), wy=root.winfo_y(), moved=False)
        return "break"

    def on_motion(event: tk.Event) -> str:
        dx, dy = event.x_root - drag["sx"], event.y_root - drag["sy"]
        if drag["moved"] or abs(dx) > 5 or abs(dy) > 5:
            drag["moved"] = True
            nx = max(0, min(drag["wx"] + dx, root.winfo_screenwidth() - w))
            ny = max(0, min(drag["wy"] + dy, root.winfo_screenheight() - h))
            root.geometry(f"{w}x{h}+{nx}+{ny}")
        return "break"

    def on_release(_event: tk.Event) -> str:
        if drag["moved"]:
            try:
                POS_FILE.parent.mkdir(parents=True, exist_ok=True)
                POS_FILE.write_text(json.dumps({"x": root.winfo_x(), "y": root.winfo_y()}))
            except Exception:
                pass
        else:
            print("CLICK", flush=True)
        return "break"

    label.bind("<ButtonPress-1>", on_press)
    label.bind("<B1-Motion>", on_motion)
    label.bind("<ButtonRelease-1>", on_release)

    menu = tk.Menu(root, tearoff=0, bg="#111827", fg="#e5e7eb", activebackground="#2563eb")
    menu.add_command(label=tr("Dinle / Uyut", "Listen / Sleep"), command=lambda: print("CLICK", flush=True))
    menu.add_command(label=tr("Boşta Sesleri Aç/Kapat", "Toggle Idle Sounds"), command=lambda: print("TOGGLE_IDLE_SOUND", flush=True))
    menu.add_command(label=tr("Terminali Gizle / Göster", "Hide / Show Terminal"), command=lambda: print("TOGGLE_TERMINAL", flush=True))

    def hide_eyes() -> None:
        print("HIDE", flush=True)
        root.destroy()

    menu.add_command(label=tr("Gözleri Gizle", "Hide Eyes"), command=hide_eyes)
    theme_menu = tk.Menu(menu, tearoff=0, bg="#111827", fg="#e5e7eb", activebackground="#2563eb")
    for t_key, t_lbl in (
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
    ):
        theme_menu.add_command(label=t_lbl, command=lambda k=t_key: print(f"THEME_SET:{k}", flush=True))
    menu.add_cascade(label=tr("Tema", "Theme"), menu=theme_menu)
    quiet_menu = tk.Menu(menu, tearoff=0, bg="#111827", fg="#e5e7eb", activebackground="#2563eb")
    quiet_menu.add_command(label=tr("Sakin Modu Aç / Kapat", "Toggle Quiet Mode"), command=lambda: print("QUIET_TOGGLE", flush=True))
    quiet_menu.add_command(label=tr("Ekranı Oku ve Anlat", "Read & Explain Screen"), command=lambda: print("QUIET_READ_SCREEN", flush=True))
    quiet_menu.add_command(label=tr("Ekrandakini Dinle ve Anlat", "Listen & Explain Audio"), command=lambda: print("QUIET_LISTEN_AUDIO", flush=True))
    menu.add_cascade(label=tr("Sakin Mod (Sessiz HUD)", "Quiet Mode (Silent HUD)"), menu=quiet_menu)
    menu.add_command(label=tr("Güncelle", "Update"), command=lambda: print("UPDATE_APP", flush=True))
    menu.add_separator()
    menu.add_command(label=tr("Çıkış", "Quit"), command=lambda: print("QUIT", flush=True))

    def on_right_click(event: tk.Event) -> str:
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    label.bind("<Button-3>", on_right_click)

    cmds: "queue.Queue[str]" = queue.Queue()

    def stdin_reader() -> None:
        for line in sys.stdin:
            cmds.put(line.strip())
        cmds.put("__quit__")

    threading.Thread(target=stdin_reader, daemon=True).start()

    current = {"state": "standby", "emotion": None, "idx": 0}

    def tick() -> None:
        try:
            while True:
                cmd = cmds.get_nowait()
                if cmd == "__quit__":
                    root.destroy()
                    return
                if cmd.startswith("emotion:"):
                    emo = EMOTION_MAP.get(cmd.split(":", 1)[1].strip().lower())
                    if emo and emo in animations:
                        current["emotion"] = emo
                        current["idx"] = 0
                elif cmd == "clear_emotion":
                    current["emotion"] = None
                elif cmd in animations and cmd != current["state"]:
                    current["state"] = cmd
                    if cmd == "standby":
                        current["emotion"] = None
                    current["idx"] = 0
        except queue.Empty:
            pass

        key = current["emotion"] if (current["emotion"] and current["state"] != "standby") else current["state"]
        frames = animations[key]
        photo = frames[current["idx"] % len(frames)]
        label.configure(image=photo)
        label.image = photo
        current["idx"] += 1
        root.after(int(1000 / FPS), tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
