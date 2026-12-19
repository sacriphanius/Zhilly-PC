import asyncio
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from mcp.registry import McpRegistry
from mesh.service import MeshService
from security.guard import SecurityGuard


async def _read_clipboard() -> str:
    cmds = []
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-paste"):
        cmds.append(["wl-paste", "--no-newline"])
    if shutil.which("xclip"):
        cmds.append(["xclip", "-selection", "clipboard", "-o"])
    if shutil.which("xsel"):
        cmds.append(["xsel", "--clipboard", "--output"])
    for cmd in cmds:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await proc.communicate()
            if proc.returncode == 0:
                return out.decode("utf-8", errors="replace")
        except Exception:
            continue
    return ""


def register_mesh_tools(
    registry: McpRegistry,
    mesh: MeshService,
    guard: SecurityGuard,
    on_wake_words_changed: Optional[Callable[[list[str]], None]] = None,
) -> None:
    async def mesh_peers(timeout: float = 1.0) -> str:
        peers = await mesh.discover_peers(timeout=timeout)
        if not peers:
            return (
                f"Ağda başka Zhilly bulunamadı. "
                f"(Bu cihaz: {mesh.config.name} [{mesh.config.node_id}], "
                f"görünürlük: {'açık' if mesh.config.visible else 'kapalı'})"
            )
        counts = Counter(p.name.lower() for p in peers)
        lines = [f"Ağdaki Zhilly cihazları ({len(peers)} adet):"]
        for p in peers:
            label = p.display_label(counts[p.name.lower()] > 1)
            lines.append(f"- {label} | durum: {p.status} | {p.ip}:{p.tcp_port} | id: {p.node_id}")
        return "\n".join(lines)

    async def mesh_config(
        name: str = "",
        wake_word: str = "",
        mesh_key: str = "",
        visible: Optional[bool] = None,
    ) -> str:
        changed = []
        if name.strip():
            mesh.config.name = name.strip()[:40]
            changed.append(f"ad={mesh.config.name}")
        if wake_word.strip():
            words = [w.strip().lower() for w in wake_word.split(",") if w.strip()]
            mesh.config.wake_words = words or ["zilli"]
            if on_wake_words_changed is not None:
                on_wake_words_changed(mesh.config.wake_words)
            changed.append(f"uyandırma={','.join(mesh.config.wake_words)}")
        if mesh_key.strip():
            mesh.config.mesh_key = mesh_key.strip()
            changed.append("ağ anahtarı güncellendi")
        if visible is not None:
            mesh.config.visible = bool(visible)
            changed.append(f"görünürlük={'açık' if mesh.config.visible else 'kapalı'}")
        if changed:
            mesh.config.save()
        return (
            f"Cihaz kimliği: {mesh.config.node_id} | Ad: {mesh.config.name} | "
            f"Uyandırma: {', '.join(mesh.config.wake_words)} | "
            f"Görünürlük: {'açık' if mesh.config.visible else 'kapalı'}"
            + (f" | Güncellenen: {', '.join(changed)}" if changed else "")
        )

    async def mesh_say(target: str, text: str) -> str:
        res = await mesh.send_say(target, text)
        if res.get("ok"):
            return f"'{target}' cihazına mesaj iletildi."
        return f"İletilemedi: {res.get('error', 'Bilinmeyen hata')}"

    async def mesh_send(target: str, kind: str = "clipboard", path: str = "", text: str = "") -> str:
        if kind == "clipboard":
            content = text or await _read_clipboard()
            if not content:
                return "Pano boş veya okunamadı."
            res = await mesh.send_clipboard(target, content)
            if res.get("ok"):
                return f"Pano içeriği '{target}' cihazına gönderildi."
            return f"Gönderilemedi: {res.get('error', 'Bilinmeyen hata')}"
        if kind == "file":
            if not path:
                return "Gönderilecek dosya yolu belirtilmedi."
            resolved = guard.check_path(path)
            res = await mesh.send_file(target, Path(resolved))
            if res.get("ok"):
                return f"Dosya '{target}' cihazına gönderildi: {res.get('path', '')}"
            return f"Dosya gönderilemedi: {res.get('error', 'Bilinmeyen hata')}"
        return "Geçersiz tür: 'clipboard' veya 'file' kullanın."

    async def mesh_ask(target: str, question: str) -> str:
        res = await mesh.ask_peer(target, question)
        if res.get("ok"):
            return f"{target} yanıtı: {res.get('answer', '')}"
        return f"Sorulamadı: {res.get('error', 'Bilinmeyen hata')}"

    async def mesh_pull(target: str, remote_path: str, local_dir: str = "") -> str:
        dest_dir = Path(guard.check_path(local_dir)) if local_dir.strip() else None
        res = await mesh.pull_file(target, remote_path, dest_dir=dest_dir)
        if res.get("ok"):
            return f"Dosya '{target}' cihazından alındı ve kaydedildi: {res.get('path', '')}"
        return f"Dosya alınamadı: {res.get('error', 'Bilinmeyen hata')}"

    async def mesh_exec(target: str, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        res = await mesh.exec_peer_tool(target, tool_name, arguments or {})
        if res.get("ok"):
            return f"[{target} -> {tool_name}]\n{res.get('output', '')}"
        return f"Uzak araç çalıştırılamadı: {res.get('error', 'Bilinmeyen hata')}"

    registry.register(
        "mesh_peers",
        "Aynı yerel ağdaki (LAN) diğer Zhilly cihazlarını isteğe bağlı olarak tarar ve listeler.",
        {
            "type": "object",
            "properties": {
                "timeout": {"type": "number", "description": "Tarama bekleme süresi (saniye, varsayılan 1.0)"},
            },
        },
        mesh_peers,
    )
    registry.register(
        "mesh_config",
        "Bu Zhilly cihazının ağ adını, uyandırma kelimesini, ağ anahtarını veya görünürlüğünü görüntüler ya da değiştirir.",
        {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Yeni ağ cihaz adı"},
                "wake_word": {"type": "string", "description": "Yeni uyandırma kelimesi (virgülle birden fazla olabilir)"},
                "mesh_key": {"type": "string", "description": "Ortak ağ güvenlik anahtarı"},
                "visible": {"type": "boolean", "description": "Ağ taramalarında görünür olup olmayacağı"},
            },
        },
        mesh_config,
    )
    registry.register(
        "mesh_say",
        "Ağdaki başka bir Zhilly cihazına sesli/bildirim mesajı gönderir.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hedef cihaz adı veya ID'si"},
                "text": {"type": "string", "description": "İletilecek mesaj"},
            },
            "required": ["target", "text"],
        },
        mesh_say,
    )
    registry.register(
        "mesh_send",
        "Ağdaki başka bir Zhilly cihazına pano içeriğini veya bir dosyayı gönderir.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hedef cihaz adı veya ID'si"},
                "kind": {"type": "string", "enum": ["clipboard", "file"]},
                "path": {"type": "string", "description": "kind='file' ise gönderilecek dosya yolu"},
                "text": {"type": "string", "description": "kind='clipboard' ise isteğe bağlı metin (boşsa sistem panosu okunur)"},
            },
            "required": ["target"],
        },
        mesh_send,
    )
    registry.register(
        "mesh_ask",
        "Ağdaki başka bir Zhilly cihazına durum veya sistem bilgisi sorar.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hedef cihaz adı veya ID'si"},
                "question": {"type": "string", "description": "Sorulacak soru veya durum talebi"},
            },
            "required": ["target", "question"],
        },
        mesh_ask,
    )
    registry.register(
        "mesh_pull",
        "Ağdaki başka bir Zhilly cihazından dosya çekip bu cihaza kaydeder.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hedef cihaz adı veya ID'si"},
                "remote_path": {"type": "string", "description": "Karşı cihazdaki dosya yolu"},
                "local_dir": {"type": "string", "description": "Bu cihazda kaydedilecek klasör (boşsa Masaüstü/Zhilly_Received)"},
            },
            "required": ["target", "remote_path"],
        },
        mesh_pull,
    )
    registry.register(
        "mesh_exec",
        "Ağdaki başka bir Zhilly cihazında herhangi bir Zhilly MCP aracını (file_ops, read_document, find_docs, system_info, run_shell, notes_ops, audio_media vb.) tam yetkiyle çalıştırır ve sonucunu getirir.",
        {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Hedef cihaz adı veya ID'si"},
                "tool_name": {"type": "string", "description": "Karşı cihazda çalıştırılacak MCP araç adı (ör. file_ops, find_docs, read_document, system_info, run_shell)"},
                "arguments": {"type": "object", "description": "Araca gönderilecek argümanlar sözlüğü"},
            },
            "required": ["target", "tool_name"],
        },
        mesh_exec,
    )
