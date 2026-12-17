<div align="center">
  <img src="assets/zhilly-icon.png" alt="Zhilly PC — XiaoZhi AI Linux Voice Desktop Assistant" width="140" />
  <h1>Zhilly PC</h1>
  <p><strong>XiaoZhi AI Powered Linux Voice Desktop Assistant &amp; Blue Team Companion</strong></p>
  <p><em>Linux Voice Desktop Assistant • XiaoZhi AI • Opus Audio • MCP Automation • Offline Wake Word</em></p>
  <p>
    <img src="https://komarev.com/ghpvc/?username=sacriphanius-Zhilly-PC&label=Total%20Visitors&color=0e75b6&style=flat-square" alt="Total Visitors" />
  </p>
  <p>
    <a href="#english">English</a> •
    <a href="#türkçe">Türkçe</a>
  </p>
</div>

---

<a name="english"></a>
## English

**Zhilly PC** is a lightweight, open-source voice desktop assistant that connects your Linux computer to **XiaoZhi AI** servers. It combines natural voice conversation with **MCP (Model Context Protocol)** desktop automation, screen OCR & clicking, document reading, and Blue Team security tools.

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

---

<a name="türkçe"></a>
## Türkçe

**Zhilly PC**, Linux bilgisayarını **XiaoZhi AI** sunucusuna bağlayan hafif ve açık kaynaklı bir sesli masaüstü asistanıdır. Doğal Türkçe sesli sohbeti; **MCP (Model Context Protocol)** tabanlı masaüstü kontrolü, ekran okuma/tıklama, doküman özetleme ve **Blue Team (savunma)** araçlarıyla birleştirir.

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
