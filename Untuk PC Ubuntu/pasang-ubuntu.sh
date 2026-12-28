#!/bin/bash
# Pasang MieDash Agent di PC Ubuntu. Jalankan sekali: bash pasang-ubuntu.sh
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DIR="$HOME/.local/share/miedash"
echo "== Memasang keperluan (taip kata laluan PC, memang tak nampak semasa ditaip) =="
sudo apt-get update -qq || true
sudo apt-get install -y python3-psutil playerctl pulseaudio-utils

# Cari sensor kipas motherboard. Kekalkan pemacu hanya jika RPM memang keluar.
ada_kipas() { cat /sys/class/hwmon/hwmon*/fan*_input 2>/dev/null | grep -qE '[1-9]'; }
if ! ada_kipas; then
  sudo modprobe nct6775 2>/dev/null || true
  sleep 2
  if ada_kipas; then echo nct6775 | sudo tee /etc/modules-load.d/miedash-kipas.conf >/dev/null
  else sudo modprobe -r nct6775 2>/dev/null || true; fi
fi

mkdir -p "$DIR" "$HOME/.config/autostart"
cp "$SRC/mieagent.py" "$SRC/dashboard.html" "$SRC/manifest.json" "$SRC"/*.png "$DIR/"
cat > "$HOME/.config/autostart/miedash-agent.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=MieDash Agent
Exec=python3 $DIR/mieagent.py --no-browser
X-GNOME-Autostart-enabled=true
NoDisplay=true
EOF
if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then sudo ufw allow 5005/tcp; fi
pkill -f "$DIR/mieagent.py" 2>/dev/null || true
sleep 1
nohup python3 "$DIR/mieagent.py" --no-browser >/dev/null 2>&1 &
sleep 3
echo ""
if ! python3 -c "import urllib.request as u;u.urlopen('http://localhost:5005/stats',timeout=5)" 2>/dev/null; then
  echo "== GAGAL: agent tidak hidup. Hantar gambar skrin ini kepada Claude. =="; exit 1
fi
echo "== SIAP! Agent akan hidup sendiri setiap kali PC dibuka =="
if ada_kipas; then echo "Kipas: dijumpai"; else echo "Kipas: sensor TIDAK dijumpai"; fi
echo "Alamat untuk tablet:  $(ip -4 route get 1.1.1.1 2>/dev/null | grep -oP 'src \K\S+' || hostname -I | awk '{print $1}')"
