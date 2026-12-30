<div align="center">
  <img src="assets/zhilly-banner.png" alt="Zhilly Assistant — XiaoZhi AI Linux Voice Desktop Assistant" width="720" />
  <h1>Zhilly PC</h1>
  <p><strong>XiaoZhi AI Powered Linux Voice Desktop Assistant &amp; Blue Team Companion</strong></p>
  <p><strong>🔑 Zero API Keys Required • 💾 ~912 KB Disk Footprint • 🧠 ~47–160 MB Max RAM</strong></p>
  <p><em>Linux Voice Desktop Assistant • XiaoZhi AI • Opus Audio • MCP Automation • Offline Wake Word</em></p>
  <p>
    <img src="https://komarev.com/ghpvc/?username=sacriphanius-Zhilly-PC&label=Total%20Visitors&color=0e75b6&style=flat-square" alt="Total Visitors" />
  </p>
  <p>
    <a href="#english">English</a> •
    <a href="#türkçe">Türkçe</a>
  </p>
</div>

> [!IMPORTANT]
> **🔒 Privacy & Local-First Architecture / Gizlilik ve Yerel Mimari:**
> - **No API Key Needed:** Works completely free without any external OpenAI/Gemini/Claude API keys.
> - **Ultra-Lightweight:** Takes only **~912 KB** on disk and uses at most **~47–160 MB RAM** (core ~47.4 MB; ~120–160 MB with PyQt5 Visor & offline Vosk wake word).
> - **Local MCP Security:** All computer, file, and system access runs strictly through **local MCP tools on your own filesystem**, NOT from the remote server — preventing personal data leaks. The only data exchanged with the XiaoZhi server is the **text/voice conversation messages** themselves.
>
> * **API Anahtarı Gerektirmez:** Hiçbir harici API anahtarı olmadan tamamen ücretsiz çalışır.
> * **Ultra Hafif:** Diskte yalnızca **~912 KB** yer kaplar ve maksimum **~47–160 MB RAM** harcar (çekirdek ~47.4 MB; PyQt5 vizör + çevrimdışı Vosk açıkken ~120–160 MB).
> * **Yerel MCP Güvenliği:** Bilgisayara ve dosyalara erişim sunucudan değil, doğrudan **sizin dosya sisteminizde çalışan yerel MCP'ler** üzerinden gerçekleşir — kişisel veri sızıntısını önler. Sunucuya gidip gelen tek şey yalnızca **konuşmalarda oluşan mesajlardır**.

---

> **🌐 Multi-Language Note / Çoklu Dil Notu:**
> This repository version is configured with an English/Turkish interface, but you can easily use Zhilly in **many different languages** (English, Turkish, Spanish, German, French, Japanese, Arabic, etc.) with a simple language/voice setting on the **XiaoZhi AI Console** (`xiaozhi.me`).
>
> *Bu repo sürümü İngilizce/Türkçe arayüzle sunulmaktadır; ancak **XiaoZhi AI Console** üzerinden basit bir dil/ses ayarı yaparak Zhilly'yi **birçok farklı dilde** kullanabilirsiniz.*

<a name="english"></a>
## English

**Zhilly PC** is a lightweight, open-source voice desktop assistant that connects your Linux computer to **XiaoZhi AI** servers. It combines natural voice conversation with **MCP (Model Context Protocol)** desktop automation, screen OCR & clicking, document reading, and Blue Team security tools.

### Full Capability Matrix (107 MCP Tools & System Controls)

| Category | Capabilities | Tools / Controls |
| :--- | :--- | :--- |
| **System & Files** | CPU/RAM/disk status, process & temp monitor, kill frozen apps, shell & background jobs, file/dir access, PDF/Markdown search & summary, **SQLite FTS5 local knowledge base, file/media/PDF converter, custom multi-step voice scenes, live Vosk meeting notes, weather+RSS morning briefing**, git status/log/diff, Bluetooth, USB plug-in alert, Docker containers, local ports & systemd user services, USB serial (ESP32/Arduino), standby sleep, **MCP tool profiles (`-p`) & timeouts** | `system_info`, `process_tools`, `run_shell`, `job_status`, `file_ops`, `find_docs`, `read_document`, `knowledge_ops`, `convert_ops`, `custom_scene`, `meeting_notes`, `briefing_ops`, `set_tool_profile`, `git_ops`, `bluetooth_ops`, `docker_ops`, `port_service_ops`, `serial_bridge`, `enter_sleep`, `watch_usb_devices` |
| **HackRF & Passive RF** | Band-profiled spectrum sweep (`ism433`, `ism868`, `lora`, `fm`, `airband`, `adsb`, `wifi24`, `wifi5`), RF baseline save/anomaly alert, PNG spectrum plot, 433/868 MHz sensor & TPMS decoder (`rtl_433`), 1090 MHz ADS-B aircraft radar, passive IQ capture, FM/AM airband listening | `sdr_scan`, `hackrf_decode_433`, `hackrf_adsb`, `hackrf_iq_capture`, `hackrf_listen` |
| **Desktop & Audio** | App/URL launch, window list/focus/move/close, typing/keys/scroll, KDE brightness/desktops/Wi-Fi, screen lock, **smart clipboard history**, notifications, scene modes, Pomodoro Focus Mode + DND, volume/media, ambient audio, YouTube MP3/MP4 download, ShazamIO song ID, system audio listener | `window_app`, `kde_control`, `power_session`, `clipboard_ops`, `notify_user`, `run_scene`, `focus_timer`, `audio_media`, `media_stream`, `ambient_audio`, `media_download`, `identify_song`, `listen_system_audio` |
| **Screen, Camera, Phone & QR** | Full/window OCR, region-filtered OCR, drag-to-select region OCR, save PNG screenshot to Desktop, click text on screen, drag mouse, screen+audio recording, **USB & RTSP/IP camera capture (2s warmup + multi-pass Otsu OCR) + camera list, Android ADB screen OCR & full phone control, instant on-screen QR share (vCard/Wi-Fi/social) & QR reader/generator**, EXIF inspection & stripping | `capture_screen`, `read_screen`, `read_screen_region`, `take_screenshot`, `click_text`, `drag_mouse`, `screen_record`, `list_cameras`, `capture_camera`, `read_image_ocr`, `read_phone_screen`, `phone_control`, `qr_ops`, `qr_share`, `read_exif`, `strip_exif` |
| **Krita & Video Studio** | AI edge-sketch drawing, smooth coordinate curves, layered landscape composition (`draw_scene`), web reference sketch (`draw_from_prompt`), **Krita Bridge full studio (workflow presets, brush/color/preset, layer manager, direct `QPainter` drawing without hijacking mouse, reference image & palette extraction, posterize SVG, filters, resize, animation)**, CLI format conversion, bridge-first shortcuts; FFmpeg silence removal, trim/speed/9:16 Shorts/audio enhance/blur/watermark/thumbnail/GIF/subtitles, merge, **anti-hallucination Whisper `.srt`** | `draw_sketch`, `draw_path`, `draw_scene`, `draw_from_prompt`, `krita_studio`, `krita_draw`, `krita_workflow`, `krita_convert`, `krita_shortcut`, `video_remove_silence`, `video_edit`, `video_merge`, `video_subtitle` |
| **Cyber Security (Blue Team & LAN)** | LAN device inventory, trusted baseline & unknown device alert, local port audit, ARP spoofing/MITM check, DNS/DHCP check, Wi-Fi weak encryption & Evil Twin scan, router UPnP/Telnet check, internet/DNS speed health; anti-phishing URL check, file SHA-256/ClamAV, 1-sec network quarantine, PCAP summary, CVE lookup, binary strings, mic/cam privacy check, open sockets, startup persistence, Base64/Hex/JWT decode | `lan_inventory`, `lan_baseline`, `lan_port_audit`, `arp_spoof_check`, `dns_dhcp_check`, `wifi_audit`, `router_audit`, `net_health`, `url_safety`, `file_safety`, `network_quarantine`, `pcap_summary`, `cve_lookup`, `binary_strings_audit`, `privacy_check`, `net_audit`, `persistence_audit`, `decode_helper` |
| **Zhilly Mesh & Network Mode** | On-demand UDP `47777` discovery, HMAC-SHA256 TCP `47778` P2P channel, custom node name & live wake word, TTS/notification messaging, clipboard & file push/pull (25 MB), full remote MCP execution, Mesh-wide security alerts; **Browser Network Mode PWA** (4-digit PIN, **QR auto-login on visor toast & terminal, WebSocket keepalive + auto-reconnect, quick-action buttons, mobile photo upload to OCR/Krita**, auto HTTPS, Push-to-Talk & continuous mic/speaker over LAN) | `mesh_peers`, `mesh_config`, `mesh_say`, `mesh_send`, `mesh_pull`, `mesh_exec`, `mesh_ask`, `mesh_security_alert`, `network_mode` |
| **Web, Wellbeing & Gaming** | DuckDuckGo/YouTube search, web page & active browser tab reader, live FX/crypto rates, persistent notes, timed reminders, **long-term memory with auto session hint & Turkish-tolerant recall**, multi-step personal routines, **local mood/schema journal, visor breathing & 5-4-3-2-1 grounding, trusted psychology/CBT source research**, DualShock 2 / PCSX2 game mode & combo macros, **in-game HUD overlay** | `search_web_links`, `fetch_page_text`, `read_current_page`, `rate_lookup`, `notes_ops`, `set_reminder`, `memory_ops`, `routine_ops`, `mood_journal`, `grounding_mode`, `wellbeing_research`, `game_mode`, `game_profile`, `game_input`, `hud_overlay` |
| **UI, Quiet Mode & CLI** | 10 live eye themes (`cyber`, `jarvis`, `kitt`, `matrix`, `anime`, `netrunner`, `hal`, `pipboy`, `stealth`, `classic`), cursor eye tracking, emotion eye shapes, petting easter egg, visor size presets, Focus Mode bar, cyberpunk Toast alerts, embedded Quiet Terminal, 2-line Quiet HUD (copy & paging), Settings dialog, TR/EN installer, diagnostics & updater | `set_eye_theme`, `set_emotion`, `quiet_mode`, `app_update`, `zilli --doctor`, `zilli-wake`, `zilli-service`, `zilli-update`, `./install.sh --en` |

### Why Zhilly PC?
- **Powered by XiaoZhi AI:** Uses XiaoZhi's cloud ASR, LLM (e.g., Qwen 3.6, DeepSeek V4), and TTS pipeline while keeping the Linux client lightweight (~40–160 MB RAM).
- **Transparent Neon Cyber-Visor & Classic Eyes:** Defaults to a translucent `PyQt5` HUD visor (`src/ui/cyber_visor.py`) with zero black background and a **live audio-reactive speech spectrum**, while keeping the animated ESP32 firmware eyes (`-t classic`) and emotion sync (`happy`, `sad`, `angry`, `confused`, `cry`, `shocked`, `winking`, `sleep`).
- **Alive Idle Companion:** Plays 3 subtle synthesized robot sounds every 10 minutes in `STANDBY` with a quick eye peek (`-q` or right-click menu to mute).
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

#### 2. Cyber-Visor & Eye Widget (`src/ui/cyber_visor.py`, `src/ui/eyes_window.py`)
- Runs in an isolated subprocess so UI issues never crash the voice bridge.
- **Two Themes (`-t cyber` / `-t classic`):** Translucent Neon Cyber-Visor with real-time TTS spectrum bars (default) or classic animated firmware eyes.
- **Drag & Remember Position:** Hold and drag anywhere on screen (`~/.config/xiaozhi-cardputer/eyes_pos.json`).
- **Right-Click Context Menu:** *Dinle / Uyut* (Listen/Sleep), *Boşta Sesler: Açık/Kapalı* (Toggle Idle Sounds), *Terminali Gizle / Göster* (Hide/Show Terminal), *Gözleri Gizle* (Hide eyes and continue headless), *Çıkış* (Quit).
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
  - `window_app`: Launch apps/URLs, list/focus/close/maximize/minimize/position windows (`move_window` with `left`/`right`/`center`/`x,y,w,h`, automatically protecting Zhilly's own terminal `WINDOWID`), send commands directly to open KDE Konsole sessions via `qdbus` (`send_to_terminal`), type Turkish-safe text via Klipper + `Ctrl+V` (`type_text`), press keys (`press_key`), and scroll (`scroll_down`, `scroll_up`).
  - `audio_media`, `media_stream`, `ambient_audio` & `media_download`: Volume/mute/playback control, `now_playing` metadata (`playerctl`), background audio & looping ambient sound/radio streaming (`mpv`: `rain`, `fireplace`, `forest`, `lofi`, `cafe`), and background MP3/MP4 downloads (`yt-dlp`).
  - `clipboard_ops`, `kde_control`, `power_session`, `notify_user`, `run_scene` (`work`, `break`, `game`).
  - `game_mode`, `game_profile` & `game_input` (`src/mcp/game_tools.py`): Enter/exit dedicated Gaming Mode (`enter`/`exit`/`status`), built-in DualShock 2 default layout + custom per-game key mappings (`game_profiles.json`), and hold/combo execution (`keydown`/`keyup`).
- **Screen OCR, Clicking & Vision (`src/mcp/vision_tools.py`):**
  - `capture_screen` & `read_screen`: Captures active window title + OCR text (`scrot`/`spectacle` + `tesseract`) with region filtering (`full`, `right`, `left`, `bottom`) and tail-prioritized output for chat apps like WhatsApp Web.
  - `click_text`: Finds text on screen via OCR and clicks/double-clicks it with `xdotool` (supports `index` for 1st/2nd/3rd match).
  - `drag_mouse`, `draw_sketch` & `draw_path`: Drag the mouse between coordinates, extract line-art/edge strokes from any image to sketch it on a canvas (e.g. Krita), or draw custom coordinate paths.
  - `krita_studio`, `krita_convert` & `krita_shortcut` (`src/mcp/krita_tools.py`, `krita_plugin/`): Control Krita via a local Python bridge plugin (new canvas, layers, SVG vector layers from images, export), batch-convert `.kra` files via CLI, and trigger brush/eraser/undo/mirror shortcuts by voice.
  - `screen_record`: One-command screen+audio (`.mp4`) or audio-only (`.mp3`) recording (`start_video`, `start_audio`, `stop`, `status` via `ffmpeg`).
  - `video_edit`, `video_remove_silence`, `video_merge` & `video_subtitle` (`src/mcp/video_tools.py`): Background FFmpeg video studio — auto jump-cut silence removal, 9:16 Shorts conversion, studio audio enhancement, sensitive region blurring, logo watermarks, thumbnails/GIFs, trimming/merging, and `.srt` subtitle generation/burning.
  - `read_exif` & `strip_exif`: Inspect photo EXIF metadata (GPS location, device, timestamp, camera settings), detect & warn about hidden embedded comments/messages, or strip metadata before sharing.
  - `capture_camera`: Single-frame webcam snapshot (`ffmpeg`).
- **Web Search & Page Reader (`src/mcp/web_tools.py`):**
  - `search_web_links`: DuckDuckGo and YouTube (`yt-dlp`) numbered title + URL search.
  - `fetch_page_text`, `read_current_page` & `rate_lookup`: Fetches clean text from any URL, translates/summarizes the active browser tab, and checks live fiat/crypto exchange rates.
- **Notes, Reminders & Persistent Memory (`src/mcp/notes_tools.py`, `src/mcp/memory_tools.py`):**
  - `notes_ops` (`notes.json`), `set_reminder` (timed `notify-send` alerts), and `memory_ops` (`memory.json` for long-term `remember` / `recall` / `forget`).

#### 4. Defensive Cybersecurity (Blue Team) Tools (`src/security/`, `src/mcp/security_tools.py`)
- **Command & Path Guard (`guard.py`, `config/policy.json`):** Restricts file access to allowed directories and blocks destructive/root commands (`rm -rf`, `mkfs`, `dd if=`, `shutdown`, `reboot`, `sudo`) without explicit voice confirmation (`confirmed=true`).
- **`url_safety`:** Inspects redirect chains (up to 5 hops), unencrypted HTTP, Punycode (`xn--`), raw IP hosts, and excessive subdomains before opening links.
- **`file_safety`:** Computes `SHA-256`, checks executable (`+x`) permissions, double extensions, `.desktop` `Exec=` targets, and optional `clamscan`.
- **`network_quarantine`:** Instant network kill-switch (`nmcli networking off`) with `confirmed=true` and `restore` support.
- **`pcap_summary`, `cve_lookup` & `binary_strings_audit`:** Summarize `.pcap`/`.pcapng` IP conversations & DNS queries (`tshark`), query NVD CVE vulnerabilities & CVSS scores, and extract embedded URLs/IPs/suspicious strings from binaries.
- **`privacy_check`, `net_audit`, `decode_helper` & `persistence_audit`:** Check active camera/microphone consumers, audit listening ports & active connections (`ss`), decode Base64/Hex/URL/JWT payloads, and inspect user `crontab`, `autostart`, and `systemd --user` persistence entries.
- **Proactive USB Guard (`usb_guard.py`):** Monitors `lsusb` in the background and triggers a critical desktop notification + chime whenever a new USB device is plugged in.

---

### Step-by-Step Setup & Usage (Linux)

**Step 1 — Quick automated install (recommended):**
```bash
git clone <repo-url> && cd zhilly-pc
./install.sh
```
*(This installs system & Python dependencies, downloads the offline Vosk model, creates `zilli` / `zilli-wake` / `zilli-service`, installs the optional `systemd --user` service & Krita plugin, and adds **Zhilly Asistan** to your application menu.)*

**Step 2 — First run & XiaoZhi AI server pairing:**
1. Start Zhilly:
   ```bash
   python3 src/main.py
   ```
2. Zhilly connects to the XiaoZhi AI server (`https://api.tenclass.net/xiaozhi/ota/`) and prints a **6-digit activation PIN** in your terminal.
3. Open **[https://xiaozhi.me](https://xiaozhi.me)** in your browser, sign in, select your agent (**Agents → Add Device**), and enter the 6-digit PIN. *(Recommended: enable MCP and use `Qwen 3.6` or `DeepSeek V4` for reliable desktop tool calling.)*
4. Once approved, Zhilly saves its persistent identity and token to `~/.config/xiaozhi-cardputer/identity.json` — you won't need to pair again.

**Step 3 — Usage modes:**
```bash
zilli          # Neon Cyber-Visor enabled, wake with Enter / click
zilli -w       # Cyber-Visor + offline "zilli" voice wake word
zilli -t classic  # Use classic animated firmware eyes
zilli -q       # Disable 10-minute idle robot sounds
zilli -x       # Headless mode (no eye widget)
zilli -x -w    # Headless mode + offline "zilli" voice wake word
zilli-wake     # Send SIGUSR1 to wake a running Zhilly instance (bind to Super+Z in KDE)
zilli-service start|stop|status|enable  # Optional systemd --user background service control
```

### Example Voice Commands
*(Zhilly also understands natural everyday phrasing; you don't have to use these exact commands.)*

- **System, Files & Documents:**
  - *"Show system status and CPU/RAM temperatures"* (`system_info`, `process_tools`)
  - *"List files on my Desktop / Create a folder named projects"* (`file_ops`)
  - *"Find PDF files containing 'invoice' and summarize them"* (`find_docs`, `read_document`)
  - *"List Bluetooth devices and connect my headphones"* (`bluetooth_ops`)
  - *"Check git status and recent commits"* (`git_ops`)
  - *"Check for Zhilly updates / Update Zhilly to the latest version"* (`app_update`, or **Right-Click -> Güncelle**)
  - *"Go to sleep / Enter standby"* (`enter_sleep`)

- **Desktop, Windows, Media & Ambient Audio:**
  - *"Open Firefox / Focus VS Code / Minimize all windows"* (`window_app`)
  - *"Increase volume / Mute / Next track / What's playing?"* (`audio_media`)
  - *"Whose song is this? / Listen and find this song on YouTube"* (`identify_song`)
  - *"I want you to listen to something on my computer and explain what it's about"* (`listen_system_audio`)
  - *"Play relaxing rain / lo-fi / fireplace ambient sound"* (`ambient_audio`)
  - *"Download this YouTube video as MP3"* (`media_download`)
  - *"Switch to work mode / game mode / break mode"* (`run_scene`)
  - *"Switch to dark theme / Lock the screen"* (`kde_control`, `power_session`)

- **Screen, Camera, Recording & EXIF:**
  - *"What's on my screen? / Read the right side of the screen"* (`capture_screen`, `read_screen`)
  - *"Take a screenshot and save it to Desktop"* (`take_screenshot`)
  - *"Click on 'Submit' / Scroll down"* (`click_text`, `window_app`)
  - *"Start screen recording / Start audio recording / Stop recording"* (`screen_record`)
  - *"Take a photo with the camera and describe it"* (`capture_camera`)
  - *"Read the EXIF metadata of photo.jpg and warn me if there's any hidden text"* (`read_exif`)
  - *"Strip all EXIF metadata from photo.jpg"* (`strip_exif`)

- **Krita & AI Drawing:**
  - *"Draw a minimalist cyberpunk sketch on screen"* (`draw_sketch`, `draw_path`)
  - *"Open Krita, create a 1920x1080 canvas, add a layer, and draw a portrait"* (`krita_studio`)
  - *"Convert this Krita file to PNG"* (`krita_convert`)
  - *"Press undo / brush / eraser shortcut in Krita"* (`krita_shortcut`)

- **Video Studio (FFmpeg & Whisper):**
  - *"Remove silent parts from video.mp4"* (`video_remove_silence`)
  - *"Trim video.mp4 from 00:10 to 00:45 / Speed it up 1.5x"* (`video_edit`)
  - *"Convert video.mp4 into vertical 9:16 Shorts format"* (`video_edit`)
  - *"Generate Turkish subtitles for video.mp4 and translate them to English"* (`video_subtitle`)
  - *"Burn subtitles into video.mp4 / Extract thumbnail / Create a GIF"* (`video_edit`)
  - *"Merge part1.mp4 and part2.mp4"* (`video_merge`)

- **Web, Exchange Rates & Translation:**
  - *"Search the web for latest Linux kernel news"* (`search_web_links`, `fetch_page_text`)
  - *"Read the page currently open in my browser"* (`read_current_page`)
  - *"How much is 1 USD and 1 EUR in TRY right now?"* (`rate_lookup`)

- **Notes, Reminders & Long-Term Memory:**
  - *"Add 'Buy coffee' to my notes / Read my notes"* (`notes_ops`)
  - *"Remind me to check the server in 20 minutes"* (`set_reminder`)
  - *"Remember that my favorite IDE is VS Code / What do you remember about me?"* (`memory_ops`)

- **Gaming Mode (DualShock 2 / PCSX2):**
  - *"Enter game mode / Activate God of War profile"* (`game_mode`, `game_profile`)
  - *"Press Cross / Circle / R1 / Hold L2 for 2 seconds"* (`game_input`)
  - *"Exit game mode"* (`game_mode`)

- **Blue Team, Privacy & Security Audits:**
  - *"Check if this URL / file is safe"* (`url_safety`, `file_safety`)
  - *"Show suspicious network connections / Isolate this IP"* (`net_audit`, `network_quarantine`)
  - *"Summarize capture.pcap / Look up CVE-2024-XXXX"* (`pcap_summary`, `cve_lookup`)
  - *"Audit strings in binary.bin / Check persistence services / Check privacy exposure"* (`binary_strings_audit`, `persistence_audit`, `privacy_check`)
  - *"Decode this Base64 / Hex string"* (`decode_helper`)
  - *"Who is on my LAN? / Save trusted LAN baseline / Check for new unknown devices"* (`lan_inventory`, `lan_baseline`)
  - *"Audit open ports on 192.168.1.10 / Check ARP spoofing / Check DNS & DHCP"* (`lan_port_audit`, `arp_spoof_check`, `dns_dhcp_check`)
  - *"Scan nearby Wi-Fi for weak encryption or Evil Twin / Audit my router / Why is internet slow?"* (`wifi_audit`, `router_audit`, `net_health`)
  - *"Broadcast a security alert to all Zhilly Mesh devices"* (`mesh_security_alert`)

- **Zhilly Mesh (Multi-Device LAN Control):**
  - *"Scan for other Zhilly devices on the network"* (`mesh_peers`)
  - *"Rename this Zhilly to 'Laptop' / Change wake word to 'Atlas'"* (`mesh_config`)
  - *"Tell Desktop Zhilly: dinner is ready"* (`mesh_say`)
  - *"Send my clipboard / report.pdf to Desktop Zhilly"* (`mesh_send`)
  - *"Pull invoice.pdf from Laptop Zhilly"* (`mesh_pull`)
  - *"Delete temp.log on Laptop Zhilly / Check CPU temperature on Desktop Zhilly"* (`mesh_exec`, `mesh_ask`)

- **Eye & Visor Themes:**
  - *"Switch eye theme to Jarvis / Matrix / KITT / Anime / Stealth / Classic / Cyber"* (`set_eye_theme`)

- **Quiet Mode (Silent 2-Line Top HUD):**
  - *"Enter quiet mode / Read screen in quiet mode / Listen to system audio in quiet mode / Start live translation HUD / Exit quiet mode"* (`quiet_mode`)
  - *"In quiet mode, from now on translate everything you hear on my computer into Turkish / English"* (`quiet_mode`, voice-only; stop with *"stop live translation"*)

- **Screen Region & Personal Routines:**
  - *"Let me select an area on screen and read/translate it"* (`read_screen_region`)
  - *"Save my morning routine: open Firefox, check exchange rates, and read my notes / Run my morning routine"* (`routine_ops`)

### Eye & Visor Themes & Cross-Distro Audio
- **7 Live-Switchable Eye Themes:** Switch instantly between **Cyber Visor** (`cyber`), **JARVIS / Arc Reactor** (`jarvis`), **KITT / Synthwave** (`kitt`), **Matrix / Retro CRT** (`matrix`), **Anime / Kawaii Bot** (`anime`), **Stealth / Ghost** (`stealth`), and **Classic Sprite** (`classic`) via **Right-Click -> Tema** or voice (`set_eye_theme`). Your selection is persisted in `~/.config/zhilly-pc/visor_theme.json`.
- **Automatic PipeWire `--raw` Compatibility:** Automatically detects whether your Linux distro's `pw-cat` requires `--raw` (e.g., newer Ubuntu / Kali Linux with PipeWire 1.0.5+/1.2+) or omits it (PipeWire 1.0.0), preventing silent audio issues out of the box.

### Quiet Mode (2-Line Top HUD) & System Audio Listening
- **Quiet Mode (`quiet_mode` / Right-Click -> Sakin Mod):** Mutes speaker TTS playback and displays all replies in a sleek, theme-synced **2-line top-of-screen HUD banner** with automatic pagination (pauses on hover). Includes one-click **Read Screen**, **Listen & Explain**, and **Ask in Quiet Mode...** text input.
- **Song Recognition (`identify_song`):** Checks `playerctl` first, then captures system audio (`@DEFAULT_MONITOR@`) or microphone input and identifies the song via **ShazamIO** (zero API keys) with a direct YouTube search link ready to open in your browser.
- **System Audio Listening (`listen_system_audio`):** Listens directly to your computer's speaker/headphone output (`@DEFAULT_MONITOR@`), transcribes speech via local `faster-whisper` or `vosk` (or identifies music via `shazamio`), and explains the topic or song.
- **Live Translation HUD & Settings Panel:** Say *"in quiet mode, translate everything you hear into Turkish (or English)"* and Zhilly streams your computer's audio in 4-second chunks and prints the translation on the 2-line top HUD (voice-only, no menu entry), run `zilli --doctor` to diagnose dependencies, update with `zilli-update`, install English Vosk via `./install.sh --en`, or open **Right-Click -> Ayarlar & Durum...**.

### Zhilly Mesh (LAN Architecture & Ports)
Multiple Zhilly instances on the same local network can discover each other on demand and exchange messages, clipboard text, files (up to 25 MB), or full remote MCP tool commands:
- **Zero-Polling On-Demand Discovery (UDP `47777`):** Nodes listen passively without periodic background broadcasts. A single UDP broadcast is sent only when you trigger a scan (`mesh_peers` or **Right-Click -> Zhilly Mesh -> Ağdaki Cihazları Tara**).
- **Encrypted / Authenticated P2P Channel (TCP `47778`):** All discovery and TCP payloads are signed with **HMAC-SHA256** using your shared `mesh_key` (`~/.config/zhilly-pc/mesh_node.json`). If port `47778` is busy, an available port is chosen automatically and advertised during discovery.
- **Custom Name & Dynamic Wake Word:** Change the device's network name, wake word (applied live without reloading Vosk), mesh key, or visibility via voice (`mesh_config`) or the **Right-Click -> Zhilly Mesh** menu.
- **Live Visor Indicators:** File transfers display a real-time percentage progress bar (`↑` / `↓`) directly on the Cyber-Visor; thinking and long-running tool calls display a cyan-pink cyberpunk scanner bar with an elapsed timer and a subtle chime after 4 seconds.
- **Firewall:** Allow `47777/udp` and `47778/tcp` on your LAN firewall if enabled (e.g., `sudo ufw allow 47777/udp && sudo ufw allow 47778/tcp`).

### License
This project is licensed under the **GNU General Public License v3.0 (GPLv3)** — see the [LICENSE](LICENSE) file for details.

---

<a name="türkçe"></a>
## Türkçe

**Zhilly PC**, Linux bilgisayarını **XiaoZhi AI** sunucusuna bağlayan hafif ve açık kaynaklı bir sesli masaüstü asistanıdır. Doğal Türkçe sesli sohbeti; **MCP (Model Context Protocol)** tabanlı masaüstü kontrolü, ekran okuma/tıklama, doküman özetleme ve **Blue Team (savunma)** araçlarıyla birleştirir.

### Tüm Yetenekler Tablosu (107 MCP Aracı ve Sistem Kontrolleri)

| Kategori | Yetenekler | Araçlar / Kontroller |
| :--- | :--- | :--- |
| **Sistem ve Dosyalar** | CPU/RAM/disk durumu, süreç ve sıcaklık izleme, donan uygulama kapatma, kabuk ve arka plan işleri, dosya/klasör erişimi, PDF/Markdown arama ve özetleme, **SQLite FTS5 yerel bilgi tabanı, dosya/medya/PDF dönüştürücü, özel çok adımlı sesli sahneler, canlı Vosk toplantı notu, hava durumu+RSS sabah brifingi**, Git durumu/log/diff, Bluetooth, USB takılma uyarısı, Docker konteynerları, yerel port/systemd servis yönetimi, USB seri port (ESP32/Arduino), uyku modu, **MCP araç profilleri (`-p`) ve zaman aşımı koruması** | `system_info`, `process_tools`, `run_shell`, `job_status`, `file_ops`, `find_docs`, `read_document`, `knowledge_ops`, `convert_ops`, `custom_scene`, `meeting_notes`, `briefing_ops`, `set_tool_profile`, `git_ops`, `bluetooth_ops`, `docker_ops`, `port_service_ops`, `serial_bridge`, `enter_sleep`, `watch_usb_devices` |
| **HackRF ve Pasif RF** | Hazır bant profilli spektrum tarama (`ism433`, `ism868`, `lora`, `fm`, `airband`, `adsb`, `wifi24`, `wifi5`), RF baseline ve anomali uyarısı, PNG spektrum grafiği, 433/868 MHz sensör ve TPMS çözücü (`rtl_433`), 1090 MHz ADS-B uçak radarı, pasif IQ kaydı, FM/AM hava bandı dinleme | `sdr_scan`, `hackrf_decode_433`, `hackrf_adsb`, `hackrf_iq_capture`, `hackrf_listen` |
| **Masaüstü ve Ses** | Uygulama/URL açma, pencere listeleme/odaklama/taşıma/kapatma, yazı/tuş/kaydırma, KDE parlaklık/masaüstü/Wi-Fi, ekran kilitleme, **akıllı pano geçmişi**, bildirim, sahne modları, Pomodoro Odak Modu + DND, ses/medya, ortam sesleri, YouTube MP3/MP4 indirme, ShazamIO şarkı tanıma, bilgisayar sesi dinleme | `window_app`, `kde_control`, `power_session`, `clipboard_ops`, `notify_user`, `run_scene`, `focus_timer`, `audio_media`, `media_stream`, `ambient_audio`, `media_download`, `identify_song`, `listen_system_audio` |
| **Ekran, Kamera, Telefon ve QR** | Tam/pencere OCR, bölge filtreli OCR, fareyle bölge seçip OCR, Masaüstüne PNG ekran görüntüsü kaydetme, ekrandaki yazıya tıklama, fare sürükleme, ekran+ses kaydı, **USB ve RTSP/IP harici kamera görüntüsü (2 sn bekleme + çok aşamalı Otsu OCR) + kamera listeleme, Android ADB telefon ekranı okuma ve tam telefon kontrolü, ekranda anlık QR paylaşım (kartvizit/Wi-Fi/sosyal medya) & QR okuyucu/üretici**, EXIF okuma ve temizleme | `capture_screen`, `read_screen`, `read_screen_region`, `take_screenshot`, `click_text`, `drag_mouse`, `screen_record`, `list_cameras`, `capture_camera`, `read_image_ocr`, `read_phone_screen`, `phone_control`, `qr_ops`, `qr_share`, `read_exif`, `strip_exif` |
| **Krita ve Video Stüdyosu** | Yapay zeka eskiz çizimi, yumuşak eğri çizimi, katmanlı manzara kompozisyonu (`draw_scene`), internetten referans eskiz (`draw_from_prompt`), **Krita Bridge tam stüdyo (hazır iş akışı şablonları, fırça/renk/preset, katman yönetimi, fareyi ele geçirmeden `QPainter` ile doğrudan çizim, referans görsel & palet çıkarma, renkli SVG posterize, filtreler, yeniden boyutlandırma, animasyon)**, CLI format dönüşümü, odaksız kısayollar; FFmpeg sessizlik kesme, kırpma/hız/9:16 Shorts/stüdyo ses/bulanıklaştırma/filigran/thumbnail/GIF/altyazı gömme, birleştirme, **halüsinasyon önleyici Whisper `.srt`** | `draw_sketch`, `draw_path`, `draw_scene`, `draw_from_prompt`, `krita_studio`, `krita_draw`, `krita_workflow`, `krita_convert`, `krita_shortcut`, `video_remove_silence`, `video_edit`, `video_merge`, `video_subtitle` |
| **Siber Güvenlik (Mavi Takım & Ağ)** | LAN cihaz envanteri, güvenilir liste ve yabancı cihaz alarmı, yerel port tarama, ARP spoofing/MITM kontrolü, DNS/DHCP kontrolü, Wi-Fi zayıf şifre ve Evil Twin taraması, router UPnP/Telnet denetimi, internet/DNS hız teşhisi; anti-phishing URL analizi, dosya SHA-256/ClamAV, 1 sn ağ karantinası, PCAP özeti, CVE sorgu, binary string analizi, kamera/mikrofon gizlilik kontrolü, açık port/bağlantı, başlangıç servisleri, Base64/Hex/JWT çözme | `lan_inventory`, `lan_baseline`, `lan_port_audit`, `arp_spoof_check`, `dns_dhcp_check`, `wifi_audit`, `router_audit`, `net_health`, `url_safety`, `file_safety`, `network_quarantine`, `pcap_summary`, `cve_lookup`, `binary_strings_audit`, `privacy_check`, `net_audit`, `persistence_audit`, `decode_helper` |
| **Zhilly Mesh ve Ağ Modu** | İsteğe bağlı UDP `47777` keşfi, HMAC-SHA256 TCP `47778` P2P kanal, özel cihaz adı ve anlık uyandırma kelimesi, sesli/bildirim mesajı, pano ve 25 MB dosya gönderme/çekme, uzak cihazda tam MCP çalıştırma, Mesh güvenlik uyarısı; **Tarayıcı Ağ Modu PWA** (4 haneli PIN, **Vizör bildiriminde & terminalde QR ile otomatik giriş, WebSocket keepalive + otomatik yeniden bağlanma, hızlı aksiyon butonları, telefondan OCR/Krita'ya fotoğraf gönderme**, otomatik HTTPS, Bas-Konuş ve sürekli mikrofon) | `mesh_peers`, `mesh_config`, `mesh_say`, `mesh_send`, `mesh_pull`, `mesh_exec`, `mesh_ask`, `mesh_security_alert`, `network_mode` |
| **Web, Rehberlik ve Oyun** | DuckDuckGo/YouTube arama, web sayfası ve aktif sekme okuma, anlık döviz/kripto kurları, kalıcı notlar, hatırlatıcılar, **oturum başı otomatik hafıza ipucu ve ek toleranslı kalıcı hafıza**, çok adımlı kişisel rutinler, **yerel duygu/şema günlüğü, vizörde nefes egzersizi ve 5-4-3-2-1 topraklama, güvenilir psikoloji/BDT kaynak taraması**, DualShock 2 / PCSX2 oyun modu ve kombo makrolar, **oyun içi HUD katmanı** | `search_web_links`, `fetch_page_text`, `read_current_page`, `rate_lookup`, `notes_ops`, `set_reminder`, `memory_ops`, `routine_ops`, `mood_journal`, `grounding_mode`, `wellbeing_research`, `game_mode`, `game_profile`, `game_input`, `hud_overlay` |
| **Arayüz, Sakin Mod ve CLI** | 10 canlı göz teması (`cyber`, `jarvis`, `kitt`, `matrix`, `anime`, `netrunner`, `hal`, `pipboy`, `stealth`, `classic`), fare takibi, duyguya özel göz şekilleri, okşama tepkisi, boyut seçimi, Odak Modu çubuğu, Toast bildirimleri, gömülü Sakin Mod terminali, 2 satırlık HUD (kopyala & sayfa okları), Ayarlar paneli, TR/EN kurulum, sistem tanı ve güncelleyici | `set_eye_theme`, `set_emotion`, `quiet_mode`, `app_update`, `zilli --doctor`, `zilli-wake`, `zilli-service`, `zilli-update`, `./install.sh --en` |

### Neden Zhilly PC?
- **XiaoZhi AI Gücü:** ASR, LLM (Qwen 3.6, DeepSeek V4 vb.) ve TTS yükünü XiaoZhi sunucusunda bırakır; istemci yalnızca ~40–160 MB RAM tüketir.
- **Şeffaf Neon Cyber-Vizör & Klasik Gözler:** Varsayılan olarak siyah arka plansız, gerçek **sese duyarlı konuşma spektrumlu** şeffaf `PyQt5` Cyber-Vizör (`src/ui/cyber_visor.py`) ile açılır; istenirse `-t classic` ile ESP32 firmware'inden çıkarılan klasik animasyonlu gözler de kullanılabilir.
- **Canlı Bekleme Tepkileri:** `STANDBY` modunda 10 dakikada bir 3 farklı yumuşak dijital robot sesi ve kısa göz kırpma tepkisi verir (`-q` veya sağ-tık menüsü ile kapatılabilir).
- **Tembel Bağlantı (Uyku Modu):** `STANDBY` durumunda sunucuya bağlı kalmaz; uyandırıldığında bağlanır.
- **Oyun & İş Sırasında Kesintisiz Yardım:** Oyunu alta almadan takıldığınız bölümü sorabilirsiniz; Zhilly webde rehber arar, sayfayı okur ve çözümü sesli olarak anlatır.

---

### Tüm Özellikler

#### 1. Kimlik, OTA Eşleştirme ve Ses Hattı
- **OTA + Terminal PIN (`src/ota_auth.py`):** `~/.config/xiaozhi-cardputer/identity.json` altında kalıcı kimlik üretir, 6 haneli aktivasyon PIN'ini terminale basar ve WebSocket bilgilerini kaydeder.
- **PipeWire + `libopus` (`src/audio/pipewire_io.py`, `src/audio/opus_codec.py`):** `16000 Hz` mikrofon yakalama, `24000 Hz` TTS oynatma, 60 ms Opus çerçeveleri, barge-in ve uyandırma anında kısa sesli geri bildirim (`play_wake_chime`).
- **Uyandırma Seçenekleri:** Terminalde `Enter`, göz penceresine sol tıklama, `-w` ile çevrimdışı Vosk tabanlı **`"zilli"`** sesli uyandırma veya `zilli-wake` (`SIGUSR1` global kısayolu).
- **Veda & Uyku:** *"Görüşürüz"*, *"Hoşça kal"* veya *"Uykuya geç"* dendiğinde veda cümlesi bitene kadar bekler (`sleep_after_tts`) ve `STANDBY` moduna döner.

#### 2. Cyber-Vizör & Göz Penceresi (`src/ui/cyber_visor.py`, `src/ui/eyes_window.py`)
- Ana ses sürecinden bağımsız çalışır; sürüklenebilir ve son konumu (`eyes_pos.json`) hatırlar.
- **İki Tema (`-t cyber` / `-t classic`):** Konuşma şiddetine duyarlı spektrumlu şeffaf Neon Cyber-Vizör (varsayılan) veya klasik animasyonlu firmware gözleri.
- **Sağ-Tık Menüsü:** **Dinle / Uyut**, **Boşta Sesler: Açık/Kapalı**, **Terminali Gizle / Göster**, **Gözleri Gizle** (penceresiz devam et) ve **Çıkış**.

#### 3. MCP Masaüstü, Web, Doküman & Verimlilik Araçları
- **Sistem, Doküman & Süreçler (`src/mcp/system_tools.py`, `src/mcp/job_manager.py`):**
  - `system_info`, `file_ops`, `read_document` (PDF sayfa aralığı + metin/kod), `find_docs`, `process_tools` (`top`, `temps`, `kill`), `bluetooth_ops`, `git_ops` (`status`, `log`, `diff`), `run_shell` ve `job_status` (arka plan işi/indirme bittiğinde otomatik masaüstü bildirimi + sesli uyarı).
- **Pencere, Terminal & Medya (`src/mcp/desktop_tools.py`):**
  - `window_app`: Uygulama/URL açma, pencere listeleme/odaklama/kapatma/büyütme/küçültme/konumlandırma (`move_window` ile `left`/`right`/`center`/`x,y,w,h`, kendi terminalini `WINDOWID` ile korur), açık Konsole'a `qdbus` ile komut yazma (`send_to_terminal`), Klipper + `Ctrl+V` ile Türkçe karakter destekli yazı yazma (`type_text`), tuş basma (`press_key`), kaydırma (`scroll_down`, `scroll_up`).
  - `audio_media` (`now_playing` dahil), `media_stream` (`mpv`), `ambient_audio` (`rain`, `fireplace`, `forest`, `lofi`, `cafe` veya radyo URL), `media_download` (`yt-dlp`), `clipboard_ops`, `kde_control`, `power_session`, `notify_user`, `run_scene` (`work`, `break`, `game`).
  - `game_mode`, `game_profile` & `game_input` (`src/mcp/game_tools.py`): Oyun moduna girip çıkma (`enter`/`exit`/`status`), varsayılan DualShock 2 tuş düzeni + oyunlara özel öğretilebilir tuş profilleri (`game_profiles.json`) ve basılı tutma/kombo dizisi yürütme.
- **Ekran Okuma, Tıklama & Kamera (`src/mcp/vision_tools.py`):**
  - `capture_screen` & `read_screen`: Aktif pencere başlığı + `scrot`/`spectacle` ve `tesseract` OCR; WhatsApp Web gibi uygulamalar için bölge seçimi (`full`, `right`, `left`, `bottom`) ve son satır önceliği.
  - `click_text`: Ekrandaki yazıyı/başlığı bulup `xdotool` ile tek/çift tıklar (`index` desteği).
  - `drag_mouse`, `draw_sketch` & `draw_path`: Fare sürükleme, verilen görselin kenar/çizgi hatlarını çıkarıp Krita gibi bir tuvalde eskiz çizme veya koordinat yollarıyla şekil çizme.
  - `krita_studio`, `krita_convert` & `krita_shortcut` (`src/mcp/krita_tools.py`, `krita_plugin/`): Krita Python köprü eklentisiyle yeni tuval açma, katman ekleme, görselden SVG vektör katmanı oluşturma, dışa aktarma, CLI ile `.kra` dönüştürme ve fırça/silgi/geri al/ayna kısayollarını sesle yönetme.
  - `screen_record`: Tek komutla ekran+ses (`.mp4`) veya yalnızca ses (`.mp3`) kaydı başlatma, durdurma ve durum sorgulama (`ffmpeg`).
  - `video_edit`, `video_remove_silence`, `video_merge` & `video_subtitle` (`src/mcp/video_tools.py`): Arka planda FFmpeg video kurgu stüdyosu — otomatik sessizlik kesme (jump-cut), 9:16 Shorts dönüşümü, stüdyo ses temizleme, hassas bölge bulanıklaştırma, logo filigran, kapak karesi/GIF, kesme/birleştirme ve `.srt` altyazı üretme/gömme.
  - `read_exif` & `strip_exif`: Fotoğrafın EXIF bilgilerini (GPS konum, cihaz, tarih/saat, çekim ayarları) okur, gömülü gizli metin/mesaj varsa uyarır ve paylaşmadan önce metadata temizler.
  - `capture_camera`: `ffmpeg` ile tek kare webcam görüntüsü.
- **Web Arama & Çeviri (`src/mcp/web_tools.py`):**
  - `search_web_links` (DuckDuckGo / YouTube), `fetch_page_text`, `read_current_page` (açık tarayıcı sekmesindeki siteyi dil fark etmeksizin alıp çeviri/özetleme) ve `rate_lookup` (anlık döviz & kripto kur çevirisi).
- **Notlar, Hatırlatıcı & Kalıcı Hafıza (`src/mcp/notes_tools.py`, `src/mcp/memory_tools.py`):**
  - `notes_ops`, `set_reminder` ve `memory_ops` (`remember`, `recall`, `forget`).

#### 4. Siber Güvenlik (Blue Team) Araçları (`src/security/`, `src/mcp/security_tools.py`)
- **Politika & Onay Kalkanı (`guard.py`, `config/policy.json`):** İzinli dizin sınırı ve yıkıcı/root komutlarda açık sesli onay (`confirmed=true`).
- **`url_safety`:** Linkleri açmadan önce yönlendirme zincirini, şifresiz HTTP, Punycode (`xn--`) ve IP risklerini inceler.
- **`file_safety`:** `SHA-256`, çalıştırılabilir izin, çift uzantı, `.desktop` `Exec=` ve isteğe bağlı ClamAV taraması yapar.
- **`network_quarantine`:** Onayla tüm ağ bağlantılarını 1 saniyede keser (`nmcli networking off`) veya geri açar.
- **`pcap_summary`, `cve_lookup` & `binary_strings_audit`:** `.pcap`/`.pcapng` dosyalarındaki IP konuşmalarını ve DNS sorgularını (`tshark`) özetler, NVD üzerinden CVE/CVSS sorgular ve ikili dosyalardaki gömülü URL/IP/şüpheli string'leri çıkarır.
- **`privacy_check`, `net_audit`, `decode_helper` & `persistence_audit`:** Kamera/mikrofonu kullanan uygulamaları, dinleyen portları ve dış bağlantıları (`ss`), Base64/Hex/URL/JWT çözümlerini ve `crontab`/`autostart`/`systemd --user` kalıcılık öğelerini denetler.
- **Proaktif USB Gözlemcisi (`usb_guard.py`):** Yeni USB aygıtı takıldığında anında masaüstü bildirimi ve sesli uyarı verir.

---

### Adım Adım Kurulum ve Kullanım

**1. Adım — Tek komutla otomatik kurulum (önerilen):**
```bash
git clone <repo-url> && cd zhilly-pc
./install.sh
```
*(Sistem ve Python bağımlılıklarını kurar, çevrimdışı Vosk modelini indirir, `zilli` / `zilli-wake` / `zilli-service` komutlarını, isteğe bağlı `systemd --user` servisini, Krita eklentisini ve uygulama menüsüne **Zhilly Asistan** kısayolunu ekler.)*

**2. Adım — İlk çalıştırma ve XiaoZhi AI sunucu eşleştirmesi:**
1. Zhilly'yi başlatın:
   ```bash
   python3 src/main.py
   ```
2. Zhilly, XiaoZhi AI sunucusuna (`https://api.tenclass.net/xiaozhi/ota/`) bağlanır ve terminalde **6 haneli aktivasyon PIN kodunu** gösterir.
3. Tarayıcıdan **[https://xiaozhi.me](https://xiaozhi.me)** adresine gidin, giriş yapın, ajanınızı seçip **Add Device** bölümüne terminaldeki 6 haneli PIN kodunu girin. *(Öneri: Masaüstü araçlarının en kararlı çalışması için konsolda MCP'yi aktif edip `Qwen 3.6` veya `DeepSeek V4` seçin.)*
4. Onaylandığında kimlik ve token `~/.config/xiaozhi-cardputer/identity.json` dosyasına kalıcı olarak kaydedilir; sonraki açılışlarda tekrar PIN gerekmez.

**3. Adım — Çalıştırma seçenekleri:**
```bash
zilli          # Neon Cyber-Vizör açık, Enter / tıklama ile uyandırma
zilli -w       # Cyber-Vizör + "zilli" sesli uyandırma
zilli -t classic  # Klasik animasyonlu firmware gözlerini kullan
zilli -q       # Boşta 10 dakikada bir çıkan robot seslerini kapat
zilli -x       # Göz penceresi kapalı
zilli -x -w    # Göz penceresi kapalı + "zilli" sesli uyandırma
zilli-wake     # Çalışan Zhilly'yi dışarıdan uyandırır (KDE Super+Z kısayolu için)
zilli-service start|stop|status|enable  # İsteğe bağlı systemd --user arka plan servisi kontrolü
```

### Örnek Sesli Komutlar
*(Günlük konuşma şeklinize göre de emirlerinizi alır; bu komutları birebir kullanmak şart değildir.)*

- **Sistem, Dosyalar ve Belgeler:**
  - *"Sistem durumunu ve işlemci/RAM sıcaklıklarını göster"* (`system_info`, `process_tools`)
  - *"Masaüstündeki dosyaları listele / 'projeler' adında klasör aç"* (`file_ops`)
  - *"İçinde 'fatura' geçen PDF dosyalarını bul ve özetle"* (`find_docs`, `read_document`)
  - *"Bluetooth cihazlarını listele ve kulaklığıma bağlan"* (`bluetooth_ops`)
  - *"Git durumunu ve son commit'leri kontrol et"* (`git_ops`)
  - *"Güncelleme var mı kontrol et / Zhilly'yi son sürüme güncelle"* (`app_update`, veya **Sağ Tık -> Güncelle**)
  - *"Beklemeye geç / Uyku moduna al"* (`enter_sleep`)

- **Masaüstü, Pencereler, Medya ve Ortam Sesleri:**
  - *"Firefox'u aç / VS Code'u öne getir / Tüm pencereleri küçült"* (`window_app`)
  - *"Sesi artır / Sesi kapat / Sonraki şarkıya geç / Şu an ne çalıyor?"* (`audio_media`)
  - *"Bu şarkı kimin? / Şarkıyı dinle ve YouTube'da ara"* (`identify_song`)
  - *"Sana bilgisayardan bir şey dinletmek istiyorum, dinle ve konusunu anlat"* (`listen_system_audio`)
  - *"Rahatlatıcı yağmur / lo-fi / şömine ortam sesi aç"* (`ambient_audio`)
  - *"Bu YouTube videosunu MP3 olarak indir"* (`media_download`)
  - *"Çalışma moduna / Oyun moduna / Mola moduna geç"* (`run_scene`)
  - *"Karanlık temaya geç / Ekranı kilitle"* (`kde_control`, `power_session`)

- **Ekran, Kamera, Kayıt ve EXIF:**
  - *"Ekranda ne var? / Ekranın sağ tarafını oku"* (`capture_screen`, `read_screen`)
  - *"Ekran görüntüsü al ve Masaüstüne kaydet"* (`take_screenshot`)
  - *"'Gönder' butonuna tıkla / Sayfayı aşağı kaydır"* (`click_text`, `window_app`)
  - *"Ekran kaydı başlat / Ses kaydı başlat / Kaydı durdur"* (`screen_record`)
  - *"Kameradan fotoğraf çek ve ne gördüğünü anlat"* (`capture_camera`)
  - *"foto.jpg dosyasının EXIF bilgilerini oku, içinde gizli metin varsa beni uyar"* (`read_exif`)
  - *"foto.jpg dosyasının tüm EXIF verilerini temizle"* (`strip_exif`)

- **Krita ve Yapay Zeka Çizimi:**
  - *"Ekrana minimalist bir cyberpunk eskiz çiz"* (`draw_sketch`, `draw_path`)
  - *"Krita'yı aç, 1920x1080 tuval oluştur, yeni katman ekle ve bir portre çiz"* (`krita_studio`)
  - *"Bu Krita dosyasını PNG'ye dönüştür"* (`krita_convert`)
  - *"Krita'da geri al / fırça / silgi kısayoluna bas"* (`krita_shortcut`)

- **Video Stüdyosu (FFmpeg ve Whisper):**
  - *"video.mp4 içindeki sessiz kısımları kesip temizle"* (`video_remove_silence`)
  - *"video.mp4 dosyasını 00:10 ile 00:45 arasından kırp / 1.5x hızlandır"* (`video_edit`)
  - *"video.mp4 dosyasını dikey 9:16 Shorts formatına çevir"* (`video_edit`)
  - *"video.mp4 için Türkçe altyazı üret ve İngilizceye çevir"* (`video_subtitle`)
  - *"Altyazıyı videoya göm / Küçük resim çıkar / GIF yap"* (`video_edit`)
  - *"bolum1.mp4 ve bolum2.mp4 dosyalarını birleştir"* (`video_merge`)

- **Web, Döviz Kuru ve Çeviri:**
  - *"İnternette güncel Linux çekirdeği haberlerini ara"* (`search_web_links`, `fetch_page_text`)
  - *"Tarayıcıda şu an açık olan sayfayı oku"* (`read_current_page`)
  - *"Şu an 1 Dolar ve 1 Euro kaç TL?"* (`rate_lookup`)

- **Notlar, Hatırlatıcılar ve Kalıcı Hafıza:**
  - *"Notlarıma 'Kahve al' ekle / Notlarımı oku"* (`notes_ops`)
  - *"20 dakika sonra sunucuyu kontrol etmemi hatırlat"* (`set_reminder`)
  - *"Favori editörümün VS Code olduğunu hatırla / Hakkımda neler hatırlıyorsun?"* (`memory_ops`)

- **Oyun Modu (DualShock 2 / PCSX2):**
  - *"Oyun moduna geç / God of War profilini yükle"* (`game_mode`, `game_profile`)
  - *"Çarpı'ya / Yuvarlak'a / R1'e bas / L2'ye 2 saniye basılı tut"* (`game_input`)
  - *"Oyun modundan çık"* (`game_mode`)

- **Mavi Takım, Gizlilik ve Güvenlik Denetimi:**
  - *"Bu URL / dosya güvenli mi kontrol et"* (`url_safety`, `file_safety`)
  - *"Şüpheli ağ bağlantılarını göster / Bu IP'yi karantinaya al"* (`net_audit`, `network_quarantine`)
  - *"capture.pcap dosyasını özetle / CVE-2024-XXXX zafiyetini araştır"* (`pcap_summary`, `cve_lookup`)
  - *"binary.bin içindeki metinleri tara / Başlangıç servislerini denetle / Gizlilik sızıntısı kontrolü yap"* (`binary_strings_audit`, `persistence_audit`, `privacy_check`)
  - *"Bu Base64 / Hex metnini çöz"* (`decode_helper`)
  - *"Ağımda kimler var? / Güvenilir ağ listesini kaydet / Yeni yabancı cihaz var mı?"* (`lan_inventory`, `lan_baseline`)
  - *"192.168.1.10 açık portlarını tara / ARP spoofing kontrolü yap / DNS ve DHCP kontrolü yap"* (`lan_port_audit`, `arp_spoof_check`, `dns_dhcp_check`)
  - *"Çevredeki Wi-Fi ağlarını tara (zayıf şifre / Evil Twin) / Router güvenliğini denetle / İnternet neden yavaş?"* (`wifi_audit`, `router_audit`, `net_health`)
  - *"Tüm Zhilly Mesh cihazlarına güvenlik uyarısı gönder"* (`mesh_security_alert`)

- **Zhilly Mesh (Aynı Ağda Çoklu Cihaz Kontrolü):**
  - *"Ağdaki diğer Zhilly cihazlarını tara / kimler çevrimiçi?"* (`mesh_peers`)
  - *"Bu Zhilly'nin adını 'Laptop' yap / Uyandırma kelimesini 'Atlas' yap"* (`mesh_config`)
  - *"Masaüstündeki Zhilly'ye söyle: yemek hazır"* (`mesh_say`)
  - *"Kopyaladığım metni / rapor.pdf dosyasını Laptop'a gönder"* (`mesh_send`)
  - *"Laptop'tan fatura.pdf dosyasını al"* (`mesh_pull`)
  - *"Laptop'taki gecici.log dosyasını sil / Masaüstündeki Zhilly'ye sistem sıcaklığını sor"* (`mesh_exec`, `mesh_ask`)

- **Göz ve Vizör Temaları:**
  - *"Göz temasını Jarvis / Matrix / KITT / Anime / Stealth / Classic / Cyber yap"* (`set_eye_theme`)

- **Sakin Mod (Sessiz 2 Satırlık Üst HUD Bandı):**
  - *"Sakin moda geç / Sakin modda ekranı oku ve anlat / Sakin modda dinle ve anlat / Canlı çeviri HUD başlat / Sakin moddan çık"* (`quiet_mode`)

- **Bölge Seçerek Okuma ve Kişisel Rutinler:**
  - *"Ekrandan bir bölge seçeyim, orayı oku ve çevir"* (`read_screen_region`)
  - *"Sabah rutinimi kaydet: Firefox'u aç, döviz kurlarını söyle ve notlarımı oku / Sabah rutinimi çalıştır"* (`routine_ops`)

### Göz & Vizör Temaları ve Çoklu Dağıtım Ses Uyumluluğu
- **7 Canlı Seçilebilir Göz Teması:** **Sağ Tık -> Tema** menüsünden veya sesli komutla (`set_eye_theme`) **Cyber Visor** (`cyber`), **JARVIS / Arc Reactor** (`jarvis`), **KITT / Synthwave** (`kitt`), **Matrix / Retro CRT** (`matrix`), **Anime / Kawaii Bot** (`anime`), **Stealth / Ghost** (`stealth`) ve **Classic Sprite** (`classic`) temaları arasında anında geçiş yapabilirsiniz. Seçiminiz `~/.config/zhilly-pc/visor_theme.json` dosyasında saklanır.
- **Otomatik PipeWire `--raw` Uyumluluğu:** Kurulduğu Linux dağıtımındaki `pw-cat` sürümünün `--raw` gerektirip gerektirmediğini (ör. yeni Ubuntu / Kali Linux PipeWire 1.0.5+/1.2+ ile PipeWire 1.0.0 farkı) otomatik algılar ve kurulum sonrası ses gelmeme sorununu ortadan kaldırır.

### Sakin Mod (2 Satırlık Üst HUD) ve Bilgisayar Sesi Dinleme
- **Sakin Mod (`quiet_mode` / Sağ Tık -> Sakin Mod):** Hoparlörden çıkan TTS sesini tamamen susturur ve tüm yanıtları ekranın en üstünde aktif göz temanızla uyumlu **2 satırlık şeffaf HUD bandında** gösterir (uzun yanıtlar otomatik sayfalama ile akar, fareyle üzerine gelince durur). Menüde tek tıkla **Ekranı Oku ve Anlat**, **Ekrandakini Dinle ve Anlat** ve yazılı **Sakin Modda Soru Sor...** seçenekleri yer alır.
- **Şarkı Tanıma (`identify_song`):** Önce `playerctl`, ardından doğrudan sistem sesini (`@DEFAULT_MONITOR@`) veya mikrofonu dinleyerek **ShazamIO** (API anahtarsız) ile şarkıyı/sanatçıyı bulur ve onayınızla YouTube'da tarayıcıda arar.
- **Bilgisayar Sesini Dinleme (`listen_system_audio`):** Tarayıcıdan, videodan veya toplantıdan çıkan sistem sesini (`@DEFAULT_MONITOR@`) doğrudan yakalar; konuşma/konu varsa yerel `faster-whisper` veya `vosk` ile çözer, müzikse `shazamio` ile tanır ve size özetleyip açıklar.
- **Canlı Çeviri HUD, Tanı ve Ayarlar:** *"Sakin modda bilgisayardan duyduğun her şeyi Türkçeye (veya İngilizceye) çevir"* demeniz yeterli: Zhilly bilgisayar sesini 4 saniyelik parçalar halinde dinleyip çeviriyi üst HUD bandına yazar (yalnızca sesli komutla, menüde seçenek yoktur). Ayrıca `zilli --doctor` ile sistem sağlık kontrolü yapabilir, `zilli-update` ile güncelleyebilir, `./install.sh --en` ile İngilizce uyandırma modeli kurabilir veya **Sağ Tık -> Ayarlar & Durum...** panelini açabilirsiniz.

### Zhilly Mesh (Ağ Mimarisi ve Portlar)
Aynı yerel ağdaki (LAN) birden fazla Zhilly cihazı yalnızca sen istediğinde birbirini keşfedip mesaj, pano, dosya (25 MB'a kadar) ve tam yetkili MCP komutları paylaşabilir:
- **Sıfır Yükle İsteğe Bağlı Keşif (UDP `47777`):** Arka planda sürekli ağ taraması veya yayın yapmaz. Yalnızca sen tarama istediğinde (`mesh_peers` veya **Sağ Tık -> Zhilly Mesh -> Ağdaki Cihazları Tara**) tek bir UDP broadcast paketi gönderir.
- **HMAC-SHA256 Korumalı P2P Kanal (TCP `47778`):** Tüm keşif ve TCP istekleri `~/.config/zhilly-pc/mesh_node.json` içindeki ortak `mesh_key` ile **HMAC-SHA256** olarak imzalanır. `47778` portu meşgulse otomatik olarak boş bir port seçilir ve keşif yanıtında bildirilir.
- **Özel İsim ve Anlık Uyandırma Kelimesi:** Hem sesli komutla (`mesh_config`) hem de **Sağ Tık -> Zhilly Mesh** menüsünden cihaz adını, uyandırma kelimesini (Vosk modeli yeniden yüklenmeden anında aktif olur), ağ anahtarını ve görünürlüğü değiştirebilirsin.
- **Canlı Vizör Göstergeleri:** Dosya gönderip çekerken göz penceresinde canlı yüzde ve dolan ilerleme çubuğu (`↑` / `↓`); düşünme ve uzun süren araç işlemlerinde ise saniye sayacıyla birlikte cyan-pembe cyberpunk tarama çubuğu (4 saniyeyi aşan işlemlerde hafif dijital uyarı sesiyle) gösterilir.
- **Güvenlik Duvarı:** Bilgisayarında `ufw` veya `firewalld` aktifse yerel ağ için `47777/udp` ve `47778/tcp` portlarına izin vermen gerekir (`sudo ufw allow 47777/udp && sudo ufw allow 47778/tcp`).

### Lisans
Bu proje **GNU Genel Kamu Lisansı v3.0 (GPLv3)** ile lisanslanmıştır — ayrıntılar için [LICENSE](LICENSE) dosyasına bakabilirsiniz.
