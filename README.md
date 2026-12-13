# Zhilly PC — XiaoZhi Linux Cardputer Köprüsü

MX Linux (KDE Plasma) bilgisayarını **M5Stack Cardputer** kimliğiyle **XiaoZhi AI** sunucusuna bağlayan, düşük kaynak tüketimli sesli masaüstü asistanı köprüsü.

---

## Özellikler

### 1. Kimlik, OTA Eşleştirme ve Bağlantı
- İlk açılışta `~/.config/xiaozhi-cardputer/identity.json` altında kalıcı `device_id`, `client_id` ve `serial_number` üretir.
- `https://api.tenclass.net/xiaozhi/ota/` üzerinden 6 haneli aktivasyon PIN kodunu terminale yazdırır; XiaoZhi konsolundan eklendikten sonra `wss://api.tenclass.net/xiaozhi/v1/` WebSocket adresini ve token'ı kaydeder.
- **Tembel Bağlantı (Uyku Modu):** `STANDBY` durumunda sunucuya bağlı kalmaz; uyandırıldığı anda bağlanıp dinlemeye geçer. *"Görüşürüz"*, *"Hoşça kal"* veya *"Uykuya geç"* dendiğinde veda cümlesi bitene kadar bekler (`sleep_after_tts`) ve tekrar `STANDBY` moduna döner.

### 2. Ses Hattı ve Uyandırma
- **PipeWire + Opus:** `pw-cat` üzerinden `16000 Hz` mono mikrofon yakalama ve `24000 Hz` mono TTS oynatma; `libopus.so.0` ile 60 ms Opus kodlama/çözme ve barge-in (konuşurken kesme).
- **Uyandırma Yöntemleri:**
  - Terminalde `Enter` tuşu,
  - Sağ alttaki göz penceresine sol tıklama,
  - `-w` / `--wake` ile çevrimdışı Vosk tabanlı **`"zilli"`** sesli uyandırma (`~/.cache/vosk/vosk-model-small-tr-0.3`).

### 3. Zhilly Signature Göz Penceresi
- Firmware (`espressif2022__esp_emote_assets/emoji_small/*.eaf`) animasyonlarından çıkarılan PNG karelerini sağ alt köşede çerçevesiz, her zaman üstte duran ayrı bir süreçte (`src/ui/eyes_window.py`) gösterir.
- Durum (`sleep`, `neutral` + `listen`, `confused`, `happy`) ve sunucu/MCP duygu olaylarına (`happy`, `sad`, `angry`, `confused`, `cry`, `shocked`, `winking`, `neutral`, `sleepy`) göre anlık ifade değiştirir.
- Basılı tutup sürükleyerek ekranda istenilen yere konumlandırılabilir (`~/.config/xiaozhi-cardputer/eyes_pos.json`); sağ tık menüsüyle **Dinle / Uyut** veya **Çıkış** yapılabilir.

### 4. MCP Araç Seti (Masaüstü & Sistem Kontrolü)
- **Sistem, Dosya & Arka Plan İşleri (`src/mcp/system_tools.py`, `src/mcp/job_manager.py`):**
  - `system_info`: CPU yükü, RAM ve disk durumu.
  - `file_ops`: İzinli dizinlerde dosya listeleme ve okuma.
  - `read_document`: PDF (`pdftotext` ile sayfa aralığıyla) ve metin/Markdown/kod dosyalarını (`offset` ile) okuyup özetleme.
  - `find_docs`: Belirtilen dizinde uzantı (`.pdf`, `.md` vb.) veya isimle doküman arama.
  - `process_tools`: En çok RAM/CPU kullanan süreçleri listeleme (`top`), donanım sıcaklıklarını okuma (`temps`) ve uygulama kapatma (`kill`).
  - `bluetooth_ops`: Eşleşmiş Bluetooth cihazlarını listeleme, bağlama ve ayırma (`bluetoothctl`).
  - `git_ops`: Proje klasöründe `git status`, `git log` ve `git diff` özeti alma.
  - `run_shell` & `job_status`: Kabuk komutu çalıştırma; uzun işlerde `background=true` ile sohbeti bloklamadan arka planda yürütme (iş/indirme tamamlandığında otomatik masaüstü bildirimi + sesli uyarı verir).
  - `enter_sleep`: Veda TTS'i bitince `STANDBY` durumuna geçme.
- **Masaüstü, Pencere & Medya (`src/mcp/desktop_tools.py`):**
  - `window_app`: Uygulama/URL açma (`open_app`, `open_url`), pencere listeleme (`list_windows`), kendi terminalini hariç tutarak pencere odaklama/kapatma (`focus_window`, `close_window`), büyütme/küçültme (`maximize_window`, `minimize_window`), açık Konsole oturumuna `qdbus` ile doğrudan komut yazma (`send_to_terminal`), `xdotool` ile yazı/tuş gönderme (`type_text`, `press_key`).
  - `audio_media`: Ses açma/kısma, mute, oynat/duraklat, sonraki/önceki parça ve çalan parça bilgisi (`now_playing`).
  - `media_stream`: `mpv` / `yt-dlp` ile arka planda müzik/ses akışı (`play`, `stop`).
  - `media_download`: `yt-dlp` ile videoları arka planda MP3 veya MP4 olarak İndirilenler klasörüne indirme.
  - `run_scene`: Tek komutla masaüstü modlarını çalıştırma (`work`, `break`, `game`).
  - `clipboard_ops`: KDE Klipper panosundan metin okuma ve panoya yazma.
  - `kde_control`: Ekran parlaklığı, sanal masaüstü geçişi ve Wi-Fi durumu.
  - `power_session`: Ekran kilitleme (`loginctl lock-session`).
  - `notify_user`: Masaüstü bildirimi (`notify-send`).
- **Ekran Okuma, Tıklama & Kamera (`src/mcp/vision_tools.py`):**
  - `capture_screen`: Aktif pencere başlığı + `scrot`/`spectacle` ve `tesseract` OCR ile ekrandaki yazıları okuma.
  - `read_screen`: Tam ekran veya aktif penceredeki yazıları OCR ile okuma.
  - `click_text`: Ekrandaki metni/başlığı OCR ile bulup `xdotool` ile tek veya çift tıklama (`index` ile 1., 2., 3. eşleşme seçimi).
  - `capture_camera`: `ffmpeg` (`/dev/video0`) ile webcam'den tek kare alma.
- **Web & Rehber Okuma (`src/mcp/web_tools.py`):**
  - `search_web_links`: DuckDuckGo ve YouTube (`yt-dlp`) üzerinden numaralı başlık + URL listeleme.
  - `fetch_page_text`: Verilen URL'deki sayfa içeriğini okuyup özetlenmek üzere döndürme.
  - `read_current_page`: Açık tarayıcı sekmesindeki siteyi (dil fark etmeksizin) alıp çeviri/özetleme için tam metnini döndürme.
- **Notlar, Hatırlatıcı & Kalıcı Hafıza (`src/mcp/notes_tools.py`, `src/mcp/memory_tools.py`):**
  - `notes_ops`: `~/.config/xiaozhi-cardputer/notes.json` altında kalıcı not ekleme, listeleme ve silme.
  - `set_reminder`: Belirtilen dakika sonra masaüstü bildirimi ve terminal uyarısı.
  - `memory_ops`: `~/.config/xiaozhi-cardputer/memory.json` altında kullanıcı tercihlerini ve önemli bilgileri kalıcı kaydetme (`remember`), hatırlama (`recall`) ve silme (`forget`).
- **İfade Kontrolü (`src/ws_client.py`):**
  - `set_emotion`: Göz penceresindeki ifadeyi doğrudan değiştirme.

### 5. Güvenlik & Savunma (`src/security/`, `src/mcp/security_tools.py`, `config/policy.json`)
- Dosya erişimleri izinli dizinlerle sınırlandırılır.
- `rm -rf`, `mkfs`, `dd if=`, `shutdown`, `reboot`, `poweroff`, `sudo` gibi riskli komutlar `confirmed=true` (açık sesli onay) olmadan çalıştırılmaz.
- `url_safety`: Açmadan önce linklerin yönlendirme zincirini, Punycode/IP ve HTTP risklerini analiz eder.
- `file_safety`: Dosyaların `SHA-256` özetini, çalıştırılabilir izinlerini, çift uzantı/`.desktop` risklerini ve isteğe bağlı ClamAV taramasını yapar.
- `network_quarantine`: Acil durumlarda onayla tüm ağ bağlantılarını anında keser (`nmcli networking off`), geri açar veya durumunu kontrol eder.
- **USB Gözlemcisi (`src/security/usb_guard.py`):** Arka planda `lsusb` değişimini izleyip yeni bir USB cihazı takıldığında anında masaüstü bildirimi ve sesli uyarı verir.

---

## Kurulum ve Kullanım

Sistem araçları (MX Linux / Debian):
```bash
sudo apt install pipewire-bin libopus0 wmctrl xdotool scrot tesseract-ocr tesseract-ocr-tur libnotify-bin playerctl mpv
```

Python bağımlılıkları:
```bash
pip install -r requirements.txt
# İsteğe bağlı sesle uyandırma (-w) için:
python3 -m pip install --user vosk
```

Herhangi bir dizinden çalıştırma (`~/.local/bin/zilli`):
```bash
zilli          # Göz penceresi açık, Enter / tıklama ile uyandırma
zilli -w       # Göz penceresi açık + "zilli" sesli uyandırma
zilli -x       # Göz penceresi kapalı
zilli -x -w    # Göz penceresi kapalı + "zilli" sesli uyandırma
zilli-wake     # Çalışan Zhilly'ye dışarıdan uyandırma sinyali gönderir (KDE global kısayol için)
```

KDE Uygulama Menüsü'nde **Zhilly Asistan** (`~/.local/share/applications/zhilly.desktop`) kısayolu mevcuttur; KDE Kısayollar ayarından `zilli-wake` komutuna `Super+Z` atayarak her yerden tek tuşla uyandırabilirsiniz.
