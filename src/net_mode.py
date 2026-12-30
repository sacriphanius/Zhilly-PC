import asyncio
import json
import logging
import secrets
import shutil
import socket
import ssl
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Coroutine, Optional

from aiohttp import WSMsgType, web

logger = logging.getLogger(__name__)

CERT_DIR = Path.home() / ".config" / "zhilly-pc"
CERT_FILE = CERT_DIR / "net_cert.pem"
KEY_FILE = CERT_DIR / "net_key.pem"

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>Zhilly — Ağ Modu</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.png" type="image/png">
<link rel="apple-touch-icon" sizes="256x256" href="/icon.png">
<meta name="theme-color" content="#18181b">
<meta name="apple-mobile-web-app-capable" content="yes">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #18181b;
    color: #e4e4e7;
    font-family: system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 16px;
  }
  .card {
    width: 100%;
    max-width: 460px;
    background: #222226;
    border: 1px solid #3f3f46;
    border-radius: 16px;
    padding: 20px;
    box-shadow: 0 12px 32px rgba(0,0,0,0.45);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
  }
  .topbar {
    width: 100%;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 12px;
    color: #a1a1aa;
  }
  .badge {
    padding: 3px 8px;
    border-radius: 999px;
    background: #27272a;
    border: 1px solid #3f3f46;
    font-weight: 600;
  }
  canvas {
    width: 260px;
    height: 110px;
    background: #141417;
    border: 1px solid #3f3f46;
    border-radius: 14px;
  }
  .row { width: 100%; display: flex; gap: 8px; }
  input {
    flex: 1;
    background: #141417;
    color: #f4f4f5;
    border: 1px solid #3f3f46;
    border-radius: 10px;
    padding: 10px 12px;
    font-size: 15px;
    outline: none;
  }
  input:focus { border-color: #00f0ff; }
  button {
    background: #27272a;
    color: #f4f4f5;
    border: 1px solid #00f0ff;
    border-radius: 10px;
    padding: 10px 16px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
  }
  button.primary { background: #0e7490; border-color: #00f0ff; width: 100%; }
  button.danger { border-color: #ef4444; color: #fca5a5; font-size: 12px; padding: 5px 10px; }
  button.quick { font-size: 12px; padding: 6px 10px; border-color: #3f3f46; flex: 1; min-width: 90px; }
  select {
    background: #141417; color: #f4f4f5; border: 1px solid #3f3f46;
    border-radius: 10px; padding: 8px 10px; font-size: 13px; outline: none;
  }
  .quick-row { width: 100%; display: flex; flex-wrap: wrap; gap: 6px; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  .log {
    width: 100%;
    height: 160px;
    overflow-y: auto;
    background: #141417;
    border: 1px solid #3f3f46;
    border-radius: 10px;
    padding: 10px;
    font-size: 13px;
    line-height: 1.45;
  }
  .log div { margin-bottom: 6px; }
  .who-you { color: #94a3b8; font-weight: 600; }
  .who-bot { color: #00f0ff; font-weight: 600; }
  .err { color: #f87171; font-size: 13px; min-height: 18px; }
  .hidden { display: none !important; }
</style>
</head>
<body>
  <div class="card" id="loginCard">
    <div style="font-size:18px;font-weight:700;">ZHILLY // AĞ MODU</div>
    <div style="font-size:13px;color:#a1a1aa;text-align:center;">
      Bağlanmak için Zhilly'nin verdiği 4 haneli PIN kodunu girin.
    </div>
    <div class="row">
      <input id="pinInput" type="password" inputmode="numeric" maxlength="4" placeholder="4 haneli PIN">
      <button onclick="connectPin()">Bağlan</button>
    </div>
    <div class="err" id="loginErr"></div>
  </div>

  <div class="card hidden" id="appCard">
    <div class="topbar">
      <span class="badge" id="stateBadge">STANDBY</span>
      <button class="danger" onclick="closeNetMode()">Ağ Modunu Kapat</button>
    </div>
    <canvas id="eyes" width="260" height="110"></canvas>
    <div class="row" style="align-items:center;">
      <button class="primary" id="micBtn" style="flex:1;" onclick="onMicClick()">Mikrofonu Başlat &amp; Konuş</button>
      <button id="pttToggle" onclick="togglePttMode()" style="font-size:12px;padding:10px 10px;">Mod: Sürekli</button>
    </div>
    <div class="quick-row">
      <button class="quick" onclick="sendQuick('Ekranı oku ve kısaca özetle')">Ekranı Oku</button>
      <button class="quick" onclick="sendQuick('Sistem durumunu özetle')">Sistem</button>
      <button class="quick" onclick="sendQuick('Medyayı duraklat veya devam ettir')">Medya</button>
      <button class="quick" onclick="sendQuick('Yerel ağdaki cihazları kontrol et')">Ağ Tara</button>
    </div>
    <div class="row" style="align-items:center;">
      <select id="uploadMode" style="flex:1;">
        <option value="ocr">Fotoğrafı Oku (OCR)</option>
        <option value="krita">Krita'ya Referans Ekle</option>
        <option value="save">Sadece Masaüstüne Kaydet</option>
      </select>
      <input id="fileInput" type="file" accept="image/*" class="hidden" onchange="uploadPhoto(this.files[0]); this.value='';">
      <button onclick="document.getElementById('fileInput').click()">📷 Fotoğraf</button>
    </div>
    <div class="log" id="logBox"></div>
    <div class="row">
      <input id="txtInput" type="text" placeholder="Yazılı komut gönder..." onkeydown="if(event.key==='Enter')sendText()">
      <button onclick="sendText()">Gönder</button>
    </div>
  </div>

<script>
const THEME_COLORS = {
  cyber: "#00f0ff", jarvis: "#38bdf8", kitt: "#ff2a2a", matrix: "#00ff66",
  anime: "#ff7eb6", netrunner: "#ff0055", hal: "#ff1e1e", pipboy: "#ffb000",
  stealth: "#cbd5e1", classic: "#00f0ff"
};
let ws = null;
let activePin = "";
let pingTimer = null;
let reconnectTimer = null;
let reconnectDelay = 2000;
let manualClose = false;
let curState = "standby";
let curTheme = "cyber";
let curLevel = 0.0;
let playCtx = null;
let micCtx = null;
let micActive = false;
let micStream = null;
let micProc = null;
let micGain = null;
let pttMode = false;
let nextPlayAt = 0;

function addLog(who, text, cls) {
  const box = document.getElementById("logBox");
  const d = document.createElement("div");
  const s = document.createElement("span");
  s.className = cls;
  s.textContent = who + " ";
  d.appendChild(s);
  d.appendChild(document.createTextNode(text));
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
}

function connectPin() {
  const pin = document.getElementById("pinInput").value.trim();
  if (pin.length !== 4) {
    document.getElementById("loginErr").textContent = "4 haneli PIN girin.";
    return;
  }
  activePin = pin;
  manualClose = false;
  reconnectDelay = 2000;
  openWs(pin);
}

function clearTimers() {
  if (pingTimer) { clearInterval(pingTimer); pingTimer = null; }
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
}

function scheduleReconnect() {
  if (manualClose || !activePin || reconnectTimer) return;
  document.getElementById("stateBadge").textContent = "BAĞLANIYOR...";
  const delay = reconnectDelay;
  reconnectDelay = Math.min(10000, reconnectDelay * 1.5);
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    if (!manualClose && activePin && (!ws || ws.readyState > 1)) {
      openWs(activePin);
    }
  }, delay);
}

function openWs(pin) {
  clearTimers();
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const sock = new WebSocket(`${proto}//${location.host}/ws?pin=${encodeURIComponent(pin)}`);
  ws = sock;
  sock.binaryType = "arraybuffer";
  sock.onopen = () => {
    reconnectDelay = 2000;
    const firstLogin = !document.getElementById("appCard").classList.contains("hidden");
    document.getElementById("loginCard").classList.add("hidden");
    document.getElementById("appCard").classList.remove("hidden");
    document.getElementById("loginErr").textContent = "";
    if (!firstLogin) {
      addLog("Sistem:", "Zhilly'ye bağlanıldı. İşlemler ana bilgisayarda çalışır.", "who-bot");
    } else {
      addLog("Sistem:", "Bağlantı yeniden kuruldu.", "who-bot");
    }
    pingTimer = setInterval(() => {
      if (ws && ws.readyState === 1) {
        try { ws.send(JSON.stringify({ type: "ping" })); } catch (_) {}
      }
    }, 20000);
  };
  sock.onclose = (ev) => {
    clearTimers();
    stopMic(false);
    if (ev.code === 4001 || ev.code === 4000 || manualClose) {
      activePin = "";
      document.getElementById("loginCard").classList.remove("hidden");
      document.getElementById("appCard").classList.add("hidden");
      document.getElementById("loginErr").textContent =
        ev.code === 4001 ? "Hatalı PIN." : "Ağ Modu kapatıldı.";
    } else {
      scheduleReconnect();
    }
  };
  sock.onmessage = (ev) => {
    if (ev.data instanceof ArrayBuffer) {
      playPcm16(ev.data);
      return;
    }
    try {
      const m = JSON.parse(ev.data);
      if (m.type === "pong") return;
      if (m.type === "closed") {
        manualClose = true;
        clearTimers();
        return;
      }
      if (m.type === "state") {
        curState = m.state || "standby";
        curTheme = m.theme || "cyber";
        curLevel = m.level || 0;
        document.getElementById("stateBadge").textContent = curState.toUpperCase();
      } else if (m.type === "transcript") {
        addLog(m.who + ":", m.text, m.who === "Siz" ? "who-you" : "who-bot");
      }
    } catch (_) {}
  };
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && activePin && !manualClose && (!ws || ws.readyState > 1)) {
    reconnectDelay = 1000;
    openWs(activePin);
  }
});
window.addEventListener("online", () => {
  if (activePin && !manualClose && (!ws || ws.readyState > 1)) {
    reconnectDelay = 1000;
    openWs(activePin);
  }
});
window.addEventListener("DOMContentLoaded", () => {
  const qp = new URLSearchParams(location.search).get("pin");
  if (qp && qp.trim().length === 4) {
    document.getElementById("pinInput").value = qp.trim();
    connectPin();
  }
});

function sendText() {
  const inp = document.getElementById("txtInput");
  const t = inp.value.trim();
  if (!t || !ws || ws.readyState !== 1) return;
  inp.value = "";
  addLog("Siz:", t, "who-you");
  ws.send(JSON.stringify({ type: "text", text: t }));
}

function sendQuick(cmd) {
  if (!ws || ws.readyState !== 1) return;
  addLog("Siz:", cmd, "who-you");
  ws.send(JSON.stringify({ type: "text", text: cmd }));
}

async function uploadPhoto(file) {
  if (!file || !activePin) return;
  const mode = document.getElementById("uploadMode").value || "ocr";
  addLog("Sistem:", `Fotoğraf yükleniyor (${file.name})...`, "who-you");
  try {
    const res = await fetch(
      `/upload?pin=${encodeURIComponent(activePin)}&mode=${encodeURIComponent(mode)}&name=${encodeURIComponent(file.name)}`,
      { method: "POST", body: file }
    );
    const data = await res.json();
    if (!res.ok || !data.ok) {
      addLog("Hata:", data.error || "Yükleme başarısız.", "who-you");
    } else {
      addLog("Sistem:", `Fotoğraf kaydedildi: ${data.filename}`, "who-bot");
    }
  } catch (err) {
    addLog("Hata:", String(err), "who-you");
  }
}

function closeNetMode() {
  manualClose = true;
  clearTimers();
  if (ws && ws.readyState === 1) {
    ws.send(JSON.stringify({ type: "close_net_mode" }));
  }
}

async function startMic() {
  if (micActive) return;
  try {
    if (!playCtx) playCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (playCtx.state === "suspended") await playCtx.resume();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      addLog("Uyarı:", "Tarayıcı bu adreste mikrofonu engelledi (HTTPS gerekli). Yazılı kutuyu kullanabilirsiniz.", "who-you");
      return;
    }
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    micCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (micCtx.state === "suspended") await micCtx.resume();
    const src = micCtx.createMediaStreamSource(micStream);
    micProc = micCtx.createScriptProcessor(2048, 1, 1);
    micGain = micCtx.createGain();
    micGain.gain.value = 0;
    const inRate = micCtx.sampleRate;
    const ratio = inRate / 16000;
    let buf = [];
    let phase = 0.0;
    let prevSample = 0.0;
    micProc.onaudioprocess = (e) => {
      if (!micActive || !ws || ws.readyState !== 1) return;
      const inp = e.inputBuffer.getChannelData(0);
      let peak = 0;
      if (inRate === 16000) {
        for (let i = 0; i < inp.length; i++) {
          const v = inp[i];
          if (Math.abs(v) > peak) peak = Math.abs(v);
          const s = Math.max(-1, Math.min(1, v));
          buf.push(s < 0 ? s * 0x8000 : s * 0x7fff);
        }
      } else {
        while (phase < inp.length) {
          const idx = Math.floor(phase);
          const frac = phase - idx;
          const s0 = idx === 0 ? prevSample : inp[idx - 1];
          const s1 = inp[idx];
          const v = s0 + (s1 - s0) * frac;
          if (Math.abs(v) > peak) peak = Math.abs(v);
          const s = Math.max(-1, Math.min(1, v));
          buf.push(s < 0 ? s * 0x8000 : s * 0x7fff);
          phase += ratio;
        }
        phase -= inp.length;
        prevSample = inp[inp.length - 1] || 0;
      }
      const btn = document.getElementById("micBtn");
      if (btn && micActive) {
        const bars = peak > 0.04 ? " |||" : (peak > 0.01 ? " ||" : "");
        btn.textContent = (pttMode ? "Konuşuluyor..." : "Dinleniyor...") + bars + (pttMode ? "" : " (Durdurmak için dokun)");
      }
      while (buf.length >= 960) {
        const pcm = new Int16Array(buf.splice(0, 960));
        ws.send(pcm.buffer);
      }
    };
    src.connect(micProc);
    micProc.connect(micGain);
    micGain.connect(micCtx.destination);
    micActive = true;
    document.getElementById("micBtn").textContent = pttMode ? "Konuşuluyor..." : "Dinleniyor... (Durdurmak için dokun)";
    if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "mic_start" }));
  } catch (err) {
    addLog("Mikrofon Hatası:", String(err), "who-you");
  }
}

function stopMic(sendStop = true) {
  const wasActive = micActive;
  micActive = false;
  if (micProc) { try { micProc.disconnect(); } catch (_) {} micProc = null; }
  if (micGain) { try { micGain.disconnect(); } catch (_) {} micGain = null; }
  if (micStream) { micStream.getTracks().forEach(t => t.stop()); micStream = null; }
  if (micCtx) { try { micCtx.close(); } catch (_) {} micCtx = null; }
  const btn = document.getElementById("micBtn");
  if (btn) btn.textContent = pttMode ? "Basılı Tut & Konuş" : "Mikrofonu Başlat & Konuş";
  if (sendStop && wasActive && ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "mic_stop" }));
}

function onMicClick() {
  if (pttMode) return;
  if (micActive) stopMic(true);
  else startMic();
}

function togglePttMode() {
  stopMic(true);
  pttMode = !pttMode;
  document.getElementById("pttToggle").textContent = pttMode ? "Mod: Bas-Konuş" : "Mod: Sürekli";
  document.getElementById("micBtn").textContent = pttMode ? "Basılı Tut & Konuş" : "Mikrofonu Başlat & Konuş";
}

const micBtnEl = document.getElementById("micBtn");
micBtnEl.addEventListener("pointerdown", (e) => { if (pttMode) { e.preventDefault(); startMic(); } });
for (const evName of ["pointerup", "pointerleave", "pointercancel"]) {
  micBtnEl.addEventListener(evName, () => { if (pttMode && micActive) stopMic(true); });
}

function playPcm16(ab) {
  if (!playCtx) playCtx = new (window.AudioContext || window.webkitAudioContext)();
  if (playCtx.state === "suspended") playCtx.resume();
  const i16 = new Int16Array(ab);
  if (!i16.length) return;
  const audioBuf = playCtx.createBuffer(1, i16.length, 24000);
  const ch = audioBuf.getChannelData(0);
  for (let i = 0; i < i16.length; i++) ch[i] = i16[i] / 32768.0;
  const src = playCtx.createBufferSource();
  src.buffer = audioBuf;
  src.connect(playCtx.destination);
  const now = playCtx.currentTime;
  if (nextPlayAt < now) nextPlayAt = now + 0.02;
  src.start(nextPlayAt);
  nextPlayAt += audioBuf.duration;
}

const canvas = document.getElementById("eyes");
const ctx = canvas.getContext("2d");
function drawEyes() {
  const t = performance.now() / 1000;
  const w = canvas.width, h = canvas.height, cy = h / 2;
  const col = THEME_COLORS[curTheme] || "#00f0ff";
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = col;
  ctx.fillStyle = col;
  ctx.shadowColor = col;
  ctx.shadowBlur = 12;
  if (curState === "active_speaking") {
    const bars = 13, bw = 8, gap = 6, sx = (w - (bars * bw + (bars - 1) * gap)) / 2;
    for (let i = 0; i < bars; i++) {
      const bh = Math.max(8, 52 * Math.max(0.35, curLevel) * (0.4 + 0.6 * Math.abs(Math.sin(t * 14 + i * 0.8))));
      ctx.fillRect(sx + i * (bw + gap), cy - bh / 2, bw, bh);
    }
  } else if (curState === "active_thinking") {
    const px = 30 + (w - 90) * (0.5 + 0.5 * Math.sin(t * 4.5));
    ctx.fillRect(px, cy - 5, 34, 10);
  } else {
    const eh = curState === "standby" ? 7 : ((t % 3.8 > 3.66) ? 4 : 30);
    for (const ex of [w * 0.34, w * 0.66]) {
      ctx.beginPath();
      ctx.roundRect(ex - 24, cy - eh / 2, 48, eh, 8);
      ctx.fill();
    }
  }
  requestAnimationFrame(drawEyes);
}
drawEyes();
</script>
</body>
</html>
"""


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _ensure_self_signed_cert(lan_ip: str) -> ssl.SSLContext | None:
    if not shutil.which("openssl"):
        return None
    try:
        CERT_DIR.mkdir(parents=True, exist_ok=True)
        if not CERT_FILE.exists() or not KEY_FILE.exists():
            subprocess.run(
                [
                    "openssl", "req", "-x509", "-newkey", "rsa:2048",
                    "-keyout", str(KEY_FILE), "-out", str(CERT_FILE),
                    "-days", "365", "-nodes",
                    "-subj", f"/CN={lan_ip}",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=10,
            )
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(CERT_FILE), str(KEY_FILE))
        return ctx
    except Exception:
        return None


class NetworkModeServer:
    def __init__(
        self,
        on_wake: Callable[[], Coroutine[Any, Any, None]],
        on_text: Callable[[str], Coroutine[Any, Any, None]],
        on_close_requested: Callable[[], Coroutine[Any, Any, None]],
        on_mic_stop: Optional[Callable[[], Coroutine[Any, Any, None]]] = None,
        port: int = 8765,
    ) -> None:
        self._on_wake = on_wake
        self._on_text = on_text
        self._on_close_requested = on_close_requested
        self._on_mic_stop = on_mic_stop
        self._port = port
        self.enabled = False
        self.pin = ""
        self.lan_url = ""
        self.local_url = ""
        self._runner: Optional[web.AppRunner] = None
        self._client_ws: Optional[web.WebSocketResponse] = None
        self._pcm_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=100)

    @property
    def has_client(self) -> bool:
        return self._client_ws is not None and not self._client_ws.closed

    async def start(self) -> tuple[str, str, str]:
        if self.enabled:
            return self.lan_url, self.local_url, self.pin

        self.pin = f"{secrets.randbelow(9000) + 1000}"
        lan_ip = get_lan_ip()
        ssl_ctx = _ensure_self_signed_cert(lan_ip)
        scheme = "https" if ssl_ctx else "http"

        app = web.Application(client_max_size=12 * 1024 * 1024)
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/manifest.webmanifest", self._handle_manifest)
        app.router.add_get("/icon.png", self._handle_icon)
        app.router.add_get("/ws", self._handle_ws)
        app.router.add_post("/upload", self._handle_upload)

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "0.0.0.0", self._port, ssl_context=ssl_ctx)
        await site.start()

        self.enabled = True
        self.lan_url = f"{scheme}://{lan_ip}:{self._port}"
        self.local_url = f"{scheme}://localhost:{self._port}"
        while not self._pcm_queue.empty():
            self._pcm_queue.get_nowait()
        return self.lan_url, self.local_url, self.pin

    async def stop(self) -> None:
        self.enabled = False
        if self._client_ws is not None and not self._client_ws.closed:
            try:
                await self._client_ws.send_json({"type": "closed"})
            except Exception:
                pass
            try:
                await self._client_ws.close(code=4000, message=b"Network mode closed")
            except Exception:
                pass
        self._client_ws = None
        if self._runner is not None:
            try:
                await self._runner.cleanup()
            except Exception:
                pass
            self._runner = None

    async def _handle_index(self, _request: web.Request) -> web.Response:
        return web.Response(text=HTML_PAGE, content_type="text/html")

    async def _handle_manifest(self, _request: web.Request) -> web.Response:
        manifest = {
            "name": "Zhilly Ağ Modu",
            "short_name": "Zhilly",
            "start_url": "/",
            "display": "standalone",
            "background_color": "#18181b",
            "theme_color": "#18181b",
            "icons": [{"src": "/icon.png", "sizes": "256x256", "type": "image/png", "purpose": "any maskable"}],
        }
        return web.json_response(manifest, content_type="application/manifest+json")

    async def _handle_icon(self, _request: web.Request) -> web.Response:
        icon_path = Path(__file__).resolve().parents[1] / "assets" / "zhilly-icon.png"
        if icon_path.is_file():
            return web.Response(body=icon_path.read_bytes(), content_type="image/png")
        return web.Response(status=404)

    async def _handle_upload(self, request: web.Request) -> web.Response:
        pin = request.query.get("pin", "").strip()
        if not self.enabled or pin != self.pin:
            return web.json_response({"ok": False, "error": "Hatalı PIN"}, status=401)
        data = await request.read()
        if not data:
            return web.json_response({"ok": False, "error": "Boş dosya"}, status=400)
        mode = request.query.get("mode", "ocr").strip().lower()
        raw_name = request.query.get("name", "photo.jpg").strip()
        ext = Path(raw_name).suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        desk = Path.home() / ("Masaüstü" if (Path.home() / "Masaüstü").exists() else "Desktop")
        desk.mkdir(parents=True, exist_ok=True)
        fname = f"zhilly_net_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
        out_path = desk / fname
        out_path.write_bytes(data)

        if mode == "ocr":
            asyncio.create_task(self._on_text(f"Telefondan gönderilen fotoğraftaki yazıları read_image_ocr ile oku ve özetle: {out_path}"))
        elif mode == "krita":
            asyncio.create_task(self._on_text(f"Telefondan gönderilen fotoğrafı krita_studio add_reference ile Krita'ya ekle: {out_path}"))
        return web.json_response({"ok": True, "filename": fname, "path": str(out_path), "mode": mode})

    async def _handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        pin = request.query.get("pin", "").strip()
        ws = web.WebSocketResponse(heartbeat=20.0)
        await ws.prepare(request)
        if not self.enabled or pin != self.pin:
            await ws.close(code=4001, message=b"Invalid PIN")
            return ws

        if self._client_ws is not None and not self._client_ws.closed:
            try:
                await self._client_ws.close()
            except Exception:
                pass
        self._client_ws = ws

        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    if self._pcm_queue.full():
                        try:
                            self._pcm_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    await self._pcm_queue.put(bytes(msg.data))
                elif msg.type == WSMsgType.TEXT:
                    try:
                        data = json.loads(msg.data)
                    except Exception:
                        continue
                    mtype = data.get("type")
                    if mtype == "ping":
                        await ws.send_json({"type": "pong"})
                    elif mtype in ("wake", "mic_start"):
                        await self._on_wake()
                    elif mtype == "mic_stop":
                        if self._on_mic_stop:
                            await self._on_mic_stop()
                    elif mtype == "text":
                        txt = str(data.get("text") or "").strip()
                        if txt:
                            await self._on_text(txt)
                    elif mtype == "close_net_mode":
                        asyncio.create_task(self._on_close_requested())
        finally:
            if self._client_ws is ws:
                self._client_ws = None
        return ws

    async def read_capture_frame(self) -> bytes:
        return await self._pcm_queue.get()

    async def send_audio(self, pcm_bytes: bytes) -> None:
        ws = self._client_ws
        if ws is not None and not ws.closed:
            try:
                await ws.send_bytes(pcm_bytes)
            except Exception:
                pass

    async def send_state(self, state: str, theme: str, level: float = 0.0) -> None:
        ws = self._client_ws
        if ws is not None and not ws.closed:
            try:
                await ws.send_json({"type": "state", "state": state, "theme": theme, "level": round(level, 2)})
            except Exception:
                pass

    async def send_transcript(self, who: str, text: str) -> None:
        ws = self._client_ws
        if ws is not None and not ws.closed:
            try:
                await ws.send_json({"type": "transcript", "who": who, "text": text})
            except Exception:
                pass
