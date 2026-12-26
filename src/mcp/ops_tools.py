import asyncio
import glob
import os
import re
import shutil
import time
from typing import Any, Callable

from mcp.registry import McpRegistry
from security.guard import SecurityGuard


async def _run_exec(*args: str, timeout: float = 10.0) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace").strip()


def register_ops_tools(
    registry: McpRegistry,
    guard: SecurityGuard,
    on_toast: Callable[[str, str], None] | None = None,
    on_focus: Callable[[int, int], None] | None = None,
) -> None:
    focus_state: dict[str, Any] = {"task": None, "end_at": 0.0, "label": "", "dnd": False}

    async def _set_dnd(enable: bool) -> None:
        if shutil.which("qdbus"):
            try:
                await _run_exec(
                    "qdbus", "org.kde.plasmashell", "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications.Inhibit" if enable else "org.freedesktop.Notifications.UnInhibit",
                    timeout=2.0,
                )
            except Exception:
                pass
        if shutil.which("gsettings"):
            try:
                val = "false" if enable else "true"
                await _run_exec("gsettings", "set", "org.gnome.desktop.notifications", "show-banners", val, timeout=2.0)
            except Exception:
                pass

    async def focus_timer(action: str = "start", minutes: int = 25, label: str = "Odak Modu", dnd: bool = True) -> str:
        if action == "status":
            t = focus_state["task"]
            if t is None or t.done():
                return "Aktif odak zamanlayıcısı yok."
            rem = max(0, int(focus_state["end_at"] - time.monotonic()))
            m, s = divmod(rem, 60)
            return f"Odak Modu ({focus_state['label']}): kalan {m:02d}:{s:02d}"

        if action == "stop":
            t = focus_state["task"]
            if t is not None and not t.done():
                t.cancel()
            focus_state["task"] = None
            if focus_state["dnd"]:
                await _set_dnd(False)
                focus_state["dnd"] = False
            if on_focus:
                on_focus(0, 0)
            if on_toast:
                on_toast("Odak Modu", "Odak oturumu durduruldu.")
            return "Odak Modu durduruldu."

        if action == "start":
            mins = max(1, min(180, int(minutes)))
            total_sec = mins * 60
            t = focus_state["task"]
            if t is not None and not t.done():
                t.cancel()
            focus_state["end_at"] = time.monotonic() + total_sec
            focus_state["label"] = label.strip() or "Odak Modu"
            if dnd:
                await _set_dnd(True)
                focus_state["dnd"] = True

            async def _runner() -> None:
                try:
                    while True:
                        rem = int(focus_state["end_at"] - time.monotonic())
                        if rem <= 0:
                            break
                        if on_focus:
                            on_focus(rem, total_sec)
                        await asyncio.sleep(1.0)
                    if focus_state["dnd"]:
                        await _set_dnd(False)
                        focus_state["dnd"] = False
                    if on_focus:
                        on_focus(0, 0)
                    if on_toast:
                        on_toast("Odak Süresi Doldu", f"{focus_state['label']} ({mins} dk) tamamlandı! Mola zamanı.")
                except asyncio.CancelledError:
                    if on_focus:
                        on_focus(0, 0)

            focus_state["task"] = asyncio.create_task(_runner())
            if on_focus:
                on_focus(total_sec, total_sec)
            if on_toast:
                on_toast("Odak Modu Başladı", f"{focus_state['label']} — {mins} dakika geri sayım aktif.")
            return f"Odak Modu başlatıldı: {focus_state['label']} ({mins} dk, DND={'açık' if dnd else 'kapalı'})."

        return f"Bilinmeyen focus_timer eylemi: {action}"

    async def serial_bridge(
        action: str = "list",
        port: str = "",
        baud: int = 115200,
        send_text: str = "",
        duration: float = 2.5,
    ) -> str:
        ports = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
        if action == "list":
            if not ports:
                return "Bağlı USB seri port (/dev/ttyUSB* veya /dev/ttyACM*) bulunamadı."
            return "Bulunan seri portlar:\n" + "\n".join(f"- {p}" for p in ports)

        target = port.strip() or (ports[0] if ports else "")
        if not target or not re.fullmatch(r"/dev/tty(USB|ACM)\d+", target):
            return f"Geçersiz veya bulunamayan seri port: {target or '(yok)'}"
        if not os.path.exists(target):
            return f"Seri port mevcut değil: {target}"

        import select
        import termios

        baud_map = {
            9600: termios.B9600,
            19200: termios.B19200,
            38400: termios.B38400,
            57600: termios.B57600,
            115200: termios.B115200,
        }
        b_const = baud_map.get(int(baud), termios.B115200)
        dur = max(0.3, min(8.0, float(duration)))

        def _io_sync() -> str:
            fd = os.open(target, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            try:
                attrs = termios.tcgetattr(fd)
                attrs[0] = 0
                attrs[1] = 0
                attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
                attrs[3] = 0
                attrs[4] = b_const
                attrs[5] = b_const
                termios.tcsetattr(fd, termios.TCSANOW, attrs)
                if action == "send" and send_text:
                    os.write(fd, (send_text.strip() + "\n").encode("utf-8"))
                chunks: list[bytes] = []
                deadline = time.monotonic() + dur
                while time.monotonic() < deadline:
                    r, _, _ = select.select([fd], [], [], 0.2)
                    if r:
                        data = os.read(fd, 4096)
                        if data:
                            chunks.append(data)
                raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
                return raw or "(Veri gelmedi)"
            finally:
                os.close(fd)

        try:
            out = await asyncio.to_thread(_io_sync)
            return f"[{target} @ {baud}]\n{out[:2000]}"
        except PermissionError:
            return f"İzin hatası: {target} için 'sudo usermod -aG dialout $USER' gerekebilir."
        except Exception as exc:
            return f"Seri port hatası ({target}): {exc}"

    async def sdr_scan(action: str = "info", start_mhz: int = 433, end_mhz: int = 435) -> str:
        if action == "info":
            lines = []
            if shutil.which("hackrf_info"):
                _, out = await _run_exec("hackrf_info", timeout=5.0)
                lines.append(f"[HackRF]\n{out[:600]}")
            if shutil.which("rtl_test"):
                _, out = await _run_exec("rtl_test", "-t", timeout=4.0)
                lines.append(f"[RTL-SDR]\n{out[:400]}")
            if not lines:
                return "HackRF/RTL-SDR araçları kurulu değil (hackrf / rtl-sdr paketleri)."
            return "\n\n".join(lines)

        if action == "sweep":
            if not shutil.which("hackrf_sweep"):
                return "Hata: 'hackrf_sweep' bulunamadı (sudo apt install hackrf)."
            lo = max(1, min(6000, int(start_mhz)))
            hi = max(lo + 1, min(6000, int(end_mhz)))
            if hi - lo > 100:
                hi = lo + 100
            rc, out = await _run_exec(
                "hackrf_sweep", "-f", f"{lo}:{hi}", "-N", "2", "-w", "500000",
                timeout=12.0,
            )
            if rc != 0:
                return f"hackrf_sweep hatası: {out[:400]}"
            peaks: list[tuple[float, float]] = []
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 7:
                    try:
                        f_hz = float(parts[2])
                        db_vals = [float(x) for x in parts[6:] if x]
                        if db_vals:
                            peaks.append((max(db_vals), f_hz / 1e6))
                    except ValueError:
                        continue
            if not peaks:
                return f"{lo}-{hi} MHz tarandı ancak geçerli spektrum satırı okunamadı."
            peaks.sort(reverse=True)
            top = "\n".join(f"- {freq:.2f} MHz: {pwr:.1f} dB" for pwr, freq in peaks[:5])
            return f"Pasif RF Spektrum Özeti ({lo}-{hi} MHz):\n{top}"

        return f"Bilinmeyen sdr_scan eylemi: {action}"

    async def docker_ops(action: str = "ps", container: str = "", tail: int = 40) -> str:
        if not shutil.which("docker"):
            return "Hata: 'docker' kurulu değil."
        if action == "ps":
            _, out = await _run_exec("docker", "ps", "-a", "--format", "{{.Names}} | {{.Status}} | {{.Ports}}")
            return out or "Çalışan veya kayıtlı Docker konteyneri yok."
        if action == "stats":
            _, out = await _run_exec("docker", "stats", "--no-stream", "--format", "{{.Name}}: CPU={{.CPUPerc}} MEM={{.MemUsage}}")
            return out or "Aktif Docker konteyneri yok."
        cname = container.strip()
        if not cname or not re.fullmatch(r"[A-Za-z0-9_.-]+", cname):
            return f"Geçersiz konteyner adı: {cname or '(boş)'}"
        if action == "logs":
            n = max(5, min(200, int(tail)))
            _, out = await _run_exec("docker", "logs", "--tail", str(n), cname, timeout=8.0)
            return out[-2500:] or f"{cname} için log boş."
        if action in ("start", "stop", "restart"):
            rc, out = await _run_exec("docker", action, cname, timeout=15.0)
            return f"Docker {action} ({cname}): {'OK' if rc == 0 else out}"
        return f"Bilinmeyen docker_ops eylemi: {action}"

    async def port_service_ops(
        action: str = "list_ports",
        port: int = 0,
        service: str = "",
        confirmed: bool = False,
    ) -> str:
        if action == "list_ports":
            if shutil.which("ss"):
                _, out = await _run_exec("ss", "-ltnup")
                return "\n".join(out.splitlines()[:35]) or "Dinleyen port yok."
            return "Hata: 'ss' aracı bulunamadı."

        if action == "who_uses_port":
            p = int(port)
            if p <= 0 or p > 65535:
                return "Geçersiz port numarası."
            _, out = await _run_exec("ss", "-ltnup", f"sport = :{p}")
            return out or f"Port {p} üzerinde dinleyen süreç bulunamadı."

        if action == "kill_port":
            p = int(port)
            if p <= 0 or p > 65535:
                return "Geçersiz port numarası."
            if not confirmed:
                return f"Onay gerekiyor: {p} portundaki süreci sonlandırmak için confirmed=true ile tekrar onaylayın."
            if shutil.which("fuser"):
                rc, out = await _run_exec("fuser", "-k", f"{p}/tcp")
                return f"Port {p}/tcp sonlandırıldı." if rc == 0 else (out or f"Port {p} kapatılamadı.")
            return "Hata: 'fuser' bulunamadı."

        if action in ("service_status", "service_start", "service_stop", "service_restart"):
            svc = service.strip()
            if not svc or not re.fullmatch(r"[A-Za-z0-9_.@-]+", svc):
                return f"Geçersiz servis adı: {svc or '(boş)'}"
            sub = action.replace("service_", "")
            rc, out = await _run_exec("systemctl", "--user", sub, svc, timeout=10.0)
            return out or f"systemctl --user {sub} {svc}: {'OK' if rc == 0 else f'kod {rc}'}"

        return f"Bilinmeyen port_service_ops eylemi: {action}"

    registry.register(
        "focus_timer",
        "Pomodoro / Odak Modu zamanlayıcısını başlatır (start), durdurur (stop) veya kalan süreyi gösterir (status); isteğe bağlı Rahatsız Etme (DND) modunu açar.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "stop", "status"]},
                "minutes": {"type": "integer"},
                "label": {"type": "string"},
                "dnd": {"type": "boolean"},
            },
            "required": ["action"],
        },
        focus_timer,
    )
    registry.register(
        "serial_bridge",
        "USB seri portlardaki (/dev/ttyUSB*, /dev/ttyACM*) ESP32/Arduino/sensör cihazlarını listeler, veri okur veya komut gönderir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "read", "send"]},
                "port": {"type": "string"},
                "baud": {"type": "integer"},
                "send_text": {"type": "string"},
                "duration": {"type": "number"},
            },
            "required": ["action"],
        },
        serial_bridge,
    )
    registry.register(
        "sdr_scan",
        "Bağlı HackRF/RTL-SDR cihaz bilgisini okur (info) veya belirtilen MHz aralığında pasif RF spektrum taraması yapar (sweep).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["info", "sweep"]},
                "start_mhz": {"type": "integer"},
                "end_mhz": {"type": "integer"},
            },
            "required": ["action"],
        },
        sdr_scan,
    )
    registry.register(
        "docker_ops",
        "Docker konteynerlarını listeler (ps), kaynak kullanımını/loglarını gösterir (stats/logs) veya başlatır/durdurur/yeniden başlatır.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["ps", "stats", "logs", "start", "stop", "restart"]},
                "container": {"type": "string"},
                "tail": {"type": "integer"},
            },
            "required": ["action"],
        },
        docker_ops,
    )
    registry.register(
        "port_service_ops",
        "Yerel portları dinleyen süreçleri listeler, belirli bir portu kullanan süreci bulur/kapatır ve kullanıcı systemd servislerini yönetir.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list_ports", "who_uses_port", "kill_port", "service_status", "service_start", "service_stop", "service_restart"],
                },
                "port": {"type": "integer"},
                "service": {"type": "string"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["action"],
        },
        port_service_ops,
    )
