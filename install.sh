#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

ZHILLY_LANG="${ZHILLY_LANG:-}"
if [ "${1:-}" = "--en" ]; then
    ZHILLY_LANG="en"
elif [ "${1:-}" = "--tr" ]; then
    ZHILLY_LANG="tr"
fi

if [ -z "$ZHILLY_LANG" ]; then
    echo "========================================="
    echo "  Zhilly PC Assistant — Language / Dil"
    echo "========================================="
    echo "  1) Türkçe (TR) [Varsayılan]"
    echo "  2) English (EN)"
    echo ""
    if [ -t 0 ]; then
        read -r -p "Seçiminiz / Choice [1/2]: " _lang_choice
    else
        _lang_choice="1"
    fi
    case "${_lang_choice:-1}" in
        2|en|EN|english|English)
            ZHILLY_LANG="en"
            ;;
        *)
            ZHILLY_LANG="tr"
            ;;
    esac
fi

mkdir -p "$HOME/.config/zhilly-pc"
printf '{"lang": "%s"}\n' "$ZHILLY_LANG" > "$HOME/.config/zhilly-pc/lang.json"

msg() {
    if [ "$ZHILLY_LANG" = "en" ]; then
        echo "$2"
    else
        echo "$1"
    fi
}

msg "[1/5] Sistem paketleri kuruluyor..." "[1/5] Installing system packages..."
if command -v apt >/dev/null 2>&1; then
    sudo apt update
    if [ "$ZHILLY_LANG" = "en" ]; then
        TESS_PKG="tesseract-ocr-eng"
    else
        TESS_PKG="tesseract-ocr-tur"
    fi
    sudo apt install -y \
        python3 python3-pip python3-tk python3-pil python3-pyqt5 \
        pipewire-bin libopus0 wmctrl xdotool xclip scrot \
        tesseract-ocr "$TESS_PKG" libnotify-bin \
        playerctl mpv ffmpeg poppler-utils lm-sensors curl unzip
else
    msg \
        "Uyarı: apt bulunamadı; lütfen README.md içindeki sistem paketlerini manuel kurun." \
        "Warning: apt not found; please install the system packages listed in README.md manually."
fi

msg "[2/5] Python bağımlılıkları kuruluyor..." "[2/5] Installing Python dependencies..."
if python3 -m pip install --help 2>/dev/null | grep -q "break-system-packages"; then
    python3 -m pip install --user --break-system-packages -r "$REPO_DIR/requirements.txt" vosk yt-dlp
else
    python3 -m pip install --user -r "$REPO_DIR/requirements.txt" vosk yt-dlp
fi

msg "[3/5] Vosk uyandırma modeli kontrol ediliyor (TR)..." "[3/5] Checking Vosk wake-word model (EN)..."
VOSK_DIR="$HOME/.cache/vosk"
if [ "$ZHILLY_LANG" = "en" ]; then
    if [ ! -d "$VOSK_DIR/vosk-model-small-en-us-0.15" ]; then
        mkdir -p "$VOSK_DIR"
        curl -L -o "$VOSK_DIR/model.zip" "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
        unzip -q -o "$VOSK_DIR/model.zip" -d "$VOSK_DIR"
        rm -f "$VOSK_DIR/model.zip"
    fi
else
    if [ ! -d "$VOSK_DIR/vosk-model-small-tr-0.3" ]; then
        mkdir -p "$VOSK_DIR"
        curl -L -o "$VOSK_DIR/model.zip" "https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip"
        unzip -q -o "$VOSK_DIR/model.zip" -d "$VOSK_DIR"
        rm -f "$VOSK_DIR/model.zip"
    fi
fi

msg "[4/5] Global 'zilli' ve 'zilli-wake' komutları oluşturuluyor..." "[4/5] Creating global 'zilli' and 'zilli-wake' commands..."
mkdir -p "$HOME/.local/bin"

cat << EOF > "$HOME/.local/bin/zilli"
#!/usr/bin/env bash
exec python3 "$REPO_DIR/src/main.py" "\$@"
EOF
chmod +x "$HOME/.local/bin/zilli"

cat << 'EOF' > "$HOME/.local/bin/zilli-wake"
#!/usr/bin/env bash
pkill -USR1 -f "zhilly-pc/src/main.py"
EOF
chmod +x "$HOME/.local/bin/zilli-wake"

cat << 'EOF' > "$HOME/.local/bin/zilli-service"
#!/usr/bin/env bash
case "${1:-status}" in
    start|stop|restart|status|enable|disable)
        systemctl --user "$1" zhilly-pc.service
        ;;
    logs)
        journalctl --user -u zhilly-pc.service -f
        ;;
    *)
        echo "Usage / Kullanım: zilli-service {start|stop|restart|status|enable|disable|logs}"
        exit 1
        ;;
esac
EOF
chmod +x "$HOME/.local/bin/zilli-service"

cat << EOF > "$HOME/.local/bin/zilli-update"
#!/usr/bin/env bash
set -euo pipefail
cd "$REPO_DIR"
git pull --ff-only
if python3 -m pip install --help 2>/dev/null | grep -q "break-system-packages"; then
    python3 -m pip install --user --break-system-packages -r "$REPO_DIR/requirements.txt"
else
    python3 -m pip install --user -r "$REPO_DIR/requirements.txt"
fi
if [ -d "$REPO_DIR/krita_plugin/zhilly_bridge" ]; then
    mkdir -p "$HOME/.local/share/krita/pykrita"
    cp -r "$REPO_DIR/krita_plugin/zhilly_bridge.desktop" "$REPO_DIR/krita_plugin/zhilly_bridge" "$HOME/.local/share/krita/pykrita/"
fi
echo "Zhilly PC updated / güncellendi."
EOF
chmod +x "$HOME/.local/bin/zilli-update"

mkdir -p "$HOME/.config/systemd/user"
sed "s|__REPO_DIR__|$REPO_DIR|g" "$REPO_DIR/systemd/zhilly-pc.service" > "$HOME/.config/systemd/user/zhilly-pc.service"
systemctl --user daemon-reload 2>/dev/null || true

msg "[5/5] Uygulama menüsü kısayolu oluşturuluyor..." "[5/5] Creating application menu shortcut..."
mkdir -p "$HOME/.local/share/applications"

if command -v konsole >/dev/null 2>&1; then
    EXEC_LINE="konsole -p TerminalColumns=72 -p TerminalRows=14 -e $HOME/.local/bin/zilli -w"
    TERM_FLAG="false"
else
    EXEC_LINE="$HOME/.local/bin/zilli -w"
    TERM_FLAG="true"
fi

if [ "$ZHILLY_LANG" = "en" ]; then
    APP_NAME="Zhilly Assistant"
    APP_COMMENT="XiaoZhi AI Linux Desktop Voice Assistant"
else
    APP_NAME="Zhilly Asistan"
    APP_COMMENT="XiaoZhi AI Linux Masaüstü Sesli Asistanı"
fi

cat << EOF > "$HOME/.local/share/applications/zhilly.desktop"
[Desktop Entry]
Type=Application
Name=$APP_NAME
Comment=$APP_COMMENT
Exec=$EXEC_LINE
Icon=$REPO_DIR/assets/zhilly-icon.png
Terminal=$TERM_FLAG
Categories=Utility;AudioVideo;
EOF

update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

if [ -d "$REPO_DIR/krita_plugin/zhilly_bridge" ]; then
    mkdir -p "$HOME/.local/share/krita/pykrita"
    cp -r "$REPO_DIR/krita_plugin/zhilly_bridge.desktop" "$REPO_DIR/krita_plugin/zhilly_bridge" "$HOME/.local/share/krita/pykrita/"
fi

if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    echo ""
    msg \
        "Not: ~/.local/bin PATH içinde değil. Eklemek için:" \
        "Note: ~/.local/bin is not in PATH. To add it:"
    echo '  echo '\''export PATH="$HOME/.local/bin:$PATH"'\'' >> ~/.bashrc && source ~/.bashrc'
fi

echo ""
if [ "$ZHILLY_LANG" = "en" ]; then
    echo "Installation complete!"
    echo "Start from terminal with 'zilli' or 'zilli -w', open 'Zhilly Assistant' from your App Menu,"
    echo "or use 'zilli-service start' / 'zilli-service enable' for the optional background service."
else
    echo "Kurulum tamamlandı!"
    echo "Terminalden 'zilli' veya 'zilli -w' ile başlatabilir, Uygulama Menüsünden 'Zhilly Asistan'ı açabilir,"
    echo "veya isteğe bağlı arka plan servisi için 'zilli-service start' / 'zilli-service enable' kullanabilirsiniz."
fi
