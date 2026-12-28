import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np

from mcp.registry import McpRegistry
from security.guard import SecurityGuard

BAND_PROFILES: dict[str, tuple[int, int]] = {
    "ism433": (432, 436),
    "ism868": (867, 870),
    "lora": (863, 870),
    "fm": (88, 108),
    "airband": (118, 137),
    "adsb": (1088, 1092),
    "wifi24": (2400, 2485),
    "wifi5": (5150, 5250),
}

RF_BASELINE_DIR = Path.home() / ".config" / "zhilly-pc"


async def _run_exec(*args: str, timeout: float = 15.0) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    return proc.returncode or 0, (out or b"").decode("utf-8", errors="replace").strip()


def _parse_sweep_bins(raw: str) -> list[tuple[float, float]]:
    bins: dict[float, list[float]] = {}
    for line in raw.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            continue
        try:
            f_hz = float(parts[2])
            step_hz = float(parts[4])
            db_vals = [float(x) for x in parts[6:] if x]
        except ValueError:
            continue
        for idx, db in enumerate(db_vals):
            f_mhz = round((f_hz + idx * step_hz) / 1e6, 2)
            bins.setdefault(f_mhz, []).append(db)
    return sorted((f, sum(vs) / len(vs)) for f, vs in bins.items())


def _render_spectrum_png(bins: list[tuple[float, float]], title: str, out_path: Path) -> None:
    from PIL import Image, ImageDraw

    w, h = 900, 360
    img = Image.new("RGB", (w, h), (11, 18, 32))
    draw = ImageDraw.Draw(img)
    pad_l, pad_r, pad_t, pad_b = 56, 24, 36, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

    draw.rectangle([pad_l, pad_t, w - pad_r, h - pad_b], outline=(0, 240, 255), width=1)
    draw.text((pad_l, 10), title, fill=(0, 240, 255))

    if len(bins) >= 2:
        dbs = [b[1] for b in bins]
        lo_db, hi_db = min(dbs) - 3.0, max(dbs) + 3.0
        span_db = max(1.0, hi_db - lo_db)
        pts = []
        for i, (_, db) in enumerate(bins):
            x = pad_l + int((i / (len(bins) - 1)) * pw)
            y = pad_t + ph - int(((db - lo_db) / span_db) * ph)
            pts.append((x, y))
        draw.line(pts, fill=(0, 255, 136), width=2)
        draw.text((6, pad_t), f"{hi_db:.0f}dB", fill=(148, 163, 184))
        draw.text((6, h - pad_b - 12), f"{lo_db:.0f}dB", fill=(148, 163, 184))
        draw.text((pad_l, h - 26), f"{bins[0][0]:.1f} MHz", fill=(148, 163, 184))
        draw.text((w - pad_r - 80, h - 26), f"{bins[-1][0]:.1f} MHz", fill=(148, 163, 184))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def register_hackrf_tools(
    registry: McpRegistry,
    guard: SecurityGuard,
    on_toast: Callable[[str, str], None] | None = None,
) -> None:
    listen_state: dict[str, Any] = {"proc": None, "freq": 0.0, "mode": ""}

    async def sdr_scan(
        action: str = "sweep",
        band: str = "",
        start_mhz: int = 433,
        end_mhz: int = 435,
        plot: bool = False,
    ) -> str:
        if action == "info":
            lines = []
            if shutil.which("hackrf_info"):
                _, out = await _run_exec("hackrf_info", timeout=5.0)
                lines.append(f"[HackRF]\n{out[:700]}")
            if shutil.which("rtl_test"):
                _, out = await _run_exec("rtl_test", "-t", timeout=4.0)
                lines.append(f"[RTL-SDR]\n{out[:400]}")
            if not lines:
                return "HackRF/RTL-SDR araçları kurulu değil (sudo apt install hackrf)."
            return "\n\n".join(lines)

        b_key = band.strip().lower()
        if b_key in BAND_PROFILES:
            lo, hi = BAND_PROFILES[b_key]
        else:
            lo = max(1, min(6000, int(start_mhz)))
            hi = max(lo + 1, min(6000, int(end_mhz)))
            if hi - lo > 120:
                hi = lo + 120
            b_key = f"{lo}_{hi}"

        if action in ("sweep", "baseline_save", "baseline_check"):
            if not shutil.which("hackrf_sweep"):
                return "Hata: 'hackrf_sweep' bulunamadı (sudo apt install hackrf)."
            rc, out = await _run_exec(
                "hackrf_sweep", "-f", f"{lo}:{hi}", "-N", "2", "-w", "500000",
                timeout=14.0,
            )
            if rc != 0:
                return f"hackrf_sweep hatası: {out[:400]}"
            bins = _parse_sweep_bins(out)
            if not bins:
                return f"{lo}-{hi} MHz tarandı ancak geçerli spektrum satırı okunamadı."

            base_file = RF_BASELINE_DIR / f"rf_baseline_{b_key}.json"
            if action == "baseline_save":
                RF_BASELINE_DIR.mkdir(parents=True, exist_ok=True)
                base_file.write_text(json.dumps({str(f): db for f, db in bins}), encoding="utf-8")
                return f"RF temel çizgisi kaydedildi ({lo}-{hi} MHz, {len(bins)} nokta): {base_file}"

            if action == "baseline_check":
                if not base_file.exists():
                    return f"'{b_key}' için kayıtlı RF temel çizgisi yok; önce action='baseline_save' ile kaydedin."
                saved = json.loads(base_file.read_text(encoding="utf-8"))
                spikes = []
                for f, db in bins:
                    prev = saved.get(str(f))
                    if prev is not None and (db - float(prev)) >= 8.0:
                        spikes.append((db - float(prev), f, db))
                if not spikes:
                    return f"RF temiz ({lo}-{hi} MHz): temel çizgiye göre +8 dB üzeri yeni sinyal yok."
                spikes.sort(reverse=True)
                top_s = "\n".join(f"- {f:.2f} MHz: {db:.1f} dB (+{delta:.1f} dB)" for delta, f, db in spikes[:6])
                if on_toast:
                    on_toast("RF Anomali", f"{lo}-{hi} MHz: {len(spikes)} yeni sinyal!")
                return f"RF Anomali Tespiti ({lo}-{hi} MHz):\n{top_s}"

            peaks = sorted(bins, key=lambda x: x[1], reverse=True)
            avg_db = sum(b[1] for b in bins) / len(bins)
            top = "\n".join(f"- {f:.2f} MHz: {db:.1f} dB" for f, db in peaks[:6])
            msg = f"Pasif RF Spektrum ({lo}-{hi} MHz | Zemin: {avg_db:.1f} dB):\n{top}"
            if plot:
                desk = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
                out_png = desk / f"zhilly_rf_{b_key}_{int(time.time())}.png"
                _render_spectrum_png(bins, f"Zhilly HackRF Spectrum ({lo}-{hi} MHz)", out_png)
                msg += f"\nGrafik kaydedildi: {out_png}"
            return msg

        return f"Bilinmeyen sdr_scan eylemi: {action}"

    async def hackrf_decode_433(duration_sec: int = 8, freq_mhz: float = 433.92) -> str:
        if not shutil.which("rtl_433"):
            return "Hata: 'rtl_433' kurulu değil (sudo apt install rtl-433)."
        dur = max(3, min(25, int(duration_sec)))
        rc, out = await _run_exec(
            "rtl_433", "-d", "driver=hackrf", "-f", f"{freq_mhz}M", "-F", "json", "-T", str(dur),
            timeout=float(dur + 8),
        )
        if rc != 0 and "driver" in out.lower():
            rc, out = await _run_exec(
                "rtl_433", "-f", f"{freq_mhz}M", "-F", "json", "-T", str(dur),
                timeout=float(dur + 8),
            )
        seen: dict[tuple[str, str], dict[str, Any]] = {}
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                obj = json.loads(line)
                key = (str(obj.get("model") or "Bilinmeyen"), str(obj.get("id") or "-"))
                seen[key] = obj
            except Exception:
                continue
        if not seen:
            return f"{freq_mhz} MHz üzerinde {dur} sn dinlendi; çözümlenen sensör/TPMS paketi yok."
        lines = [f"Çözümlenen 433/868 MHz cihazları ({len(seen)} adet):"]
        for (model, dev_id), obj in list(seen.items())[:12]:
            extras = [
                f"{k}={obj[k]}"
                for k in ("temperature_C", "humidity", "pressure_kPa", "battery_ok", "channel")
                if k in obj
            ]
            lines.append(f"- {model} (ID: {dev_id})" + (f" | {', '.join(extras)}" if extras else ""))
        return "\n".join(lines)

    async def hackrf_adsb(duration_sec: int = 8) -> str:
        for p in (Path("/run/dump1090-fa/aircraft.json"), Path("/run/readsb/aircraft.json")):
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    ac = data.get("aircraft") or []
                    if ac:
                        lines = [f"Canlı ADS-B Uçakları ({len(ac)} adet):"]
                        for a in ac[:12]:
                            cs = str(a.get("flight") or a.get("hex") or "?").strip()
                            alt = a.get("alt_baro", a.get("alt_geom", "-"))
                            spd = a.get("gs", "-")
                            lines.append(f"- {cs} | İrtifa: {alt} ft | Hız: {spd} kt")
                        return "\n".join(lines)
                except Exception:
                    pass
        if shutil.which("dump1090"):
            dur = max(3, min(15, int(duration_sec)))
            proc = await asyncio.create_subprocess_exec(
                "dump1090", "--quiet", "--raw",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            try:
                await asyncio.sleep(dur)
                proc.terminate()
                out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=3.0)
                lines = [ln for ln in (out_b or b"").decode("utf-8", errors="replace").splitlines() if ln.startswith("*")]
                return f"1090 MHz ham ADS-B çerçevesi yakalandı: {len(lines)} paket."
            except Exception:
                proc.kill()
        return "ADS-B için çalışan dump1090/readsb servisi bulunamadı (dump1090-fa veya readsb kurabilirsiniz)."

    async def hackrf_iq_capture(freq_mhz: float = 433.92, duration_sec: int = 2, sample_rate_mhz: int = 2) -> str:
        if not shutil.which("hackrf_transfer"):
            return "Hata: 'hackrf_transfer' kurulu değil (sudo apt install hackrf)."
        dur = max(1, min(8, int(duration_sec)))
        sr_hz = max(2, min(20, int(sample_rate_mhz))) * 1_000_000
        f_hz = int(float(freq_mhz) * 1_000_000)
        n_samples = sr_hz * dur
        desk = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
        out_file = desk / f"zhilly_iq_{int(freq_mhz * 100)}MHz_{int(time.time())}.cs8"
        guard.check_path(str(out_file))

        rc, out = await _run_exec(
            "hackrf_transfer", "-r", str(out_file), "-f", str(f_hz), "-s", str(sr_hz),
            "-n", str(n_samples), "-l", "32", "-g", "32",
            timeout=float(dur + 10),
        )
        if rc != 0 or not out_file.exists():
            return f"IQ kayıt hatası: {out[:400]}"

        raw = np.fromfile(out_file, dtype=np.int8, count=min(2_000_000, n_samples * 2))
        if raw.size >= 2:
            iq = raw[0::2].astype(np.float32) + 1j * raw[1::2].astype(np.float32)
            rms = float(np.sqrt(np.mean(np.abs(iq) ** 2)))
            peak = float(np.max(np.abs(iq)))
        else:
            rms, peak = 0.0, 0.0
        size_mb = out_file.stat().st_size / (1024 * 1024)
        return (
            f"Pasif IQ kaydı tamamlandı: {out_file} ({size_mb:.2f} MB)\n"
            f"- Frekans: {freq_mhz} MHz | Örnekleme: {sample_rate_mhz} MSPS | RMS: {rms:.2f} | Tepe: {peak:.2f}"
        )

    async def hackrf_listen(action: str = "status", freq_mhz: float = 101.5, mode: str = "fm") -> str:
        if action == "status":
            p = listen_state["proc"]
            if p is not None and p.returncode is None:
                return f"HackRF dinleme aktif: {listen_state['freq']} MHz ({listen_state['mode']})"
            return "HackRF dinleme kapalı."

        if action == "stop":
            p = listen_state["proc"]
            if p is not None and p.returncode is None:
                p.terminate()
                try:
                    await asyncio.wait_for(p.wait(), timeout=3.0)
                except Exception:
                    p.kill()
            listen_state["proc"] = None
            return "HackRF dinleme durduruldu."

        if action == "start":
            if listen_state["proc"] is not None and listen_state["proc"].returncode is None:
                listen_state["proc"].terminate()
            rx_bin = shutil.which("rx_fm") or shutil.which("rtl_fm")
            if not rx_bin or not shutil.which("aplay"):
                return "Canlı dinleme için 'rx_fm' (veya 'rtl_fm') ve 'aplay' gerekli."
            mod = "am" if mode == "am" else "wbfm"
            rate = "12k" if mod == "am" else "170k"
            cmd = f"{rx_bin} -f {freq_mhz}M -M {mod} -s {rate} -r 48k - | aplay -r 48000 -f S16_LE -t raw -c 1"
            proc = await asyncio.create_subprocess_shell(
                cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            listen_state.update(proc=proc, freq=freq_mhz, mode=mod)
            return f"HackRF pasif dinleme başlatıldı: {freq_mhz} MHz ({mod.upper()})"

        return f"Bilinmeyen hackrf_listen eylemi: {action}"

    registry.register(
        "sdr_scan",
        "HackRF/RTL-SDR cihaz bilgisini okur (info), bant profili veya MHz aralığında pasif RF spektrum taraması yapar (sweep, plot=true ile grafik çizer), RF baseline kaydeder/karşılaştırır.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["info", "sweep", "baseline_save", "baseline_check"]},
                "band": {"type": "string", "enum": ["", "ism433", "ism868", "lora", "fm", "airband", "adsb", "wifi24", "wifi5"]},
                "start_mhz": {"type": "integer"},
                "end_mhz": {"type": "integer"},
                "plot": {"type": "boolean"},
            },
            "required": ["action"],
        },
        sdr_scan,
    )
    registry.register(
        "hackrf_decode_433",
        "433/868 MHz bandındaki hava istasyonu, sıcaklık/nem ve TPMS sensörlerini rtl_433 ile pasif olarak çözümler.",
        {
            "type": "object",
            "properties": {
                "duration_sec": {"type": "integer"},
                "freq_mhz": {"type": "number"},
            },
        },
        hackrf_decode_433,
    )
    registry.register(
        "hackrf_adsb",
        "1090 MHz ADS-B uçak yayınlarını pasif olarak okuyup yakındaki uçakları (çağrı kodu, irtifa, hız) listeler.",
        {
            "type": "object",
            "properties": {
                "duration_sec": {"type": "integer"},
            },
        },
        hackrf_adsb,
    )
    registry.register(
        "hackrf_iq_capture",
        "Belirtilen frekanstan HackRF ile pasif IQ (.cs8) kaydı alır ve sinyal RMS/tepe gücünü analiz eder.",
        {
            "type": "object",
            "properties": {
                "freq_mhz": {"type": "number"},
                "duration_sec": {"type": "integer"},
                "sample_rate_mhz": {"type": "integer"},
            },
        },
        hackrf_iq_capture,
    )
    registry.register(
        "hackrf_listen",
        "FM radyo veya AM hava bandı (airband) frekanslarını pasif olarak dinler (start/stop/status).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "stop", "status"]},
                "freq_mhz": {"type": "number"},
                "mode": {"type": "string", "enum": ["fm", "am"]},
            },
            "required": ["action"],
        },
        hackrf_listen,
    )
