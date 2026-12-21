#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[1/5] Sistem paketleri kuruluyor..."
if command -v apt >/dev/null 2>&1; then
    sudo apt update
    sudo apt install -y \
        python3 python3-pip python3-tk python3-pil python3-pyqt5 \
        pipewire-bin libopus0 wmctrl xdotool xclip scrot \
        tesseract-ocr tesseract-ocr-tur libnotify-bin \
        playerctl mpv ffmpeg poppler-utils lm-sensors curl unzip
else
    echo "Uyarı: apt bulunamadı; lütfen README.md içindeki sistem paketlerini manuel kurun."
fi

echo "[2/5] Python bağımlılıkları kuruluyor..."
if python3 -m pip install --help 2>/dev/null | grep -q "break-system-packages"; then
    python3 -m pip install --user --break-system-packages -r "$REPO_DIR/requirements.txt" vosk yt-dlp
else
    python3 -m pip install --user -r "$REPO_DIR/requirements.txt" vosk yt-dlp
fi

echo "[3/5] Vosk uyandırma modeli kontrol ediliyor (TR / EN)..."
VOSK_DIR="$HOME/.cache/vosk"
VOSK_LANG="${ZHILLY_LANG:-tr}"
if [ "${1:-}" = "--en" ]; then
    VOSK_LANG="en"
fi
if [ "$VOSK_LANG" = "en" ]; then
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

echo "[4/5] Global 'zilli' ve 'zilli-wake' komutları oluşturuluyor..."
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
        echo "Kullanım: zilli-service {start|stop|restart|status|enable|disable|logs}"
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
echo "Zhilly PC güncellendi."
EOF
chmod +x "$HOME/.local/bin/zilli-update"

mkdir -p "$HOME/.config/systemd/user"
sed "s|__REPO_DIR__|$REPO_DIR|g" "$REPO_DIR/systemd/zhilly-pc.service" > "$HOME/.config/systemd/user/zhilly-pc.service"
systemctl --user daemon-reload 2>/dev/null || true

echo "[5/5] Uygulama menüsü kısayolu oluşturuluyor..."
mkdir -p "$HOME/.local/share/applications"

if command -v konsole >/dev/null 2>&1; then
    EXEC_LINE="konsole -p TerminalColumns=72 -p TerminalRows=14 -e $HOME/.local/bin/zilli -w"
    TERM_FLAG="false"
else
    EXEC_LINE="$HOME/.local/bin/zilli -w"
    TERM_FLAG="true"
fi

cat << EOF > "$HOME/.local/share/applications/zhilly.desktop"
[Desktop Entry]
Type=Application
Name=Zhilly Asistan
Comment=XiaoZhi AI Linux Masaüstü Sesli Asistanı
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
    echo "Not: ~/.local/bin PATH içinde değil. Eklemek için:"
    echo '  echo '\''export PATH="$HOME/.local/bin:$PATH"'\'' >> ~/.bashrc && source ~/.bashrc'
fi

echo ""
echo "Kurulum tamamlandı!"
echo "Terminalden 'zilli' veya 'zilli -w' ile başlatabilir, Uygulama Menüsünden 'Zhilly Asistan'ı açabilir,"
echo "veya isteğe bağlı arka plan servisi için 'zilli-service start' / 'zilli-service enable' kullanabilirsiniz."
