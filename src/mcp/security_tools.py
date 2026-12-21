import asyncio
import base64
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
    async def url_safety(url: str, no_fetch: bool = False) -> str:
        if not url.startswith(("http://", "https://")):
            return "Hata: Yalnızca http:// veya https:// adresleri analiz edilebilir."

        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        warnings: list[str] = []
        if parsed.scheme == "http":
            warnings.append("Şifresiz HTTP bağlantısı")
        if parsed.username or parsed.password:
            warnings.append("URL içinde '@' kullanıcı adı gizleme hilesi (gerçek hedef '@' sonrasıdır)")
        if "xn--" in host or any(ord(ch) > 127 for ch in host):
            warnings.append("Punycode / Unicode homoglyph (benzer harf taklidi riski)")
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
            warnings.append("Alan adı yerine doğrudan IP adresi")
        if host.count(".") >= 4:
            warnings.append("Çok fazla alt alan adı")

        risky_tlds = (".zip", ".mov", ".tk", ".ml", ".ga", ".cf", ".gq", ".top", ".xyz", ".click", ".cam", ".loan", ".rest")
        if host.endswith(risky_tlds):
            warnings.append(f"Yüksek phishing riskli alan adı uzantısı ({Path(host).suffix})")

        shorteners = {"bit.ly", "tinyurl.com", "t.co", "is.gd", "rb.gy", "cutt.ly", "ow.ly", "goo.gl"}
        if host in shorteners:
            warnings.append("Kısaltılmış URL (hedef adres gizlenmiş)")

        brands = (
            "google", "apple", "microsoft", "paypal", "binance", "steam", "github",
            "instagram", "facebook", "whatsapp", "netflix", "amazon",
            "garanti", "akbank", "isbank", "ziraat", "yapikredi", "enpara", "papara", "edevlet",
        )
        official_roots = {
            f"{b}{tld}"
            for b in brands
            for tld in (".com", ".com.tr", ".org", ".net", ".io")
        } | {"turkiye.gov.tr", "steampowered.com"}
        reg_domain = ".".join(host.split(".")[-2:]) if host.count(".") >= 1 else host
        if host not in official_roots and reg_domain not in official_roots:
            for b in brands:
                if b in host:
                    warnings.append(f"Marka/kurum taklidi şüphesi ('{b}' resmi olmayan alan adında geçiyor)")
                    break

        hops = [url]
        final_url = url
        status = None
        if not no_fetch:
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

        risk_level = "Düşük"
        if len(warnings) >= 2:
            risk_level = "Yüksek"
        elif len(warnings) == 1:
            risk_level = "Orta"

        return json.dumps(
            {
                "input_url": url,
                "final_url": final_url,
                "risk_level": risk_level,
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

    async def pcap_summary(path: str) -> str:
        target = guard.check_path(path)
        if not target.is_file():
            return f"PCAP dosyası bulunamadı: {target}"
        if not shutil.which("tshark"):
            return "Hata: '.pcap' analizi için 'tshark' kurulu değil (sudo apt install tshark)."

        async def _tshark(*args: str) -> str:
            proc = await asyncio.create_subprocess_exec(
                "tshark", "-r", str(target), *args,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await proc.communicate()
            return (out or b"").decode("utf-8", errors="replace").strip()

        conv, dns_q = await asyncio.gather(
            _tshark("-q", "-z", "conv,ip"),
            _tshark("-Y", "dns.qry.name", "-T", "fields", "-e", "dns.qry.name"),
        )
        dns_unique = sorted({line.strip() for line in dns_q.splitlines() if line.strip()})[:25]
        return json.dumps(
            {
                "file": str(target),
                "ip_conversations": "\n".join(conv.splitlines()[:20]),
                "dns_queries": dns_unique,
            },
            ensure_ascii=False,
        )

    async def cve_lookup(keyword: str, limit: int = 5) -> str:
        q = keyword.strip()
        if not q:
            return "Hata: Aranacak yazılım veya CVE anahtar kelimesi boş."
        limit = max(1, min(limit, 10))
        url = f"https://services.nvd.nist.gov/rest/json/cves/2.0?keywordSearch={urllib.parse.quote(q)}&resultsPerPage={limit}"
        try:
            async with aiohttp.ClientSession(headers={"User-Agent": "Zhilly-Security/1.0"}) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=12)) as resp:
                    if resp.status != 200:
                        return f"CVE sorgusu başarısız (HTTP {resp.status})."
                    data = await resp.json()
        except Exception as exc:
            return f"CVE API hatası: {exc}"

        items = []
        for entry in data.get("vulnerabilities", [])[:limit]:
            cve = entry.get("cve", {})
            descs = cve.get("descriptions", [])
            desc_en = next((d.get("value", "") for d in descs if d.get("lang") == "en"), "")
            metrics = cve.get("metrics", {})
            score = None
            for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
                if key in metrics and metrics[key]:
                    score = metrics[key][0].get("cvssData", {}).get("baseScore")
                    break
            items.append({"id": cve.get("id"), "cvss": score, "summary": desc_en[:240]})
        return json.dumps(items, ensure_ascii=False) if items else f"'{q}' için CVE bulunamadı."

    def binary_strings_audit(path: str) -> str:
        target = guard.check_path(path)
        if not target.is_file():
            return f"Dosya bulunamadı: {target}"
        raw = target.read_bytes()[:4 * 1024 * 1024]
        found = [m.decode("ascii", errors="ignore") for m in re.findall(rb"[\x20-\x7e]{5,}", raw)]
        urls = sorted({s for s in found if "http://" in s or "https://" in s})[:20]
        ips = sorted({m for s in found for m in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", s)})[:20]
        suspicious_kw = ("/bin/sh", "/bin/bash", "curl ", "wget ", "chmod ", "nc ", "base64", "eval(")
        flagged = sorted({s[:120] for s in found if any(k in s.lower() for k in suspicious_kw)})[:20]
        return json.dumps(
            {
                "file": str(target),
                "total_strings": len(found),
                "urls": urls,
                "ips": ips,
                "suspicious_strings": flagged,
            },
            ensure_ascii=False,
        )

    async def privacy_check() -> str:
        async def _cmd(*args: str) -> str:
            if not shutil.which(args[0]):
                return ""
            proc = await asyncio.create_subprocess_exec(
                *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
            out, _ = await proc.communicate()
            return (out or b"").decode("utf-8", errors="replace").strip()

        cam_devs = sorted(str(p) for p in Path("/dev").glob("video*"))
        cam_users = await _cmd("fuser", "-v", *cam_devs) if cam_devs else ""
        mic_raw = await _cmd("pactl", "list", "source-outputs")
        mic_apps = [
            line.strip() for line in mic_raw.splitlines()
            if "application.name" in line or "media.name" in line
        ]
        return json.dumps(
            {
                "camera_devices": cam_devs,
                "camera_in_use": cam_users or "Kamera şu an boşta.",
                "microphone_clients": mic_apps or ["Mikrofon kullanan uygulama bulunamadı."],
            },
            ensure_ascii=False,
        )

    async def net_audit() -> str:
        async def _cmd(*args: str) -> str:
            if not shutil.which(args[0]):
                return ""
            proc = await asyncio.create_subprocess_exec(
                *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
            )
            out, _ = await proc.communicate()
            return (out or b"").decode("utf-8", errors="replace").strip()

        listening = await _cmd("ss", "-tulnp")
        established = await _cmd("ss", "-tup", "state", "established")
        return json.dumps(
            {
                "listening_ports": "\n".join(listening.splitlines()[:25]),
                "established_connections": "\n".join(established.splitlines()[:25]),
            },
            ensure_ascii=False,
        )

    def decode_helper(data: str, mode: str = "auto") -> str:
        s = data.strip()
        if not s:
            return "Hata: Çözülecek veri boş."
        results: dict[str, str] = {}

        if mode in ("auto", "jwt") and s.count(".") == 2:
            try:
                parts = s.split(".")
                def _b64url(seg: str) -> str:
                    pad = "=" * (-len(seg) % 4)
                    return base64.urlsafe_b64decode(seg + pad).decode("utf-8", errors="replace")
                results["jwt_header"] = _b64url(parts[0])
                results["jwt_payload"] = _b64url(parts[1])
            except Exception:
                pass

        if mode in ("auto", "base64"):
            try:
                pad = "=" * (-len(s) % 4)
                decoded = base64.b64decode(s + pad, validate=True).decode("utf-8")
                if decoded.isprintable() or "\n" in decoded:
                    results["base64"] = decoded[:1000]
            except Exception:
                pass

        if mode in ("auto", "hex"):
            cleaned = s.replace(" ", "").replace("0x", "")
            if len(cleaned) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", cleaned):
                try:
                    decoded = bytes.fromhex(cleaned).decode("utf-8")
                    if decoded.isprintable() or "\n" in decoded:
                        results["hex"] = decoded[:1000]
                except Exception:
                    pass

        if mode in ("auto", "url") and "%" in s:
            results["url_decoded"] = urllib.parse.unquote(s)[:1000]

        return json.dumps(results, ensure_ascii=False) if results else "Veri otomatik çözülemedi."

    async def persistence_audit() -> str:
        cron_out = ""
        if shutil.which("crontab"):
            proc = await asyncio.create_subprocess_exec(
                "crontab", "-l", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
            out, _ = await proc.communicate()
            cron_out = (out or b"").decode("utf-8", errors="replace").strip()

        autostart_dir = Path.home() / ".config" / "autostart"
        autostart = sorted(p.name for p in autostart_dir.glob("*.desktop")) if autostart_dir.exists() else []

        systemd_dir = Path.home() / ".config" / "systemd" / "user"
        user_units = sorted(p.name for p in systemd_dir.glob("*.service")) if systemd_dir.exists() else []

        return json.dumps(
            {
                "crontab": cron_out or "Kullanıcı crontab'ı boş.",
                "autostart_desktop": autostart,
                "systemd_user_services": user_units,
            },
            ensure_ascii=False,
        )

    registry.register(
        "url_safety",
        "Şüpheli/kısaltılmış bir linki açmadan önce phishing (marka taklidi, '@' hilesi, riskli TLD), Punycode/homoglyph, IP ve yönlendirme zincirini kontrol eder.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "no_fetch": {"type": "boolean", "description": "True ise hiç ağ isteği atmadan yalnızca statik phishing analizi yapar"},
            },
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
    registry.register(
        "pcap_summary",
        "Wireshark (.pcap/.pcapng) dosyasındaki en aktif IP konuşmalarını ve DNS sorgularını tshark ile özetler.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        pcap_summary,
    )
    registry.register(
        "cve_lookup",
        "Verilen yazılım/ürün adı ve sürümü için NVD veritabanından bilinen CVE zafiyetlerini ve CVSS puanlarını sorgular.",
        {
            "type": "object",
            "properties": {
                "keyword": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["keyword"],
        },
        cve_lookup,
    )
    registry.register(
        "binary_strings_audit",
        "Bir ikili/çalıştırılabilir dosyadaki okunabilir stringler içinden gömülü URL, IP ve şüpheli kabuk kalıplarını çıkarır.",
        {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        binary_strings_audit,
    )
    registry.register(
        "privacy_check",
        "Kamerayı (/dev/video*) ve mikrofonu (pactl) şu an hangi uygulamaların kullandığını kontrol eder.",
        {"type": "object", "properties": {}},
        privacy_check,
    )
    registry.register(
        "net_audit",
        "Bilgisayardaki açık/dinleyen portları ve aktif dış ağ bağlantılarını (ss) özetler.",
        {"type": "object", "properties": {}},
        net_audit,
    )
    registry.register(
        "decode_helper",
        "Base64, Hex, URL-encode veya JWT (header/payload) verilerini çözer.",
        {
            "type": "object",
            "properties": {
                "data": {"type": "string"},
                "mode": {"type": "string", "enum": ["auto", "base64", "hex", "url", "jwt"]},
            },
            "required": ["data"],
        },
        decode_helper,
    )
    registry.register(
        "persistence_audit",
        "Kullanıcı crontab, ~/.config/autostart ve ~/.config/systemd/user altındaki otomatik başlatılan öğeleri listeler.",
        {"type": "object", "properties": {}},
        persistence_audit,
    )
