# XiaoZhi Linux Cardputer Köprüsü — Uygulama Planı (Implementation Plan)

## 1. Hedef ve Mimari Özet
Bu plan, bir **MX Linux (KDE Plasma)** bilgisayarını **XiaoZhi** sunucusuna **M5Stack Cardputer** kimliğiyle bağlayarak:
- Konsoldan dil/model/opsiyonları yönetebilmeyi,
- İlk bağlantıda aktivasyon PIN'ini terminalde görüp eşleştirebilmeyi,
- Doğal sesli sohbet ile tam masaüstü kontrolünü aynı oturumda birleştirebilmeyi,
- Pencere/iş bağlamı kopmadan arka planda görev sürdürebilmeyi,
- Ekran ve kamera üzerinden anlık görsel analiz yapabilmeyi,
- Yerel uyandırma kelimesi (Wake Word) ve sesli veda (*"Görüşürüz"*) ile uyku/uyanma döngüsü kurmayı hedefler.

### Temel Tasarım Prensipleri
- **Ağır iş sunucuda:** ASR, LLM ve TTS XiaoZhi sunucusunda kalır; istemci hafif (~35–160 MB RAM) tutulur.
- **Canlı video yerine anlık kare (snapshot):** Ekran ve kamera analizinde sürekli akış yerine MCP tetikli tek kare gönderilir.
- **Güvenlik öncelikli kontrol:** Yıkıcı/root komutlar doğrudan çalıştırılmaz; politika katmanı ve sesli onay kullanılır.

---

## 2. Önerilen Dizin Yapısı
```text
xiaozhi-cardputer-bridge/
├── config/
│   ├── identity.json.example
│   └── policy.json
├── src/
│   ├── main.py
│   ├── ota_auth.py
│   ├── ws_client.py
│   ├── state_machine.py
│   ├── audio/
│   │   ├── pipewire_io.py
│   │   ├── opus_codec.py
│   │   └── wake_word.py
│   ├── mcp/
│   │   ├── registry.py
│   │   ├── system_tools.py
│   │   ├── desktop_tools.py
│   │   ├── vision_tools.py
│   │   └── job_manager.py
│   └── security/
│       └── guard.py
├── systemd/
│   └── xiaozhi-cardputer.service
├── requirements.txt
└── README.md
```

---

## 3. Kimlik, Konsol ve İlk Bağlantı (OTA + PIN)
1. **Konsol Ayarları:**
   - Ajan/cihaz profilinde dil (`tr-TR`), TTS/ASR ve MCP desteğini aktif et.
   - OTA ve WebSocket uç noktalarının erişilebilirliğini doğrula.
2. **Kalıcı Kimlik (`~/.config/xiaozhi-cardputer/identity.json`):**
   - `device_id` (MAC formatı), `client_id` (UUID v4), `serial_number`, `websocket_url`, `token` alanlarını ilk açılışta üret ve sabitle.
3. **Terminal PIN Akışı (`src/ota_auth.py`):**
   - `POST /xiaozhi/ota/` isteğini `User-Agent: m5stack-cardputer/...` ve `Accept-Language` başlıklarıyla gönder.
   - `activation.code` (veya sunucuya göre eşdeğer PIN alanı) döndüğünde terminale belirgin şekilde yazdır.
   - `/ota/activate` yoklaması tamamlanana kadar bekle; onaylandığında kimliği kaydet ve WebSocket aşamasına geç.
   - Sıfırlama için `identity.json` dosyasının silinmesini destekle.

---

## 4. Durum Makinesi (Uyku / Uyanma / Sohbet)
`src/state_machine.py` aşağıdaki 3 ana durumu yönetir:

| Durum | Ses Gönderimi | Yerel Dinleme | Geçiş Koşulu |
| :--- | :--- | :--- | :--- |
| `STANDBY` | Kapalı (heartbeat opsiyonel) | Wake Word aktif | Wake Word tetiklenmesi veya manuel kısayol |
| `ACTIVE_LISTEN` | Açık (16 kHz mono Opus) | VAD / Barge-in aktif | Konuşma bitimi -> `ACTIVE_THINKING` |
| `ACTIVE_SPEAKING` | TTS çalıyor (Opus decode) | Barge-in / `sleep_after_tts` izleme | `tts: stop` -> takip penceresi veya `STANDBY` |

### Veda ve Uyku Kuralı
- *"Görüşürüz"* / *"Uykuya geç"* senaryosunda MCP `enter_sleep` çağrısı `sleep_after_tts = True` bayrağını set eder.
- Veda TTS cümlesi kesilmez; `tts: stop` geldiğinde ses akışı kapatılıp `STANDBY` durumuna dönülür.
- Takip penceresi (ör. 6–8 sn) ve sessizlik zaman aşımı (ör. 15–20 sn) yapılandırılabilir olmalıdır.

---

## 5. Ses Hattı ve Akustik Kararlılık
- **Format:** 16000 Hz, mono, Opus (60 ms frame hedefi; sunucu `hello` yanıtıyla doğrulanmalı).
- **PipeWire Entegrasyonu (`src/audio/pipewire_io.py`):**
  - Mikrofon yakalama ve TTS oynatma için ayrı/senkron tamponlar.
  - Hoparlör kullanımında `module-echo-cancel` (AEC) dokümantasyonu ve kontrolü.
- **Barge-in:** Kullanıcı konuşmaya başladığında aktif TTS çalma kuyruğu anında temizlenmeli.
- **Wake Word (`src/audio/wake_word.py`):**
  - Varsayılan olarak çevrimdışı `openWakeWord` (veya isteğe bağlı PTT kısayolu).
  - Türkçe telaffuza uygun kısa/net kelime seçimi ve yanlış tetikleme eşiği ayarı.

---

## 6. MCP Araç Seti ve Bağlam Yönetimi
### Temel Araçlar
1. `system_info`: CPU, RAM, disk, sıcaklık, ağ durumu (`psutil`, `sensors`, `ip`).
2. `audio_media`: Ses seviyesi, mute, oynat/duraklat, parça geçişi (`pactl`, `playerctl`).
3. `window_app`: Uygulama açma, pencere listeleme/odaklama/kapatma (KDE/X11/Wayland uyumlu araçlar).
4. `file_ops`: Dosya arama, okuma, dizin açma (izinli dizinlerle sınırlı).
5. `power_session`: Ekran kilitleme, uyku, oturum işlemleri (`loginctl` / `qdbus`).
6. `run_shell`: Standart araçların dışındaki komutlar (politika ve onay kapısından geçer).
7. `enter_sleep`: `sleep_after_tts` bayrağını tetikler.

### Açık Pencerede İş Sürekliliği (`job_manager.py`)
- Uzun süren işlemler (derleme, indirme, tarayıcı/CLI otomasyonu) senkron bloklamak yerine `job_id` ile arka planda başlatılır.
- Aktif `window_id` / oturum bilgisi bağlamda tutulur; sonraki sesli komutlar bu bağlama referans verebilir.
- İş bittiğinde durum/özet sunucuya raporlanır; sesli sohbet bağlantısı kopmaz.

### Görsel ve Ekran Analizi (`vision_tools.py`)
- `capture_screen`: Aktif pencere veya tam ekran görüntüsü alır, çözünürlüğü sınırlar (ör. max 1280px genişlik).
- `capture_camera`: Webcam'den tek kare alır (odak/aydınlatma uyarısı ve hata yönetimi ile).
- Hassas veri uyarısı: Terminal/şifre/token içeren ekranlarda bölge seçimi veya maskeleme opsiyonu.

---

## 7. Güvenlik ve Yetkilendirme (`security/guard.py`)
- **Seviye 1 (Salt-Okunur):** Otomatik çalışır (`system_info`, pencere listeleme, dosya arama).
- **Seviye 2 (Orta Risk):** Çalışır ve loglanır (uygulama açma, ses ayarı, ekran kilitleme).
- **Seviye 3 (Yıkıcı / Root):** `rm -rf`, `dd`, `mkfs`, `shutdown`, `reboot`, `sudo` gibi ifadelerde engeller veya tek kullanımlık **sesli onay token'ı** ister.
- `sudo` gereken istisnai komutlar için `sudoers` kapsamında daraltılmış beyaz liste kullan.

---

## 8. Faz Bazlı Teslimat ve Test Kriterleri
1. **Faz 1 — OTA + PIN + WS El Sıkışma:** İlk açılışta PIN basma, `identity.json` kalıcılığı, `hello` doğrulama.
2. **Faz 2 — Sesli Sohbet + Uyku/Uyanma:** Opus I/O, Wake Word, takip penceresi, *"Görüşürüz"* ile `sleep_after_tts`.
3. **Faz 3 — MCP Sistem & Pencere Kontrolü:** İlk 5 araç + `job_manager` + güvenlik seviyesi testleri.
4. **Faz 4 — Görsel Analiz & Servisleştirme:** `capture_screen` / `capture_camera`, gecikme/RAM ölçümü, `systemd --user` servisi.

### Başarı Kriterleri
- Boşta ve konuşmada RAM hedefi: ~40–160 MB (Wake Word açıkken).
- Veda komutunda TTS cümlesinin kesilmemesi.
- Seviye 3 komutların onaysız çalışmaması.