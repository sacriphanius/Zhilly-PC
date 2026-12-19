import asyncio
import json
import re
import shlex
import shutil
import tempfile
from pathlib import Path

from mcp.job_manager import JobManager
from mcp.registry import McpRegistry
from security.guard import SecurityGuard


def _default_out(src: Path, suffix: str, ext: str | None = None) -> Path:
    new_ext = ext if ext else src.suffix
    return src.with_name(f"{src.stem}_{suffix}{new_ext}")


def register_video_tools(
    registry: McpRegistry,
    guard: SecurityGuard,
    jobs: JobManager | None = None,
) -> None:
    async def _dispatch_ffmpeg(cmd: str, out_file: Path, background: bool = True) -> str:
        if background and jobs is not None:
            info = await jobs.start_job(cmd)
            return json.dumps(
                {"job_id": info.job_id, "status": info.status, "output": str(out_file)},
                ensure_ascii=False,
            )
        proc = await asyncio.create_subprocess_shell(
            cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        out, _ = await proc.communicate()
        if proc.returncode == 0 and out_file.exists():
            return f"Video işlemi tamamlandı: {out_file}"
        return f"FFmpeg hatası: {(out or b'').decode('utf-8', errors='replace')[-600:]}"

    async def video_edit(
        action: str,
        input_path: str,
        output_path: str = "",
        start: str = "00:00:00",
        end: str = "",
        speed: float = 1.5,
        overlay_path: str = "",
        subtitle_path: str = "",
        region: str = "100,100,300,120",
        background: bool = True,
    ) -> str:
        if not shutil.which("ffmpeg"):
            return "Hata: 'ffmpeg' kurulu değil."
        src = guard.check_path(input_path)
        if not src.is_file():
            return f"Video dosyası bulunamadı: {src}"

        q_src = shlex.quote(str(src))

        if action == "trim":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "trim")
            end_arg = f"-to {shlex.quote(end)}" if end else ""
            cmd = f"ffmpeg -y -ss {shlex.quote(start)} {end_arg} -i {q_src} -c copy {shlex.quote(str(dst))}"
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "speed":
            spd = max(0.25, min(speed, 4.0))
            dst = guard.check_path(output_path) if output_path else _default_out(src, f"{spd}x")
            v_pts = round(1.0 / spd, 4)
            atempo = max(0.5, min(spd, 2.0))
            cmd = (
                f"ffmpeg -y -i {q_src} "
                f"-filter_complex '[0:v]setpts={v_pts}*PTS[v];[0:a]atempo={atempo}[a]' "
                f"-map '[v]' -map '[a]' {shlex.quote(str(dst))}"
            )
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "shorts":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "shorts", ".mp4")
            vf = (
                "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
                "crop=1080:1920,boxblur=20:5[bg];"
                "[0:v]scale=1080:-2[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2"
            )
            cmd = f"ffmpeg -y -i {q_src} -filter_complex '{vf}' -c:a copy {shlex.quote(str(dst))}"
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "enhance_audio":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "clean_audio")
            cmd = (
                f"ffmpeg -y -i {q_src} -c:v copy "
                f"-af 'highpass=f=80,afftdn,loudnorm' {shlex.quote(str(dst))}"
            )
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "blur_region":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "blurred")
            parts = [p.strip() for p in region.split(",")]
            if len(parts) != 4 or not all(p.isdigit() for p in parts):
                return "Hata: region 'x,y,w,h' formatında olmalıdır (ör. '100,100,300,120')."
            x, y, w, h = parts
            vf = f"[0:v]crop={w}:{h}:{x}:{y},boxblur=15[b];[0:v][b]overlay={x}:{y}"
            cmd = f"ffmpeg -y -i {q_src} -filter_complex '{vf}' -c:a copy {shlex.quote(str(dst))}"
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "watermark":
            if not overlay_path:
                return "Hata: Filigran için 'overlay_path' gerekli."
            ov = guard.check_path(overlay_path)
            if not ov.is_file():
                return f"Logo dosyası bulunamadı: {ov}"
            dst = guard.check_path(output_path) if output_path else _default_out(src, "watermarked")
            cmd = (
                f"ffmpeg -y -i {q_src} -i {shlex.quote(str(ov))} "
                f"-filter_complex '[1:v]scale=120:-1[wm];[0:v][wm]overlay=W-w-20:20' "
                f"-c:a copy {shlex.quote(str(dst))}"
            )
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "thumbnail":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "thumb", ".png")
            cmd = f"ffmpeg -y -ss {shlex.quote(start)} -i {q_src} -frames:v 1 {shlex.quote(str(dst))}"
            return await _dispatch_ffmpeg(cmd, dst, False)

        if action == "gif":
            dst = guard.check_path(output_path) if output_path else _default_out(src, "clip", ".gif")
            end_arg = f"-to {shlex.quote(end)}" if end else "-t 6"
            cmd = (
                f"ffmpeg -y -ss {shlex.quote(start)} {end_arg} -i {q_src} "
                f"-vf 'fps=12,scale=640:-1:flags=lanczos' {shlex.quote(str(dst))}"
            )
            return await _dispatch_ffmpeg(cmd, dst, background)

        if action == "burn_subtitles":
            if not subtitle_path:
                return "Hata: 'subtitle_path' (.srt) gerekli."
            sub = guard.check_path(subtitle_path)
            if not sub.is_file():
                return f"Altyazı dosyası bulunamadı: {sub}"
            dst = guard.check_path(output_path) if output_path else _default_out(src, "subbed")
            esc = str(sub).replace(":", r"\:")
            cmd = f"ffmpeg -y -i {q_src} -vf subtitles={shlex.quote(esc)} -c:a copy {shlex.quote(str(dst))}"
            return await _dispatch_ffmpeg(cmd, dst, background)

        return f"Desteklenmeyen video_edit eylemi: {action}"

    async def video_remove_silence(
        input_path: str,
        output_path: str = "",
        noise_db: str = "-35dB",
        min_silence: float = 0.6,
    ) -> str:
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            return "Hata: 'ffmpeg' ve 'ffprobe' gerekli."
        src = guard.check_path(input_path)
        if not src.is_file():
            return f"Video dosyası bulunamadı: {src}"
        dst = guard.check_path(output_path) if output_path else _default_out(src, "nosilence")

        p_dur = await asyncio.create_subprocess_exec(
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(src),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        dur_out, _ = await p_dur.communicate()
        try:
            total_dur = float(dur_out.decode().strip())
        except ValueError:
            return "Video süresi okunamadı."

        p_sil = await asyncio.create_subprocess_exec(
            "ffmpeg", "-i", str(src),
            "-af", f"silencedetect=noise={noise_db}:d={min_silence}",
            "-f", "null", "-",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, sil_err = await p_sil.communicate()
        log_txt = (sil_err or b"").decode("utf-8", errors="replace")

        starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", log_txt)]
        ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", log_txt)]
        if not starts:
            return "Videoda kesilecek belirgin sessizlik bulunamadı."

        keep_segs: list[tuple[float, float]] = []
        cur = 0.0
        for i, s_t in enumerate(starts):
            if s_t - cur > 0.15:
                keep_segs.append((cur, s_t))
            cur = ends[i] if i < len(ends) else total_dur
        if total_dur - cur > 0.15:
            keep_segs.append((cur, total_dur))

        if not keep_segs:
            return "Konuşma bölümü bulunamadı."

        fc_parts = []
        concat_in = []
        for idx, (st, en) in enumerate(keep_segs[:60]):
            fc_parts.append(f"[0:v]trim=start={st:.3f}:end={en:.3f},setpts=PTS-STARTPTS[v{idx}]")
            fc_parts.append(f"[0:a]atrim=start={st:.3f}:end={en:.3f},asetpts=PTS-STARTPTS[a{idx}]")
            concat_in.append(f"[v{idx}][a{idx}]")
        n = len(concat_in)
        fc = ";".join(fc_parts) + f";{''.join(concat_in)}concat=n={n}:v=1:a=1[outv][outa]"
        cmd = (
            f"ffmpeg -y -i {shlex.quote(str(src))} -filter_complex {shlex.quote(fc)} "
            f"-map '[outv]' -map '[outa]' {shlex.quote(str(dst))}"
        )
        return await _dispatch_ffmpeg(cmd, dst, background=True)

    async def video_merge(input_paths: list[str], output_path: str = "") -> str:
        if not shutil.which("ffmpeg"):
            return "Hata: 'ffmpeg' kurulu değil."
        if len(input_paths) < 2:
            return "En az 2 video yolu gerekli."
        files = [guard.check_path(p) for p in input_paths]
        for f in files:
            if not f.is_file():
                return f"Dosya bulunamadı: {f}"
        dst = guard.check_path(output_path) if output_path else _default_out(files[0], "merged")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as lst:
            for f in files:
                lst.write(f"file '{str(f)}'\n")
            list_path = lst.name
        cmd = f"ffmpeg -y -f concat -safe 0 -i {shlex.quote(list_path)} -c copy {shlex.quote(str(dst))}"
        return await _dispatch_ffmpeg(cmd, dst, background=True)

    async def video_subtitle(input_path: str, language: str = "tr") -> str:
        src = guard.check_path(input_path)
        if not src.is_file():
            return f"Video dosyası bulunamadı: {src}"
        if not shutil.which("whisper"):
            return "Otomatik altyazı üretimi için 'openai-whisper' kurulu değil (pip install openai-whisper)."
        out_dir = src.parent
        cmd = (
            f"whisper {shlex.quote(str(src))} --language {shlex.quote(language)} "
            f"--output_format srt --output_dir {shlex.quote(str(out_dir))}"
        )
        return await _dispatch_ffmpeg(cmd, src.with_suffix(".srt"), background=True)

    registry.register(
        "video_edit",
        "Videolarda kesme (trim), hız (speed), Shorts 9:16 dönüşümü (shorts), stüdyo ses temizleme (enhance_audio), bölge sansür/bulanıklaştırma (blur_region), logo filigran (watermark), kapak karesi (thumbnail), GIF (gif) ve altyazı gömme (burn_subtitles) yapar.",
        {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "trim",
                        "speed",
                        "shorts",
                        "enhance_audio",
                        "blur_region",
                        "watermark",
                        "thumbnail",
                        "gif",
                        "burn_subtitles",
                    ],
                },
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
                "speed": {"type": "number"},
                "overlay_path": {"type": "string"},
                "subtitle_path": {"type": "string"},
                "region": {"type": "string"},
                "background": {"type": "boolean"},
            },
            "required": ["action", "input_path"],
        },
        video_edit,
    )
    registry.register(
        "video_remove_silence",
        "Videodaki sessiz boşlukları otomatik tespit edip keserek akıcı (jump-cut) video oluşturur.",
        {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "output_path": {"type": "string"},
                "noise_db": {"type": "string"},
                "min_silence": {"type": "number"},
            },
            "required": ["input_path"],
        },
        video_remove_silence,
    )
    registry.register(
        "video_merge",
        "Birden fazla video klibini sırayla tek video halinde birleştirir.",
        {
            "type": "object",
            "properties": {
                "input_paths": {"type": "array", "items": {"type": "string"}},
                "output_path": {"type": "string"},
            },
            "required": ["input_paths"],
        },
        video_merge,
    )
    registry.register(
        "video_subtitle",
        "Videodan otomatik zaman damgalı .srt altyazı dosyası üretir (whisper CLI gerekir).",
        {
            "type": "object",
            "properties": {
                "input_path": {"type": "string"},
                "language": {"type": "string"},
            },
            "required": ["input_path"],
        },
        video_subtitle,
    )
