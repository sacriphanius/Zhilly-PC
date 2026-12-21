import asyncio
import ipaddress
import json
import re
import shutil
import socket
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.registry import McpRegistry

CONFIG_DIR = Path.home() / ".config" / "zhilly-pc"
TRUSTED_LAN_FILE = CONFIG_DIR / "trusted_lan.json"
GATEWAY_BASELINE_FILE = CONFIG_DIR / "gateway_baseline.json"
DNS_BASELINE_FILE = CONFIG_DIR / "dns_baseline.json"

COMMON_PORTS = {
    21: ("FTP", "high"),
    22: ("SSH", "info"),
    23: ("Telnet", "critical"),
    25: ("SMTP", "medium"),
    53: ("DNS", "info"),
    80: ("HTTP", "medium"),
    139: ("NetBIOS", "high"),
    443: ("HTTPS", "info"),
    445: ("SMB", "high"),
    631: ("IPP/Printer", "low"),
    1883: ("MQTT", "medium"),
    3306: ("MySQL", "high"),
    3389: ("RDP", "high"),
    5432: ("PostgreSQL", "high"),
    5900: ("VNC", "high"),
    6379: ("Redis", "critical"),
    8080: ("HTTP-Alt", "medium"),
    8443: ("HTTPS-Alt", "info"),
}

OUI_HINTS = {
    "00:1a:2b": "Ayecom",
    "b8:27:eb": "Raspberry Pi",
    "dc:a6:32": "Raspberry Pi",
    "e4:5f:01": "Raspberry Pi",
    "28:cd:c1": "Raspberry Pi",
    "3c:22:fb": "Apple",
    "f0:18:98": "Apple",
    "ac:de:48": "Apple",
    "00:50:56": "VMware",
    "08:00:27": "VirtualBox",
    "52:54:00": "QEMU/KVM",
    "fc:ec:da": "Ubiquiti",
    "78:8a:20": "Ubiquiti",
    "50:c7:bf": "TP-Link",
    "b0:be:76": "TP-Link",
    "14:cc:20": "TP-Link",
    "c8:3a:35": "Tenda",
    "04:92:26": "ASUS",
    "2c:fd:a1": "ASUS",
    "d8:50:e6": "ASUS",
    "e0:d5:5e": "GIGA-BYTE",
    "30:b5:c2": "TP-Link",
    "24:5e:be": "QNAP",
    "00:11:32": "Synology",
    "a4:cf:12": "Espressif",
    "24:6f:28": "Espressif",
    "ec:fa:bc": "Espressif",
}


async def _run_cmd(*args: str, timeout: float = 10.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    return (out or b"").decode("utf-8", errors="replace").strip()


def _vendor_for_mac(mac: str) -> str:
    prefix = ":".join(mac.lower().split(":")[:3])
    return OUI_HINTS.get(prefix, "Bilinmiyor")


def _parse_ip_neigh(raw: str) -> List[Dict[str, str]]:
    devices: List[Dict[str, str]] = []
    for line in raw.splitlines():
        parts = line.split()
        if not parts:
            continue
        ip = parts[0]
        if ":" in ip:
            continue
        mac = ""
        dev = ""
        state = parts[-1] if parts else ""
        if "lladdr" in parts:
            idx = parts.index("lladdr")
            if idx + 1 < len(parts):
                mac = parts[idx + 1].lower()
        if "dev" in parts:
            idx = parts.index("dev")
            if idx + 1 < len(parts):
                dev = parts[idx + 1]
        if mac:
            devices.append(
                {
                    "ip": ip,
                    "mac": mac,
                    "iface": dev,
                    "state": state,
                    "vendor": _vendor_for_mac(mac),
                }
            )
    return devices


async def _get_default_gateway() -> tuple[str, str]:
    raw = await _run_cmd("ip", "route", "show", "default")
    m = re.search(r"default\s+via\s+(\d+\.\d+\.\d+\.\d+)\s+dev\s+(\S+)", raw)
    if m:
        return m.group(1), m.group(2)
    return "", ""


async def _scan_tcp_port(ip: str, port: int, timeout: float = 0.6) -> bool:
    try:
        conn = asyncio.open_connection(ip, port)
        _, writer = await asyncio.wait_for(conn, timeout=timeout)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False


def _probe_ssdp_sync(gateway_ip: str, timeout: float = 1.2) -> bool:
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {gateway_ip}:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        "ST: upnp:rootdevice\r\n\r\n"
    ).encode("ascii")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(msg, (gateway_ip, 1900))
        data, _ = s.recvfrom(1024)
        return bool(data)
    except Exception:
        return False
    finally:
        s.close()


def register_lan_security_tools(registry: McpRegistry, mesh: Any = None) -> None:
    async def _collect_lan_devices(active_sweep: bool = False) -> List[Dict[str, str]]:
        if active_sweep and shutil.which("nmap"):
            gw, _ = await _get_default_gateway()
            if gw:
                net = ".".join(gw.split(".")[:3]) + ".0/24"
                try:
                    await _run_cmd("nmap", "-sn", "-T4", net, timeout=20.0)
                except Exception:
                    pass
        raw = await _run_cmd("ip", "neigh", "show")
        return _parse_ip_neigh(raw)

    async def lan_inventory(active_sweep: bool = False) -> str:
        devices = await _collect_lan_devices(active_sweep=active_sweep)
        if not devices:
            return "Yerel ağ komşuluk tablosunda (ARP) cihaz bulunamadı."
        lines = [f"Yerel ağdaki cihazlar ({len(devices)} adet):"]
        for d in devices:
            lines.append(
                f"- {d['ip']} | MAC: {d['mac']} | Üretici: {d['vendor']} | Arayüz: {d['iface']} | Durum: {d['state']}"
            )
        return "\n".join(lines)

    async def lan_baseline(action: str = "check", alert_mesh: bool = False) -> str:
        devices = await _collect_lan_devices(active_sweep=(action == "check"))
        if action == "save":
            TRUSTED_LAN_FILE.parent.mkdir(parents=True, exist_ok=True)
            data = {d["mac"]: {"ip": d["ip"], "vendor": d["vendor"]} for d in devices}
            TRUSTED_LAN_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            return f"Güvenilir ağ listesi kaydedildi ({len(data)} cihaz)."

        if not TRUSTED_LAN_FILE.exists():
            return "Henüz kayıtlı güvenilir ağ listesi yok; önce action='save' ile kaydedin."
        trusted = json.loads(TRUSTED_LAN_FILE.read_text(encoding="utf-8"))
        unknown = [d for d in devices if d["mac"] not in trusted]
        if not unknown:
            return f"Ağ temiz: tüm aktif cihazlar ({len(devices)}) güvenilir listede."
        msg_lines = [f"UYARI: Güvenilir listede olmayan {len(unknown)} yeni cihaz algılandı!"]
        for d in unknown:
            msg_lines.append(f"- {d['ip']} | MAC: {d['mac']} | Üretici: {d['vendor']}")
        summary = "\n".join(msg_lines)
        if alert_mesh and mesh is not None:
            peers = await mesh.discover_peers(timeout=0.8)
            for p in peers:
                await mesh.send_say(p.node_id, summary)
        return summary

    async def lan_port_audit(target: str = "self") -> str:
        if target.strip().lower() in ("self", "localhost", ""):
            ip = "127.0.0.1"
        else:
            ip = target.strip()
            try:
                addr = ipaddress.ip_address(ip)
                if not (addr.is_private or addr.is_loopback):
                    return "Güvenlik kısıtı: Yalnızca yerel/özel IP adresleri taranabilir."
            except ValueError:
                return f"Geçersiz IP adresi: {target}"

        results = await asyncio.gather(*[_scan_tcp_port(ip, p) for p in COMMON_PORTS])
        open_ports = [
            (port, COMMON_PORTS[port][0], COMMON_PORTS[port][1])
            for port, is_open in zip(COMMON_PORTS.keys(), results)
            if is_open
        ]
        if not open_ports:
            return f"{ip} üzerinde taranan yaygın portların hiçbiri açık değil."
        lines = [f"{ip} açık port raporu ({len(open_ports)} port):"]
        for port, svc, risk in open_ports:
            lines.append(f"- {port}/tcp ({svc}) [Risk: {risk}]")
        return "\n".join(lines)

    async def arp_spoof_check(reset_baseline: bool = False) -> str:
        gw_ip, iface = await _get_default_gateway()
        devices = await _collect_lan_devices(active_sweep=False)
        mac_to_ips: Dict[str, List[str]] = {}
        gw_mac = ""
        for d in devices:
            mac_to_ips.setdefault(d["mac"], []).append(d["ip"])
            if d["ip"] == gw_ip:
                gw_mac = d["mac"]

        warnings: List[str] = []
        for mac, ips in mac_to_ips.items():
            if len(ips) > 1:
                warnings.append(f"Çift IP/aynı MAC şüphesi: {mac} -> {', '.join(ips)}")

        if gw_ip and gw_mac:
            GATEWAY_BASELINE_FILE.parent.mkdir(parents=True, exist_ok=True)
            if reset_baseline or not GATEWAY_BASELINE_FILE.exists():
                GATEWAY_BASELINE_FILE.write_text(
                    json.dumps({"gateway_ip": gw_ip, "gateway_mac": gw_mac}, indent=2),
                    encoding="utf-8",
                )
            else:
                saved = json.loads(GATEWAY_BASELINE_FILE.read_text(encoding="utf-8"))
                if saved.get("gateway_ip") == gw_ip and saved.get("gateway_mac") != gw_mac:
                    warnings.append(
                        f"KRİTİK: Ağ geçidi ({gw_ip}) MAC adresi değişti! "
                        f"Beklenen: {saved.get('gateway_mac')} | Şu anki: {gw_mac}"
                    )

        return json.dumps(
            {
                "ok": len(warnings) == 0,
                "gateway_ip": gw_ip,
                "gateway_mac": gw_mac,
                "iface": iface,
                "warnings": warnings,
            },
            ensure_ascii=False,
            indent=2,
        )

    async def dns_dhcp_check() -> str:
        dns_servers: List[str] = []
        resolv = Path("/etc/resolv.conf")
        if resolv.exists():
            for line in resolv.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if line.startswith("nameserver"):
                    parts = line.split()
                    if len(parts) >= 2:
                        dns_servers.append(parts[1])

        dhcp_info = ""
        if shutil.which("nmcli"):
            dhcp_info = await _run_cmd("nmcli", "-f", "DHCP4.OPTION", "dev", "show")
            dhcp_lines = [l.strip() for l in dhcp_info.splitlines() if "dhcp_server_identifier" in l.lower()]
            dhcp_info = "; ".join(dhcp_lines)

        DNS_BASELINE_FILE.parent.mkdir(parents=True, exist_ok=True)
        changed = False
        prev_dns: List[str] = []
        if DNS_BASELINE_FILE.exists():
            try:
                prev_dns = json.loads(DNS_BASELINE_FILE.read_text(encoding="utf-8")).get("dns", [])
                if prev_dns and prev_dns != dns_servers:
                    changed = True
            except Exception:
                pass
        else:
            DNS_BASELINE_FILE.write_text(json.dumps({"dns": dns_servers}, indent=2), encoding="utf-8")

        return json.dumps(
            {
                "dns_servers": dns_servers,
                "dns_changed_vs_baseline": changed,
                "previous_dns": prev_dns,
                "dhcp_server": dhcp_info or "Tespit edilemedi",
            },
            ensure_ascii=False,
            indent=2,
        )

    async def wifi_audit() -> str:
        if not shutil.which("nmcli"):
            return "nmcli bulunamadı; Wi-Fi ortam taraması yapılamadı."
        raw = await _run_cmd("nmcli", "-t", "-f", "SSID,BSSID,SIGNAL,SECURITY", "dev", "wifi", "list")
        if not raw:
            return "Çevrede Wi-Fi ağı bulunamadı."
        networks = []
        by_ssid: Dict[str, set[str]] = {}
        weak = []
        for line in raw.splitlines():
            clean = line.replace("\\:", "|")
            parts = clean.split(":")
            if len(parts) < 4:
                continue
            ssid = parts[0].strip() or "<Gizli>"
            bssid = parts[1].replace("|", ":").strip()
            signal = parts[2].strip()
            sec = parts[3].strip() or "OPEN"
            networks.append({"ssid": ssid, "bssid": bssid, "signal": signal, "security": sec})
            by_ssid.setdefault(ssid, set()).add(sec)
            if sec in ("OPEN", "--", "") or "WEP" in sec.upper() or "WPA1" in sec.upper():
                weak.append(f"{ssid} ({bssid}) -> {sec}")

        evil_twin_candidates = [
            f"{ssid}: farklı güvenlik türleri ({', '.join(sorted(secs))})"
            for ssid, secs in by_ssid.items()
            if ssid != "<Gizli>" and len(secs) > 1
        ]
        return json.dumps(
            {
                "total_networks": len(networks),
                "weak_encryption": weak,
                "evil_twin_candidates": evil_twin_candidates,
                "top_networks": networks[:15],
            },
            ensure_ascii=False,
            indent=2,
        )

    async def router_audit() -> str:
        gw_ip, iface = await _get_default_gateway()
        if not gw_ip:
            return "Varsayılan ağ geçidi (router IP) bulunamadı."
        check_ports = [22, 23, 53, 80, 443, 8080, 8443]
        results = await asyncio.gather(*[_scan_tcp_port(gw_ip, p) for p in check_ports])
        open_ports = [p for p, ok in zip(check_ports, results) if ok]
        upnp_open = await asyncio.to_thread(_probe_ssdp_sync, gw_ip)
        warnings = []
        if 23 in open_ports:
            warnings.append("Telnet (23) açık — acilen kapatılmalı")
        if 80 in open_ports or 8080 in open_ports:
            warnings.append("Şifresiz HTTP yönetim portu açık (80/8080)")
        if upnp_open:
            warnings.append("UPnP/SSDP (1900/udp) açık — gerekmiyorsa kapatılması önerilir")
        return json.dumps(
            {
                "router_ip": gw_ip,
                "iface": iface,
                "open_ports": open_ports,
                "upnp_ssdp_detected": upnp_open,
                "warnings": warnings,
            },
            ensure_ascii=False,
            indent=2,
        )

    async def net_health() -> str:
        gw_ip, _ = await _get_default_gateway()

        async def _ping(host: str) -> str:
            if not host or not shutil.which("ping"):
                return "ölçülemedi"
            out = await _run_cmd("ping", "-c", "3", "-W", "2", host, timeout=8.0)
            loss_m = re.search(r"(\d+)%\s+packet\s+loss", out)
            rtt_m = re.search(r"rtt\s+min/avg/max/mdev\s*=\s*[\d.]+/([\d.]+)/", out)
            loss = loss_m.group(1) + "%" if loss_m else "?"
            avg = rtt_m.group(1) + " ms" if rtt_m else "?"
            return f"ort={avg}, kayıp={loss}"

        t0 = time.monotonic()
        dns_ok = True
        try:
            await asyncio.to_thread(socket.getaddrinfo, "google.com", 443)
        except Exception:
            dns_ok = False
        dns_ms = round((time.monotonic() - t0) * 1000.0, 1)

        gw_res, inet_res = await asyncio.gather(_ping(gw_ip), _ping("1.1.1.1"))
        return json.dumps(
            {
                "gateway": f"{gw_ip} ({gw_res})" if gw_ip else "yok",
                "internet_1_1_1_1": inet_res,
                "dns_resolution": f"{dns_ms} ms ({'OK' if dns_ok else 'HATA'})",
            },
            ensure_ascii=False,
            indent=2,
        )

    async def mesh_security_alert(message: str) -> str:
        if mesh is None:
            return "Mesh servisi bağlı değil."
        peers = await mesh.discover_peers(timeout=0.9)
        if not peers:
            return "Ağda başka aktif Zhilly cihazı bulunamadı."
        sent = 0
        for p in peers:
            res = await mesh.send_say(p.node_id, f"[GÜVENLİK UYARISI] {message}")
            if res.get("ok"):
                sent += 1
        return f"Güvenlik uyarısı {sent}/{len(peers)} Zhilly cihazına iletildi."

    registry.register(
        "lan_inventory",
        "Bağlı olunan yerel ağdaki (LAN) cihazları IP, MAC ve üretici bilgisiyle listeler.",
        {
            "type": "object",
            "properties": {
                "active_sweep": {"type": "boolean", "description": "True ise nmap ile aktif tarama yapar (kuruluysa)"},
            },
        },
        lan_inventory,
    )
    registry.register(
        "lan_baseline",
        "Yerel ağdaki güvenilir cihaz listesini kaydeder (save) veya yeni/tanımadık cihaz var mı kontrol eder (check).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["save", "check"]},
                "alert_mesh": {"type": "boolean", "description": "Yeni cihaz bulunursa diğer Zhilly cihazlarına da uyarı gönderir"},
            },
            "required": ["action"],
        },
        lan_baseline,
    )
    registry.register(
        "lan_port_audit",
        "Yerel/özel bir IP adresindeki (veya 'self') açık portları ve riskli servisleri tarar.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "'self' veya yerel ağdaki özel IP (ör. 192.168.1.10)"},
            },
        },
        lan_port_audit,
    )
    registry.register(
        "arp_spoof_check",
        "ARP tablosunda çift MAC adresi veya ağ geçidi MAC değişimi (ARP spoofing / MITM) kontrolü yapar.",
        {
            "type": "object",
            "properties": {
                "reset_baseline": {"type": "boolean"},
            },
        },
        arp_spoof_check,
    )
    registry.register(
        "dns_dhcp_check",
        "Sistem DNS sunucularını, önceki DNS temel çizgisine göre değişiklik olup olmadığını ve DHCP sunucu bilgisini denetler.",
        {"type": "object", "properties": {}},
        dns_dhcp_check,
    )
    registry.register(
        "wifi_audit",
        "Çevredeki Wi-Fi ağlarını tarar; şifresiz/zayıf ağları ve olası Evil Twin (aynı SSID farklı güvenlik) durumlarını raporlar.",
        {"type": "object", "properties": {}},
        wifi_audit,
    )
    registry.register(
        "router_audit",
        "Bağlı olunan router (ağ geçidi) üzerinde açık portları ve UPnP/SSDP durumunu denetler.",
        {"type": "object", "properties": {}},
        router_audit,
    )
    registry.register(
        "net_health",
        "Ağ geçidi gecikmesi, internet pingi ve DNS çözümleme süresini ölçerek 'internet neden yavaş' sorusunu yanıtlar.",
        {"type": "object", "properties": {}},
        net_health,
    )
    registry.register(
        "mesh_security_alert",
        "Güvenlik uyarısını aynı ağdaki diğer tüm Zhilly cihazlarına yayınlar.",
        {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
            },
            "required": ["message"],
        },
        mesh_security_alert,
    )
