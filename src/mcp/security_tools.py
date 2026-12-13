"""Savunma amaçlı URL ön analizi (url_safety) ve dosya güvenlik kontrolü (file_safety) MCP araçları."""

import asyncio
import hashlib
import json
import os
import re
import shutil
import urllib.parse
from pathlib import Path

import aiohttp

from mcp.registry import McpRegistry
from security.guard import SecurityGuard


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def register_security_tools(registry: McpRegistry, guard: SecurityGuard) -> None:
    async def url_safety(url: str) -> str:
        if not url.startswith(("http://", "https://")):
            return "Hata: Yalnızca http:// veya https:// adresleri analiz edilebilir."

        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or ""
        warnings: list[str] = []
        if parsed.scheme == "http":
            warnings.append("Şifresiz HTTP bağlantısı")
        if "xn--" in host.lower():
            warnings.append("Punycode (benzer alan adı taklidi riski)")
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
            warnings.append("Alan adı yerine doğrudan IP adresi")
        if host.count(".") >= 4:
            warnings.append("Çok fazla alt alan adı")

        hops = [url]
        final_url = url
        status = None
        try:
            async with aiohttp.ClientSession(
                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
            ) as session:
                current = url
                for _ in range(5):
                    async with session.head(
                        current, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=6)
                    ) as resp:
                        status = resp.status
                        loc = resp.headers.get("Location")
                        if loc and status in (301, 302, 303, 307, 308):
                            nxt = urllib.parse.urljoin(current, loc)
                            hops.append(nxt)
                            current = nxt
                            final_url = nxt
                        else:
                            final_url = str(resp.url)
                            break
        except Exception as exc:
            warnings.append(f"Bağlantı kontrolü tamamlanamadı: {exc}")

        return json.dumps(
            {
                "input_url": url,
                "final_url": final_url,
                "redirect_hops": hops,
                "http_status": status,
                "warnings": warnings,
            },
            ensure_ascii=False,
        )

    async def file_safety(path: str, clamav: bool = False) -> str:
        target = guard.check_path(path)
        if not target.is_file():
            return f"Dosya bulunamadı: {target}"

        warnings: list[str] = []
        is_exec = os.access(target, os.X_OK)
        if is_exec:
            warnings.append("Çalıştırılabilir (+x) iznine sahip")

        parts = target.name.lower().split(".")
        if len(parts) >= 3 and parts[-1] in ("sh", "py", "exe", "bin", "run", "desktop"):
            warnings.append(f"Çift uzantılı dosya ({target.name})")

        exec_line = ""
        if target.suffix.lower() == ".desktop":
            for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Exec="):
                    exec_line = line
                    break

        result = {
            "path": str(target),
            "size_bytes": target.stat().st_size,
            "sha256": _sha256(target),
            "executable": is_exec,
            "warnings": warnings,
        }
        if exec_line:
            result["desktop_exec"] = exec_line

        if clamav:
            if shutil.which("clamscan"):
                proc = await asyncio.create_subprocess_exec(
                    "clamscan",
                    "--no-summary",
                    str(target),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                out, _ = await proc.communicate()
                result["clamscan"] = out.decode("utf-8", errors="replace").strip()
            else:
                result["clamscan"] = "'clamscan' kurulu değil."

        return json.dumps(result, ensure_ascii=False)

    async def network_quarantine(action: str, confirmed: bool = False) -> str:
        if not shutil.which("nmcli"):
            return "Hata: 'nmcli' (NetworkManager) kurulu değil."
        if action == "status":
            proc = await asyncio.create_subprocess_exec(
                "nmcli", "networking",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await proc.communicate()
            return f"Ağ durumu: {out.decode('utf-8', errors='replace').strip()}"
        if action == "isolate":
            if not confirmed:
                return "Onay gerekli: Acil ağ izolasyonu tüm ağ bağlantılarını (bu sesli oturum dahil) kesecektir. Onaylıyorsanız confirmed=true ile tekrar çağırın."
            await (await asyncio.create_subprocess_exec(
                "notify-send", "-u", "critical", "Zhilly Ağ Karantinası", "Acil ağ izolasyonu etkinleştirildi!",
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            )).wait()
            proc = await asyncio.create_subprocess_exec(
                "nmcli", "networking", "off",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await proc.communicate()
            return f"Ağ izolasyonu etkinleştirildi (nmcli networking off). {out.decode('utf-8', errors='replace').strip()}"
        if action == "restore":
            proc = await asyncio.create_subprocess_exec(
                "nmcli", "networking", "on",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
            out, _ = await proc.communicate()
            return f"Ağ bağlantısı geri açıldı (nmcli networking on). {out.decode('utf-8', errors='replace').strip()}"
        return f"Desteklenmeyen network_quarantine eylemi: {action}"

    registry.register(
        "url_safety",
        "Şüpheli/kısaltılmış bir linki açmadan önce yönlendirme zincirini, Punycode/IP risklerini ve gerçek hedef URL'yi kontrol eder.",
        {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
        url_safety,
    )
    registry.register(
        "file_safety",
        "Bir dosyanın SHA-256 özetini, çalıştırılabilir izinlerini, çift uzantı/desktop risklerini ve isteğe bağlı ClamAV taramasını yapar.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "clamav": {"type": "boolean"},
            },
            "required": ["path"],
        },
        file_safety,
    )
    registry.register(
        "network_quarantine",
        "Acil durumlarda tüm ağ bağlantılarını 1 saniyede keser (isolate, confirmed=true gerektirir), geri açar (restore) veya durumu kontrol eder (status).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["status", "isolate", "restore"]},
                "confirmed": {"type": "boolean"},
            },
            "required": ["action"],
        },
        network_quarantine,
    )
