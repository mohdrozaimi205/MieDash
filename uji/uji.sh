#!/bin/bash
R=$OUT/hasil.txt; log(){ echo "$@" | tee -a $R; }
export XDG_RUNTIME_DIR=/tmp/rt XDG_CURRENT_DESKTOP=ubuntu:GNOME XDG_SESSION_TYPE=wayland LIBGL_ALWAYS_SOFTWARE=1 HOME=/tmp/home; mkdir -p $XDG_RUNTIME_DIR $HOME $OUT; chmod 700 $XDG_RUNTIME_DIR
gnome-shell --version | tee -a $R
A="Untuk PC Ubuntu"; C="curl -s localhost:5005"
start(){ gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 > $OUT/shell.log 2>&1 & S=$!; sleep 12; }
(cd "$A"; exec python3 mieagent.py --no-browser) > $OUT/agent.log 2>&1 & sleep 8
log "ping: $($C/ping)"; log "fail: $(find $HOME -name '*sambungan*' -o -name 'extension.js' | tr '\n' ' ')"
log "gsettings: $(gsettings writable org.gnome.shell enabled-extensions 2>&1) $(env | grep -E 'GSETTINGS|DCONF' | tr '\n' ' ')"
log "enabled: $(gsettings get org.gnome.shell enabled-extensions)"
start
log "sambungan: $(gnome-extensions info miedash@abangmie 2>&1 | tr '\n' ' ')"
export WAYLAND_DISPLAY=$(ls $XDG_RUNTIME_DIR | grep -m1 -E '^wayland-[0-9]+$'); log "wl=$WAYLAND_DISPLAY"
gnome-calculator >$OUT/calc.log 2>&1 & gnome-text-editor --standalone > $OUT/te.log 2>&1 & sleep 10
log "List: $(busctl --user --json=short call org.gnome.Shell /org/abangmie/MieDash org.abangmie.MieDash List 2>&1)"
APP=org.gnome.Calculator; w(){ $C"/win?app=$APP$1"; }
log "win: $(w)"; ID=$(w | python3 -c 'import json,sys;print(json.load(sys.stdin)["windows"][0]["id"])')
APP2=org.gnome.TextEditor; log "win2: $($C"/win?app=$APP2")"; ID2=$($C"/win?app=$APP2" | python3 -c 'import json,sys;print(json.load(sys.stdin)["windows"][0]["id"])')
for k in min show pin unpin; do log "$k: $(w "&id=$ID&do=$k")"; done
for k in max unmax close; do log "editor $k: $($C"/win?app=$APP2&id=$ID2&do=$k")"; done
log "salah app: $($C"/win?app=$APP2&id=$ID&do=close")"; log "arahan pelik: $(w "&id=$ID&do=rm")"
sleep 1; log "close: $(w "&id=$ID&do=close")"; sleep 1; log "akhir: $(w)"
kill $S
grep -iE 'miedash|JS ERROR' $OUT/shell.log | head >> $R
