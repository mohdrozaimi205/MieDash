#!/usr/bin/env python3
"""MieDash Agent - hantar statistik laptop ke tablet & terima arahan (media, kunci PC).

Windows (Laptop L): jalankan MieDashAgent.exe
Linux   (Laptop D): python3 mieagent.py   (perlukan python3-psutil, playerctl)

Port: 5005. Buka http://localhost:5005/setup di laptop untuk lihat alamat tablet.
"""
import json, os, platform, urllib.request, re, shutil, socket, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import psutil

PORT = 5005
IS_WIN = os.name == "nt"
VERSION = "1.3"
NAME = os.environ.get("MIEDASH_NAME") or ("Laptop L" if IS_WIN else "Laptop D")
NOWIN = 0x08000000 if IS_WIN else 0  # CREATE_NO_WINDOW


def base_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def run(cmd, timeout=3):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
        return r.returncode, r.stdout.strip()
    except Exception:
        return 1, ""


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def cpu_model():
    name = ""
    if IS_WIN:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            name = winreg.QueryValueEx(k, "ProcessorNameString")[0]
        except Exception:
            name = platform.processor()
    else:
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        name = line.split(":", 1)[1]
                        break
        except Exception:
            pass
    name = re.sub(r"\((R|TM|tm|r)\)|CPU|Processor|with .*|@.*|\d+th Gen|Core", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name or "CPU"


CPU_NAME = cpu_model()
HAS_NVSMI = shutil.which("nvidia-smi") is not None


def cpu_temp():
    try:
        t = psutil.sensors_temperatures()
        for key in ("coretemp", "k10temp", "acpitz", "cpu_thermal"):
            if key in t and t[key]:
                return round(t[key][0].current)
    except Exception:
        pass
    return None


def gpu_info():
    if HAS_NVSMI:
        code, out = run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total,name",
                         "--format=csv,noheader,nounits"])
        if code == 0 and out:
            p = [x.strip() for x in out.splitlines()[0].split(",")]
            try:
                name = re.sub(r"NVIDIA|GeForce|Laptop GPU", "", p[4]).strip()
                return {"pct": int(p[0]), "temp": int(p[1]),
                        "label": f"{name} · {p[1]}°C · {int(p[2])/1024:.1f}/{int(p[3])/1024:.0f} GB"}
            except Exception:
                pass
    t = cpu_temp()
    return {"pct": None, "temp": t, "label": "Suhu sistem" if t is not None else "Tiada data GPU"}


psutil.cpu_percent(None)


def disk_info():
    """Pemacu utama: C: di Windows, / di Linux."""
    try:
        d = psutil.disk_usage("C:\\" if IS_WIN else "/")
        unit = 2**30 if IS_WIN else 1e9
        return {"pct": round(d.percent), "label": f"{d.used/unit:.0f} / {d.total/unit:.0f} GB"}
    except Exception:
        return None


def stats():
    m = psutil.virtual_memory()
    b = None
    try:
        bt = psutil.sensors_battery()
        if bt:
            b = {"pct": round(bt.percent), "plug": bool(bt.power_plugged)}
    except Exception:
        pass
    return {
        "name": NAME, "os": platform.system(), "host": socket.gethostname(), "v": VERSION,
        "cpu": {"pct": round(psutil.cpu_percent(None)), "label": CPU_NAME},
        "mem": {"pct": round(m.percent), "label": f"{m.used/2**30:.1f} / {m.total/2**30:.0f} GB"},
        "disk": disk_info(),
        "gpu": gpu_info(), "bat": b, "t": int(time.time()),
    }


# ---------- Arahan ----------
def win_key(vk):
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 1, 0)        # KEYEVENTF_EXTENDEDKEY
    u.keybd_event(vk, 0, 1 | 2, 0)    # + KEYUP


PAGES = "https://mohdrozaimi205.github.io/MieDash/"
_cache = {}


def remote(name, ttl=600):
    """Ambil fail terbaru dari GitHub Pages (supaya web app sentiasa terkini). None jika gagal."""
    now = time.time()
    c = _cache.get(name)
    if c and now - c[0] < ttl:
        return c[1]
    try:
        with urllib.request.urlopen(PAGES + name, timeout=4) as r:
            data = r.read()
        if name.endswith(".html") and b"MieDash" not in data:
            raise ValueError
        _cache[name] = (now, data)
        return data
    except Exception:
        return c[1] if c else None


def local(name):
    p = os.path.join(base_dir(), name)
    if os.path.exists(p):
        with open(p, "rb") as f:
            return f.read()
    return None


WIN_KEYS = {"prev": 0xB1, "next": 0xB0, "play": 0xB3, "voldown": 0xAE, "volup": 0xAF, "mute": 0xAD}


def try_cmds(cmds):
    for c in cmds:
        if shutil.which(c[0]) and run(c)[0] == 0:
            return True
    return False


def linux_cmd(a):
    if a in ("prev", "next", "play"):
        arg = {"prev": "previous", "next": "next", "play": "play-pause"}[a]
        return try_cmds([["playerctl", arg], ["xdotool", "key", {"prev": "XF86AudioPrev", "next": "XF86AudioNext", "play": "XF86AudioPlay"}[a]]])
    if a in ("volup", "voldown"):
        s = "+5%" if a == "volup" else "-5%"
        return try_cmds([["pactl", "set-sink-volume", "@DEFAULT_SINK@", s],
                         ["amixer", "-q", "-D", "pulse", "sset", "Master", s.strip("+-") + ("+" if a == "volup" else "-")],
                         ["amixer", "-q", "sset", "Master", s.strip("+-") + ("+" if a == "volup" else "-")]])
    if a == "mute":
        return try_cmds([["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"], ["amixer", "-q", "sset", "Master", "toggle"]])
    if a == "lock":
        if shutil.which("cutefish-screenlocker"):
            subprocess.Popen(["cutefish-screenlocker"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        return try_cmds([["loginctl", "lock-session"], ["xdg-screensaver", "lock"],
                         ["dbus-send", "--session", "--dest=org.freedesktop.ScreenSaver", "--type=method_call",
                          "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.Lock"]])
    return False


def shutdown():
    if IS_WIN:
        subprocess.Popen(["shutdown", "/s", "/t", "5"], creationflags=NOWIN)
        return True
    return try_cmds([["systemctl", "poweroff"], ["loginctl", "poweroff"],
                     ["dbus-send", "--system", "--print-reply", "--dest=org.freedesktop.login1",
                      "/org/freedesktop/login1", "org.freedesktop.login1.Manager.PowerOff", "boolean:true"]])


def do_cmd(a):
    if a == "shutdown":
        return shutdown()
    if IS_WIN:
        if a == "lock":
            import ctypes
            return bool(ctypes.windll.user32.LockWorkStation())
        if a in WIN_KEYS:
            win_key(WIN_KEYS[a])
            return True
        return False
    return linux_cmd(a)


SETUP = """<!DOCTYPE html><html lang="ms"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MieDash Agent</title><style>body{margin:0;font:18px/1.5 system-ui,sans-serif;background:#0f1d33;color:#fff;display:grid;place-items:center;min-height:100vh;text-align:center}
b{display:block;font-size:44px;color:#5cc8f0;margin:10px 0}small{color:#9fb0c8}</style>
<div><div>MieDash Agent sedang berjalan di <strong>%NAME%</strong></div><b>%IP%</b>
<div>Masukkan alamat ini dalam Tetapan dashboard di tablet.</div><small>Port 5005 · versi %V%</small></div></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def head(self, code=200, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype if ctype.startswith("image/") else ctype + "; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_OPTIONS(self):
        self.head(204)

    def send_json(self, obj, code=200):
        self.head(code)
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/stats":
            return self.send_json(stats())
        if u.path == "/cmd":
            a = parse_qs(u.query).get("a", [""])[0]
            return self.send_json({"ok": do_cmd(a), "a": a})
        if u.path == "/ping":
            return self.send_json({"app": "miedash", "name": NAME, "v": VERSION})
        if u.path == "/setup":
            self.head(200, "text/html")
            return self.wfile.write(SETUP.replace("%NAME%", NAME).replace("%IP%", f"{lan_ip()}")
                                    .replace("%V%", VERSION).encode())
        files = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                 "/manifest.json": ("manifest.json", "application/manifest+json"),
                 "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png"),
                 "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png")}
        if u.path in files:
            name, ctype = files[u.path]
            data = remote(name) or local(name) or (local("dashboard.html") if name == "index.html" else None)
            if data:
                self.head(200, ctype)
                return self.wfile.write(data)
        self.send_json({"error": "tiada"}, 404)

    do_POST = do_GET


def main():
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    except OSError:
        print(f"Port {PORT} sudah digunakan - agent mungkin sudah berjalan.")
        return
    print(f"MieDash Agent ({NAME}) berjalan: http://{lan_ip()}:{PORT}")
    flag = os.path.join(os.path.expanduser("~"), ".miedash_setup_shown")
    if not os.path.exists(flag) and "--no-browser" not in sys.argv:
        try:
            open(flag, "w").close()
            threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{PORT}/setup")).start()
        except Exception:
            pass
    srv.serve_forever()


if __name__ == "__main__":
    main()
