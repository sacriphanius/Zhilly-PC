import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import shutil
import socket
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Coroutine, Dict, Optional

from mesh.node_config import NodeConfig

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 25 * 1024 * 1024
SIGNATURE_TTL_SECONDS = 60.0


def _canonical_bytes(payload: Dict[str, Any]) -> bytes:
    clean = {k: v for k, v in payload.items() if k != "sig"}
    return json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_payload(payload: Dict[str, Any], secret: str) -> Dict[str, Any]:
    body = dict(payload)
    body.setdefault("ts", round(time.time(), 3))
    body.setdefault("nonce", uuid.uuid4().hex[:8])
    sig = hmac.new(secret.encode("utf-8"), _canonical_bytes(body), hashlib.sha256).hexdigest()
    body["sig"] = sig
    return body


def verify_payload(payload: Dict[str, Any], secret: str) -> bool:
    sig = payload.get("sig")
    ts = payload.get("ts")
    if not isinstance(sig, str) or not isinstance(ts, (int, float)):
        return False
    if abs(time.time() - float(ts)) > SIGNATURE_TTL_SECONDS:
        return False
    expected = hmac.new(secret.encode("utf-8"), _canonical_bytes(payload), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


@dataclass
class MeshPeer:
    node_id: str
    name: str
    ip: str
    tcp_port: int
    status: str = "standby"
    last_seen: float = 0.0

    def display_label(self, duplicate_name: bool = False) -> str:
        if duplicate_name:
            return f"{self.name} ({self.node_id[:4]})"
        return self.name


class _MeshUdpProtocol(asyncio.DatagramProtocol):
    def __init__(self, service: "MeshService") -> None:
        self._service = service
        self.transport: Optional[asyncio.DatagramTransport] = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self._service._handle_udp_packet(data, addr)


class MeshService:
    def __init__(
        self,
        config: NodeConfig,
        status_fn: Optional[Callable[[], str]] = None,
        on_say: Optional[Callable[[str, str], Coroutine[Any, Any, None]]] = None,
        on_ask: Optional[Callable[[str, str], Coroutine[Any, Any, str]]] = None,
        on_tool: Optional[Callable[[str, Dict[str, Any]], Coroutine[Any, Any, str]]] = None,
        resolve_path: Optional[Callable[[str], Path]] = None,
        on_transfer_progress: Optional[Callable[[int, str], None]] = None,
    ) -> None:
        self.config = config
        self._status_fn = status_fn or (lambda: "standby")
        self._on_say = on_say
        self._on_ask = on_ask
        self._on_tool = on_tool
        self._resolve_path = resolve_path or (lambda p: Path(p).expanduser().resolve())
        self._on_transfer_progress = on_transfer_progress
        self._peers: Dict[str, MeshPeer] = {}
        self._udp_transport: Optional[asyncio.DatagramTransport] = None
        self._tcp_server: Optional[asyncio.AbstractServer] = None
        self._actual_tcp_port: int = config.tcp_port
        self._scan_event: Optional[asyncio.Event] = None

    @property
    def peers(self) -> Dict[str, MeshPeer]:
        return dict(self._peers)

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            self._tcp_server = await asyncio.start_server(
                self._handle_tcp_client,
                "0.0.0.0",
                self.config.tcp_port,
            )
            sock = self._tcp_server.sockets[0]
            self._actual_tcp_port = sock.getsockname()[1]
        except OSError:
            self._tcp_server = await asyncio.start_server(self._handle_tcp_client, "0.0.0.0", 0)
            sock = self._tcp_server.sockets[0]
            self._actual_tcp_port = sock.getsockname()[1]

        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", self.config.udp_port))
            sock.setblocking(False)
            transport, _ = await loop.create_datagram_endpoint(
                lambda: _MeshUdpProtocol(self),
                sock=sock,
            )
            self._udp_transport = transport
        except Exception as exc:
            logger.warning("Mesh UDP dinleyici başlatılamadı: %s", exc)

        logger.info(
            "Mesh servisi hazır: ad=%s, id=%s, tcp=%d, udp=%d",
            self.config.name,
            self.config.node_id,
            self._actual_tcp_port,
            self.config.udp_port,
        )

    async def stop(self) -> None:
        if self._udp_transport is not None:
            self._udp_transport.close()
            self._udp_transport = None
        if self._tcp_server is not None:
            self._tcp_server.close()
            await self._tcp_server.wait_closed()
            self._tcp_server = None

    def _handle_udp_packet(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            msg = json.loads(data.decode("utf-8"))
        except Exception:
            return
        if not isinstance(msg, dict):
            return
        if not verify_payload(msg, self.config.mesh_key):
            return
        sender_id = str(msg.get("node_id") or "")
        if not sender_id or sender_id == self.config.node_id:
            return

        kind = msg.get("type")
        if kind == "DISCOVER":
            if not self.config.visible or self._udp_transport is None:
                return
            reply = sign_payload(
                {
                    "type": "HERE",
                    "node_id": self.config.node_id,
                    "name": self.config.name,
                    "tcp_port": self._actual_tcp_port,
                    "status": self._status_fn(),
                },
                self.config.mesh_key,
            )
            try:
                self._udp_transport.sendto(json.dumps(reply, ensure_ascii=False).encode("utf-8"), addr)
            except Exception:
                pass
        elif kind == "HERE":
            peer = MeshPeer(
                node_id=sender_id,
                name=str(msg.get("name") or sender_id),
                ip=addr[0],
                tcp_port=int(msg.get("tcp_port") or self.config.tcp_port),
                status=str(msg.get("status") or "standby"),
                last_seen=time.time(),
            )
            self._peers[sender_id] = peer

    async def discover_peers(self, timeout: float = 1.0) -> list[MeshPeer]:
        self._peers.clear()
        if self._udp_transport is None:
            return []
        packet = sign_payload(
            {
                "type": "DISCOVER",
                "node_id": self.config.node_id,
                "name": self.config.name,
            },
            self.config.mesh_key,
        )
        raw = json.dumps(packet, ensure_ascii=False).encode("utf-8")
        try:
            self._udp_transport.sendto(raw, ("255.255.255.255", self.config.udp_port))
        except Exception as exc:
            logger.warning("Mesh tarama paketi gönderilemedi: %s", exc)
            return []
        await asyncio.sleep(max(0.2, min(timeout, 5.0)))
        return sorted(self._peers.values(), key=lambda p: (p.name.lower(), p.node_id))

    def resolve_peer(self, target: str) -> Optional[MeshPeer]:
        q = target.strip().lower()
        if not q:
            return None
        for peer in self._peers.values():
            if peer.node_id.lower() == q or peer.name.lower() == q:
                return peer
        for peer in self._peers.values():
            if q in peer.name.lower() or peer.node_id.lower().startswith(q):
                return peer
        return None

    def _emit_progress(self, pct: int, label: str) -> None:
        if self._on_transfer_progress is not None:
            try:
                self._on_transfer_progress(max(0, min(100, int(pct))), label)
            except Exception:
                pass

    async def _send_tcp(
        self,
        peer: MeshPeer,
        payload: Dict[str, Any],
        timeout: float = 15.0,
        progress_label: str = "",
        expected_resp_bytes: int = 0,
    ) -> Dict[str, Any]:
        signed = sign_payload(
            {
                **payload,
                "from_id": self.config.node_id,
                "from_name": self.config.name,
            },
            self.config.mesh_key,
        )
        raw_req = (json.dumps(signed, ensure_ascii=False) + "\n").encode("utf-8")
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(peer.ip, peer.tcp_port),
            timeout=5.0,
        )
        try:
            if progress_label and len(raw_req) > 4096:
                total = len(raw_req)
                sent = 0
                self._emit_progress(0, progress_label)
                chunk_size = 65536
                for offset in range(0, total, chunk_size):
                    chunk = raw_req[offset : offset + chunk_size]
                    writer.write(chunk)
                    await writer.drain()
                    sent += len(chunk)
                    self._emit_progress(int(sent * 100 / total), progress_label)
            else:
                writer.write(raw_req)
                await writer.drain()

            if progress_label and expected_resp_bytes > 0:
                self._emit_progress(10, progress_label)
            buf = bytearray()
            while True:
                chunk = await asyncio.wait_for(reader.read(65536), timeout=timeout)
                if not chunk:
                    break
                buf.extend(chunk)
                if progress_label and expected_resp_bytes > 0:
                    pct = min(98, 10 + int(len(buf) * 88 / expected_resp_bytes))
                    self._emit_progress(pct, progress_label)
                if b"\n" in chunk:
                    break
            raw = bytes(buf).split(b"\n", 1)[0]
            if not raw:
                return {"ok": False, "error": "Boş yanıt"}
            res = json.loads(raw.decode("utf-8"))
            if progress_label:
                self._emit_progress(100, progress_label)
            return res
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _handle_tcp_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=20.0)
            if not raw:
                return
            req = json.loads(raw.decode("utf-8"))
            if not isinstance(req, dict) or not verify_payload(req, self.config.mesh_key):
                resp = {"ok": False, "error": "Yetkisiz veya geçersiz imza"}
            else:
                resp = await self._dispatch_request(req)
            writer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            await writer.drain()
        except Exception as exc:
            try:
                writer.write((json.dumps({"ok": False, "error": str(exc)}) + "\n").encode("utf-8"))
                await writer.drain()
            except Exception:
                pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _dispatch_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        action = str(req.get("action") or "")
        sender = str(req.get("from_name") or req.get("from_id") or "Bilinmeyen")

        if action == "status":
            return {
                "ok": True,
                "node_id": self.config.node_id,
                "name": self.config.name,
                "status": self._status_fn(),
            }

        if action == "say":
            text = str(req.get("text") or "").strip()
            if not text:
                return {"ok": False, "error": "Boş mesaj"}
            await self._notify(f"Zhilly ({sender})", text)
            if self._on_say is not None:
                await self._on_say(sender, text)
            return {"ok": True, "delivered": text}

        if action == "clipboard":
            text = str(req.get("text") or "")
            ok = await self._write_clipboard(text)
            if ok:
                await self._notify(f"Zhilly Pano ({sender})", text[:120])
            return {"ok": ok, "error": "" if ok else "Pano aracı bulunamadı (xclip/xsel/wl-copy)"}

        if action == "file":
            filename = Path(str(req.get("filename") or "dosya.bin")).name
            b64 = str(req.get("data_b64") or "")
            try:
                raw_bytes = base64.b64decode(b64.encode("ascii"), validate=True)
            except Exception:
                return {"ok": False, "error": "Geçersiz dosya verisi"}
            if len(raw_bytes) > MAX_FILE_BYTES:
                return {"ok": False, "error": "Dosya 25 MB sınırını aşıyor"}
            dest_dir = Path.home() / "Desktop" / "Zhilly_Received"
            if not (Path.home() / "Desktop").exists():
                dest_dir = Path.home() / "Downloads" / "Zhilly_Received"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / filename
            if dest.exists():
                dest = dest_dir / f"{dest.stem}_{int(time.time())}{dest.suffix}"
            dest.write_bytes(raw_bytes)
            await self._notify(f"Zhilly Dosya ({sender})", f"Kaydedildi: {dest}")
            return {"ok": True, "path": str(dest)}

        if action == "pull":
            remote_path = str(req.get("path") or "").strip()
            if not remote_path:
                return {"ok": False, "error": "Dosya yolu belirtilmedi"}
            try:
                target_file = self._resolve_path(remote_path)
            except Exception as exc:
                return {"ok": False, "error": f"Geçersiz yol: {exc}"}
            if not target_file.is_file():
                return {"ok": False, "error": f"Dosya bulunamadı: {target_file}"}
            if target_file.stat().st_size > MAX_FILE_BYTES:
                return {"ok": False, "error": "Dosya 25 MB sınırını aşıyor"}
            b64 = base64.b64encode(target_file.read_bytes()).decode("ascii")
            await self._notify(f"Zhilly Mesh ({sender})", f"Dosya gönderildi: {target_file.name}")
            return {"ok": True, "filename": target_file.name, "data_b64": b64}

        if action == "tool":
            tool_name = str(req.get("tool") or "").strip()
            arguments = req.get("arguments") or {}
            if not tool_name:
                return {"ok": False, "error": "Araç adı belirtilmedi"}
            if tool_name.startswith("mesh_"):
                return {"ok": False, "error": "Uzak cihaz üzerinden başka bir mesh_* aracı çağrılamaz"}
            if self._on_tool is None:
                return {"ok": False, "error": "Uzak araç çalıştırıcı bağlı değil"}
            if not isinstance(arguments, dict):
                return {"ok": False, "error": "arguments bir nesne (dict) olmalıdır"}
            output = await self._on_tool(tool_name, arguments)
            return {"ok": True, "output": output}

        if action == "ask":
            question = str(req.get("question") or "").strip()
            if not question:
                return {"ok": False, "error": "Boş soru"}
            if self._on_ask is not None:
                answer = await self._on_ask(sender, question)
                return {"ok": True, "answer": answer}
            if self._on_tool is not None:
                sys_out = await self._on_tool("system_info", {})
                return {
                    "ok": True,
                    "answer": f"{self.config.name} ({self._status_fn()}): {sys_out}",
                }
            return {
                "ok": True,
                "answer": f"{self.config.name} şu an {self._status_fn()} durumunda.",
            }

        return {"ok": False, "error": f"Bilinmeyen eylem: {action}"}

    async def send_say(self, target: str, text: str) -> Dict[str, Any]:
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        return await self._send_tcp(peer, {"action": "say", "text": text})

    async def send_clipboard(self, target: str, text: str) -> Dict[str, Any]:
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        return await self._send_tcp(peer, {"action": "clipboard", "text": text})

    async def send_file(self, target: str, file_path: Path) -> Dict[str, Any]:
        if not file_path.is_file():
            return {"ok": False, "error": f"Dosya bulunamadı: {file_path}"}
        size = file_path.stat().st_size
        if size > MAX_FILE_BYTES:
            return {"ok": False, "error": "Dosya 25 MB sınırını aşıyor."}
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        return await self._send_tcp(
            peer,
            {"action": "file", "filename": file_path.name, "data_b64": b64},
            timeout=30.0,
            progress_label=f"↑ {file_path.name}",
        )

    async def pull_file(self, target: str, remote_path: str, dest_dir: Optional[Path] = None) -> Dict[str, Any]:
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        fname = Path(remote_path).name or "dosya"
        res = await self._send_tcp(
            peer,
            {"action": "pull", "path": remote_path},
            timeout=30.0,
            progress_label=f"↓ {fname}",
            expected_resp_bytes=65536,
        )
        if not res.get("ok"):
            return res
        filename = Path(str(res.get("filename") or "dosya.bin")).name
        b64 = str(res.get("data_b64") or "")
        try:
            raw_bytes = base64.b64decode(b64.encode("ascii"), validate=True)
        except Exception:
            return {"ok": False, "error": "Geçersiz dosya verisi alındı"}
        if dest_dir is None:
            dest_dir = Path.home() / "Desktop" / "Zhilly_Received"
            if not (Path.home() / "Desktop").exists():
                dest_dir = Path.home() / "Downloads" / "Zhilly_Received"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / filename
        if dest.exists():
            dest = dest_dir / f"{dest.stem}_{int(time.time())}{dest.suffix}"
        dest.write_bytes(raw_bytes)
        await self._notify(f"Zhilly Dosya ({peer.name})", f"Alındı: {dest}")
        return {"ok": True, "path": str(dest), "size": len(raw_bytes)}

    async def exec_peer_tool(
        self,
        target: str,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        return await self._send_tcp(
            peer,
            {"action": "tool", "tool": tool_name, "arguments": arguments or {}},
            timeout=60.0,
        )

    async def ask_peer(self, target: str, question: str) -> Dict[str, Any]:
        peer = self.resolve_peer(target)
        if peer is None:
            await self.discover_peers(timeout=0.8)
            peer = self.resolve_peer(target)
        if peer is None:
            return {"ok": False, "error": f"'{target}' adlı cihaz ağda bulunamadı."}
        return await self._send_tcp(peer, {"action": "ask", "question": question})

    async def _notify(self, title: str, body: str) -> None:
        if not shutil.which("notify-send"):
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                "notify-send",
                "-u",
                "normal",
                title,
                body,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
        except Exception:
            pass

    async def _write_clipboard(self, text: str) -> bool:
        cmds = []
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            cmds.append(["wl-copy"])
        if shutil.which("xclip"):
            cmds.append(["xclip", "-selection", "clipboard"])
        if shutil.which("xsel"):
            cmds.append(["xsel", "--clipboard", "--input"])
        for cmd in cmds:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.communicate(text.encode("utf-8"))
                if proc.returncode == 0:
                    return True
            except Exception:
                continue
        return False
