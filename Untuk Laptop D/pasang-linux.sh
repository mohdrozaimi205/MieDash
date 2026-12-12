#!/bin/bash
# Pasang MieDash Agent di Laptop D (Cutefish / Debian). Jalankan sekali: bash pasang-linux.sh
set -e
DIR="$HOME/.local/share/miedash"
echo "== Memasang keperluan (minta kata laluan) =="
sudo apt-get update -qq
sudo apt-get install -y python3-psutil playerctl pulseaudio-utils alsa-utils >/dev/null || sudo apt-get install -y python3-psutil playerctl
mkdir -p "$DIR" "$HOME/.config/autostart"
cp "$(dirname "$0")/mieagent.py" "$DIR/"
cp "$(dirname "$0")"/dashboard.html "$(dirname "$0")"/manifest.json "$(dirname "$0")"/*.png "$DIR/" 2>/dev/null || true
cat > "$HOME/.config/autostart/miedash-agent.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=MieDash Agent
Exec=python3 $DIR/mieagent.py --no-browser
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF
# Buka port 5005 jika firewall ufw aktif
if command -v ufw >/dev/null && sudo ufw status | grep -q active; then sudo ufw allow 5005/tcp; fi
pkill -f mieagent.py 2>/dev/null || true
nohup python3 "$DIR/mieagent.py" >/dev/null 2>&1 &
sleep 2
IP=$(hostname -I | awk '{print $1}')
echo ""
echo "== SIAP! Agent akan hidup sendiri setiap kali laptop dibuka =="
echo "Alamat Laptop D untuk tablet:  $IP"
xdg-open "http://localhost:5005/setup" >/dev/null 2>&1 || true
