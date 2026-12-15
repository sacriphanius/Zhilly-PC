<div align="center">
  <img src="assets/zhilly-icon.png" alt="Zhilly PC — XiaoZhi AI Linux Voice Desktop Assistant" width="140" />
  <h1>Zhilly PC</h1>
  <p><strong>XiaoZhi AI Powered Linux Voice Desktop Assistant &amp; Blue Team Companion</strong></p>
  <p><em>MX Linux (KDE Plasma) • M5Stack Cardputer Protocol • Opus Audio • MCP Desktop Automation • Offline Wake Word</em></p>
  <p>
    <a href="#english">English</a> •
    <a href="#türkçe">Türkçe</a>
  </p>
</div>

---

<a name="english"></a>
## English

**Zhilly PC** is a lightweight, open-source Linux desktop voice assistant built on top of the **XiaoZhi AI** ecosystem (`api.tenclass.net/xiaozhi`). It connects an **MX Linux (KDE Plasma)** computer to XiaoZhi AI servers using the **M5Stack Cardputer** OTA/PIN identity and WebSocket Opus audio protocol, combining natural voice conversation with full **MCP (Model Context Protocol)** desktop automation, screen OCR & clicking, document reading, and defensive cybersecurity (Blue Team) tools.

### Why Zhilly PC?
- **Powered by XiaoZhi AI:** Uses XiaoZhi's cloud ASR, LLM (e.g., Qwen 3.6, DeepSeek V4), and TTS pipeline while keeping the Linux client lightweight (~40–160 MB RAM).
- **Signature Firmware Eyes:** Renders real animated OLED eyes extracted from ESP32 firmware (`espressif2022__esp_emote_assets`) in a draggable, always-on-top corner widget with live emotion sync (`happy`, `sad`, `angry`, `confused`, `cry`, `shocked`, `winking`, `sleep`).
- **Lazy Standby Connection:** Stays disconnected in `STANDBY` mode and connects on wake, minimizing bandwidth and server load.
- **Hands-Free Gaming & Productivity:** Ask for walkthroughs without alt-tabbing out of games; Zhilly searches the web, reads guide pages, and explains the solution aloud.

---

### Core Features

#### 1. Identity, OTA Activation & Voice Pipeline
- **OTA + Terminal PIN Pairing (`src/ota_auth.py`):** Generates a persistent Cardputer identity (`~/.config/xiaozhi-cardputer/identity.json`), prints the 6-digit activation PIN in the terminal, and saves the WebSocket URL and token.
- **PipeWire + `libopus` Audio (`src/audio/pipewire_io.py`, `src/audio/opus_codec.py`):** 16 kHz mono microphone capture, 24 kHz mono TTS playback, 60 ms Opus frames, barge-in playback flush, and a two-tone wake chime (`play_wake_chime`).
- **Multiple Wake Methods:**
  - Press `Enter` in the terminal,
  - Left-click the floating eye widget,
  - Offline Turkish Vosk wake word (`"zilli"`) with `-w` / `--wake`,
  - External `SIGUSR1` wake trigger via `zilli-wake` (ideal for KDE global shortcuts like `Super+Z`).
- **Natural Sleep Cycle:** Saying *"Görüşürüz"*, *"Hoşça kal"*, or *"Uykuya geç"* waits for the farewell TTS to finish (`sleep_after_tts`) before returning to `STANDBY`.

#### 2. Zhilly Signature Eye Widget (`src/ui/eyes_window.py`)
- Runs in an isolated subprocess so UI issues never crash the voice bridge.
- **Drag & Remember Position:** Hold and drag anywhere on screen (`~/.config/xiaozhi-cardputer/eyes_pos.json`).
- **Right-Click Context Menu:** *Dinle / Uyut* (Listen/Sleep), *Gözleri Gizle* (Hide eyes and continue headless), *Çıkış* (Quit).
- **Live Emotion Sync:** Responds to server `llm`/`tts` emotion events and the `set_emotion` MCP tool.

#### 3. MCP Desktop, Web, Document & Productivity Tools
- **System, Docs & Background Jobs (`src/mcp/system_tools.py`, `src/mcp/job_manager.py`):**
  - `system_info`: CPU load, RAM, and disk usage.
  - `file_ops`: Safe directory listing and file reading within allowed paths.
  - `read_document` & `find_docs`: Search for `.pdf` / `.md` / code files and extract text from PDFs (`pdftotext`) by page range or text files by offset.
  - `process_tools`: Top CPU/RAM processes (`top`), hardware temperatures (`temps` via `sensors`), and process termination (`kill`).
  - `bluetooth_ops`: List, connect, and disconnect Bluetooth devices (`bluetoothctl`).
  - `git_ops`: Check `git status`, `git log`, and `git diff --stat` in any project folder.
  - `run_shell` & `job_status`: Execute shell commands synchronously or in the background (`background=true`) with automatic desktop notification + chime on completion.
- **Desktop, Windows & Media (`src/mcp/desktop_tools.py`):**
  - `window_app`: Launch apps/URLs, list/focus/close/maximize/minimize windows (automatically protecting Zhilly's own terminal `WINDOWID`), send commands directly to open KDE Konsole sessions via `qdbus` (`send_to_terminal`), type Turkish-safe text via Klipper + `Ctrl+V` (`type_text`), press keys (`press_key`), and scroll (`scroll_down`, `scroll_up`).
  - `audio_media` & `media_stream` & `media_download`: Volume/mute/playback control, `now_playing` metadata (`playerctl`), background audio streaming (`mpv`), and background MP3/MP4 downloads (`yt-dlp`).
  - `clipboard_ops`, `kde_control`, `power_session`, `notify_user`, `run_scene` (`work`, `break`, `game`).
- **Screen OCR, Clicking & Vision (`src/mcp/vision_tools.py`):**
  - `capture_screen` & `read_screen`: Captures active window title + OCR text (`scrot`/`spectacle` + `tesseract`) with region filtering (`full`, `right`, `left`, `bottom`) and tail-prioritized output for chat apps like WhatsApp Web.
  - `click_text`: Finds text on screen via OCR and clicks/double-clicks it with `xdotool` (supports `index` for 1st/2nd/3rd match).
  - `capture_camera`: Single-frame webcam snapshot (`ffmpeg`).
- **Web Search & Page Reader (`src/mcp/web_tools.py`):**
  - `search_web_links`: DuckDuckGo and YouTube (`yt-dlp`) numbered title + URL search.
  - `fetch_page_text` & `read_current_page`: Fetches clean text from any URL or grabs the active browser tab's URL (`Ctrl+L`, `Ctrl+C`) to translate and summarize pages in any language.
- **Notes, Reminders & Persistent Memory (`src/mcp/notes_tools.py`, `src/mcp/memory_tools.py`):**
  - `notes_ops` (`notes.json`), `set_reminder` (timed `notify-send` alerts), and `memory_ops` (`memory.json` for long-term `remember` / `recall` / `forget`).

#### 4. Defensive Cybersecurity (Blue Team) Tools (`src/security/`, `src/mcp/security_tools.py`)
- **Command & Path Guard (`guard.py`, `config/policy.json`):** Restricts file access to allowed directories and blocks destructive/root commands (`rm -rf`, `mkfs`, `dd if=`, `shutdown`, `reboot`, `sudo`) without explicit voice confirmation (`confirmed=true`).
- **`url_safety`:** Inspects redirect chains (up to 5 hops), unencrypted HTTP, Punycode (`xn--`), raw IP hosts, and excessive subdomains before opening links.
- **`file_safety`:** Computes `SHA-256`, checks executable (`+x`) permissions, double extensions, `.desktop` `Exec=` targets, and optional `clamscan`.
- **`network_quarantine`:** Instant network kill-switch (`nmcli networking off`) with `confirmed=true` and `restore` support.
- **Proactive USB Guard (`usb_guard.py`):** Monitors `lsusb` in the background and triggers a critical desktop notification + chime whenever a new USB device is plugged in.

---

### Installation & Usage (Linux)

```bash
# System dependencies (MX Linux / Debian / KDE)
sudo apt install pipewire-bin libopus0 wmctrl xdotool scrot tesseract-ocr tesseract-ocr-tur libnotify-bin playerctl mpv poppler-utils lm-sensors

# Python dependencies
pip install -r requirements.txt
# Optional offline wake word (-w):
python3 -m pip install --user vosk
```

Run from anywhere (via `~/.local/bin/zilli`):
```bash
zilli          # Eye widget enabled, wake with Enter / click
zilli -w       # Eye widget + offline "zilli" voice wake word
zilli -x       # Headless mode (no eye widget)
zilli -x -w    # Headless mode + offline "zilli" voice wake word
zilli-wake     # Send SIGUSR1 to wake a running Zhilly instance (bind to Super+Z in KDE)
```

---

<a name="türkçe"></a>
## Türkçe

**Zhilly PC**, **XiaoZhi AI** (`api.tenclass.net/xiaozhi`) altyapısını kullanarak **MX Linux (KDE Plasma)** bilgisayarını **M5Stack Cardputer** kimliğiyle sesli bir masaüstü asistanına dönüştüren hafif ve açık kaynaklı bir köprüdür. Doğal Türkçe sesli sohbeti; **MCP (Model Context Protocol)** tabanlı masaüstü kontrolü, ekran okuma/tıklama, PDF/doküman özetleme ve **Blue Team (savunma)** araçlarıyla birleştirir.

### Neden Zhilly PC?
- **XiaoZhi AI Gücü:** ASR, LLM (Qwen 3.6, DeepSeek V4 vb.) ve TTS yükünü XiaoZhi sunucusunda bırakır; istemci yalnızca ~40–160 MB RAM tüketir.
- **Zhilly Signature Gözler:** ESP32 firmware'inden (`espressif2022__esp_emote_assets`) çıkarılan gerçek animasyonlu gözleri sağ alt köşede sürüklenebilir, her zaman üstte duran bir pencerede gösterir ve konuşma duygusuna göre (`happy`, `sad`, `angry`, `confused`, `cry`, `shocked`, `winking`, `sleep`) anlık ifade değiştirir.
- **Tembel Bağlantı (Uyku Modu):** `STANDBY` durumunda sunucuya bağlı kalmaz; uyandırıldığında bağlanır.
- **Oyun & İş Sırasında Kesintisiz Yardım:** Oyunu alta almadan takıldığınız bölümü sorabilirsiniz; Zhilly webde rehber arar, sayfayı okur ve çözümü sesli olarak anlatır.

---

### Tüm Özellikler

#### 1. Kimlik, OTA Eşleştirme ve Ses Hattı
- **OTA + Terminal PIN (`src/ota_auth.py`):** `~/.config/xiaozhi-cardputer/identity.json` altında kalıcı kimlik üretir, 6 haneli aktivasyon PIN'ini terminale basar ve WebSocket bilgilerini kaydeder.
- **PipeWire + `libopus` (`src/audio/pipewire_io.py`, `src/audio/opus_codec.py`):** `16000 Hz` mikrofon yakalama, `24000 Hz` TTS oynatma, 60 ms Opus çerçeveleri, barge-in ve uyandırma anında kısa sesli geri bildirim (`play_wake_chime`).
- **Uyandırma Seçenekleri:** Terminalde `Enter`, göz penceresine sol tıklama, `-w` ile çevrimdışı Vosk tabanlı **`"zilli"`** sesli uyandırma veya `zilli-wake` (`SIGUSR1` global kısayolu).
- **Veda & Uyku:** *"Görüşürüz"*, *"Hoşça kal"* veya *"Uykuya geç"* dendiğinde veda cümlesi bitene kadar bekler (`sleep_after_tts`) ve `STANDBY` moduna döner.

#### 2. Göz Penceresi (`src/ui/eyes_window.py`)
- Ana ses sürecinden bağımsız çalışır; sürüklenebilir ve son konumu (`eyes_pos.json`) hatırlar.
- **Sağ-Tık Menüsü:** **Dinle / Uyut**, **Gözleri Gizle** (penceresiz devam et) ve **Çıkış**.

#### 3. MCP Masaüstü, Web, Doküman & Verimlilik Araçları
- **Sistem, Doküman & Süreçler (`src/mcp/system_tools.py`, `src/mcp/job_manager.py`):**
  - `system_info`, `file_ops`, `read_document` (PDF sayfa aralığı + metin/kod), `find_docs`, `process_tools` (`top`, `temps`, `kill`), `bluetooth_ops`, `git_ops` (`status`, `log`, `diff`), `run_shell` ve `job_status` (arka plan işi/indirme bittiğinde otomatik masaüstü bildirimi + sesli uyarı).
- **Pencere, Terminal & Medya (`src/mcp/desktop_tools.py`):**
  - `window_app`: Uygulama/URL açma, pencere listeleme/odaklama/kapatma/büyütme/küçültme (kendi terminalini `WINDOWID` ile korur), açık Konsole'a `qdbus` ile komut yazma (`send_to_terminal`), Klipper + `Ctrl+V` ile Türkçe karakter destekli yazı yazma (`type_text`), tuş basma (`press_key`), kaydırma (`scroll_down`, `scroll_up`).
  - `audio_media` (`now_playing` dahil), `media_stream` (`mpv`), `media_download` (`yt-dlp`), `clipboard_ops`, `kde_control`, `power_session`, `notify_user`, `run_scene` (`work`, `break`, `game`).
- **Ekran Okuma, Tıklama & Kamera (`src/mcp/vision_tools.py`):**
  - `capture_screen` & `read_screen`: Aktif pencere başlığı + `scrot`/`spectacle` ve `tesseract` OCR; WhatsApp Web gibi uygulamalar için bölge seçimi (`full`, `right`, `left`, `bottom`) ve son satır önceliği.
  - `click_text`: Ekrandaki yazıyı/başlığı bulup `xdotool` ile tek/çift tıklar (`index` desteği).
  - `capture_camera`: `ffmpeg` ile tek kare webcam görüntüsü.
- **Web Arama & Çeviri (`src/mcp/web_tools.py`):**
  - `search_web_links` (DuckDuckGo / YouTube), `fetch_page_text` ve `read_current_page` (açık tarayıcı sekmesindeki siteyi dil fark etmeksizin alıp çeviri/özetleme).
- **Notlar, Hatırlatıcı & Kalıcı Hafıza (`src/mcp/notes_tools.py`, `src/mcp/memory_tools.py`):**
  - `notes_ops`, `set_reminder` ve `memory_ops` (`remember`, `recall`, `forget`).

#### 4. Siber Güvenlik (Blue Team) Araçları (`src/security/`, `src/mcp/security_tools.py`)
- **Politika & Onay Kalkanı (`guard.py`, `config/policy.json`):** İzinli dizin sınırı ve yıkıcı/root komutlarda açık sesli onay (`confirmed=true`).
- **`url_safety`:** Linkleri açmadan önce yönlendirme zincirini, şifresiz HTTP, Punycode (`xn--`) ve IP risklerini inceler.
- **`file_safety`:** `SHA-256`, çalıştırılabilir izin, çift uzantı, `.desktop` `Exec=` ve isteğe bağlı ClamAV taraması yapar.
- **`network_quarantine`:** Onayla tüm ağ bağlantılarını 1 saniyede keser (`nmcli networking off`) veya geri açar.
- **Proaktif USB Gözlemcisi (`usb_guard.py`):** Yeni USB aygıtı takıldığında anında masaüstü bildirimi ve sesli uyarı verir.

---

### Kurulum ve Kullanım

```bash
sudo apt install pipewire-bin libopus0 wmctrl xdotool scrot tesseract-ocr tesseract-ocr-tur libnotify-bin playerctl mpv poppler-utils lm-sensors
pip install -r requirements.txt
# İsteğe bağlı sesle uyandırma (-w) için:
python3 -m pip install --user vosk
```

Herhangi bir dizinden çalıştırma:
```bash
zilli          # Göz penceresi açık, Enter / tıklama ile uyandırma
zilli -w       # Göz penceresi açık + "zilli" sesli uyandırma
zilli -x       # Göz penceresi kapalı
zilli -x -w    # Göz penceresi kapalı + "zilli" sesli uyandırma
zilli-wake     # Çalışan Zhilly'yi dışarıdan uyandırır (KDE Super+Z kısayolu için)
```
