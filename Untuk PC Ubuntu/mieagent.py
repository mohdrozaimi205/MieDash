#!/usr/bin/env python3
"""MieDash Agent - hantar statistik laptop ke tablet & terima arahan (media, kunci PC).

Windows (Laptop L): jalankan MieDashAgent.exe
Linux   (Laptop D): python3 mieagent.py   (perlukan python3-psutil, playerctl)

Port: 5005. Buka http://localhost:5005/setup di laptop untuk lihat alamat tablet.
"""
import hashlib, html, json, os, platform, urllib.request, re, shutil, socket, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import psutil

PORT = 5005
IS_WIN = os.name == "nt"
VERSION = "2.4-ubuntu"
NAME = os.environ.get("MIEDASH_NAME") or ("Laptop L" if IS_WIN else "PC Ubuntu")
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


# ---------- Kipas & network (PC Ubuntu) ----------
NET = {"down": 0.0, "up": 0.0}
VIRTUAL = ("lo", "docker", "veth", "br-", "virbr", "wg", "tun", "tap")


def net_totals():
    d = u = 0
    for n, c in psutil.net_io_counters(pernic=True).items():
        if not n.startswith(VIRTUAL):
            d += c.bytes_recv
            u += c.bytes_sent
    return d, u


def net_loop():
    last, t0 = net_totals(), time.monotonic()
    while True:
        time.sleep(2)
        try:
            cur, t1 = net_totals(), time.monotonic()
            NET["down"] = max(0, cur[0] - last[0]) / (t1 - t0)
            NET["up"] = max(0, cur[1] - last[1]) / (t1 - t0)
            last, t0 = cur, t1
        except Exception:
            pass


def speed(b):
    return f"{b/1e6:.1f}MB" if b >= 1e6 else f"{b/1e3:.0f}KB"


def fans():
    """Senarai RPM semua kipas yang berpusing."""
    try:
        return [int(f.current) for g in psutil.sensors_fans().values() for f in g if f.current > 0]
    except Exception:
        return []


# ---------- Apps yang sedang berjalan ----------
HOME = os.path.expanduser("~")
SHARES = [HOME + "/.local/share", HOME + "/.local/share/flatpak/exports/share", "/usr/local/share", "/usr/share",
          "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
SIZES = ["128x128", "256x256", "96x96", "scalable", "64x64", "48x48@2x", "512x512", "48x48", "1024x1024", "32x32"]
MUSIC_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="12" fill="#e5484d"/>'
             b'<path d="M20 12l16-3v22a5 5 0 1 1-3-4.600V16l-10 2v16a5 5 0 1 1-3-4.600z" fill="#fff"/></svg>')
_ytm_icon = {"at": -1e9, "data": None}


def ytm_icon():
    """Ikon rasmi terus dari laman YouTube Music (cuba semula setiap 10 minit jika gagal)."""
    if not _ytm_icon["data"] and time.monotonic() - _ytm_icon["at"] > 600:
        _ytm_icon["at"] = time.monotonic()
        try:
            with urllib.request.urlopen(YTM_HOME + "img/favicon_144.png", timeout=4) as q:
                data = q.read(500000)
            if data.startswith(b"\x89PNG"):
                _ytm_icon["data"] = data
        except Exception:
            pass
    return _ytm_icon["data"]


_desk = {"at": 0.0, "map": {}}
_apps = {"at": 0.0, "list": []}


def read_desktop(path):
    """Baca bahagian [Desktop Entry] sahaja."""
    d, inside = {}, False
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    if inside:
                        break
                    inside = line == "[Desktop Entry]"
                elif inside and "=" in line:
                    k, v = line.split("=", 1)
                    d.setdefault(k.strip(), v.strip())
    except OSError:
        pass
    return d


def desktops():
    """id -> (nama, ikon) untuk semua apps yang dipasang (disimpan 60 saat)."""
    if _desk["map"] and time.monotonic() - _desk["at"] < 60:
        return _desk["map"]
    found = {}
    for share in SHARES:
        try:
            files = os.listdir(share + "/applications")
        except OSError:
            continue
        for fn in files:
            if fn.endswith(".desktop") and fn[:-8] not in found:
                d = read_desktop(f"{share}/applications/{fn}")
                hide = d.get("NoDisplay", "").lower() == "true" or d.get("Hidden", "").lower() == "true"
                found[fn[:-8]] = None if hide or not d.get("Name") else (d["Name"], d.get("Icon", ""))
    _desk.update(at=time.monotonic(), map=found)
    return found


def icon_file(name):
    if not name:
        return None
    if name.startswith("/"):
        return name if name.endswith((".png", ".svg")) and os.path.isfile(name) else None
    for share in SHARES:
        for theme in ("Yaru", "hicolor", "Adwaita"):
            for size in SIZES:
                for ext in (".png", ".svg"):
                    p = f"{share}/icons/{theme}/{size}/apps/{name}{ext}"
                    if os.path.isfile(p):
                        return p
    for p in (f"/usr/share/pixmaps/{name}", f"/usr/share/pixmaps/{name}.png", f"/usr/share/pixmaps/{name}.svg"):
        if p.endswith((".png", ".svg")) and os.path.isfile(p):
            return p
    return None


def unit_ids(cgroup):
    """Dapatkan id app daripada nama unit systemd yang GNOME / snap / flatpak beri."""
    ids = []
    for u in cgroup.strip().split("/"):
        u = re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), u)
        m = (re.match(r"app-(?:gnome-|flatpak-)?(.+?)-\d+\.scope$", u)
             or re.match(r"app-(?:gnome-|flatpak-)?(.+?)@[^@]*\.service$", u)
             or re.match(r"dbus-:[\d.]+-(.+?)@[^@]*\.service$", u))
        if m:
            ids.append(m.group(1))
        m = re.match(r"snap\.([^.]+)\.([^.]+?)-[0-9a-f-]{36}\.scope$", u)
        if m:
            ids.append(f"{m.group(1)}_{m.group(2)}")
    return ids


def running_apps():
    if time.monotonic() - _apps["at"] < 3 and _apps["at"]:
        return _apps["list"]
    known, uid, groups = desktops(), os.getuid(), set()
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat("/proc/" + pid).st_uid == uid:
                with open(f"/proc/{pid}/cgroup") as f:
                    groups.add(f.read())
        except OSError:
            continue
    out = {}
    for g in groups:
        for i in unit_ids(g):
            if known.get(i):
                out[i] = {"id": i, "name": known[i][0], "icon": bool(icon_file(known[i][1]))}
    if ytm_proc():
        out["ytmusic"] = {"id": "ytmusic", "name": "YouTube Music", "icon": True}
    _apps.update(at=time.monotonic(), list=sorted(out.values(), key=lambda a: a["name"].lower()))
    return _apps["list"]


# ---------- Kawal tetingkap (melalui sambungan GNOME kecil) ----------
EXT_ID = "miedash@abangmie"
EXT_META = {"uuid": EXT_ID, "name": "MieDash", "version-name": "1",
            "description": "Benarkan MieDash di tablet menunjuk, mengecilkan, membesarkan, menutup dan pin tetingkap.",
            "shell-version": ["46", "47", "48", "49", "50", "51"], "url": "https://github.com/mohdrozaimi205/MieDash"}
EXT_JS = """import Gio from 'gi://Gio';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const IFACE = `<node><interface name="org.abangmie.MieDash">
<method name="List"><arg type="s" direction="out"/></method>
<method name="Act"><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>`;

const isMax = w => typeof w.is_maximized === 'function' ? w.is_maximized() : w.get_maximized() === Meta.MaximizeFlags.BOTH;
// GNOME 49 ke atas: maximize()/unmaximize() tanpa parameter
const setMax = (w, on) => {
    const f = on ? 'maximize' : 'unmaximize';
    if (typeof w.is_maximized === 'function') w[f](); else w[f](Meta.MaximizeFlags.BOTH);
};

export default class MieDash extends Extension {
    enable() {
        this._bus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._bus.export(Gio.DBus.session, '/org/abangmie/MieDash');
    }

    disable() {
        this._bus?.unexport();
        this._bus = null;
    }

    _windows() {
        return global.get_window_actors().map(a => a.meta_window)
            .filter(w => w && !w.is_skip_taskbar() && [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG].includes(w.get_window_type()));
    }

    List() {
        const track = Shell.WindowTracker.get_default();
        return JSON.stringify(this._windows().map(w => ({
            id: w.get_id(), app: (track.get_window_app(w)?.get_id() ?? '').replace(/\\.desktop$/, ''),
            wm: w.get_wm_class() ?? '', title: w.get_title() ?? '', pid: w.get_pid(), used: w.get_user_time(),
            min: w.minimized, max: isMax(w), pin: w.is_above(), focus: w.has_focus(), canMax: w.can_maximize(),
        })));
    }

    Act(id, what) {
        const w = this._windows().find(x => x.get_id() === id);
        if (!w) return false;
        switch (what) {
        case 'show': Main.activateWindow(w); break;
        case 'min': w.minimize(); break;
        case 'max': if (w.minimized) w.unminimize(); setMax(w, true); Main.activateWindow(w); break;
        case 'unmax': setMax(w, false); break;
        case 'pin': w.make_above(); break;
        case 'unpin': w.unmake_above(); break;
        case 'close': w.delete(global.get_current_time()); break;
        default: return false;
        }
        return true;
    }
}
"""


def setup_extension():
    """Pasang & hidupkan sambungan. GNOME hanya memuatkannya selepas log keluar dan log masuk semula."""
    if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "") or not shutil.which("gsettings"):
        return
    folder = f"{HOME}/.local/share/gnome-shell/extensions/{EXT_ID}"
    for name, text in (("metadata.json", json.dumps(EXT_META, indent=2)), ("extension.js", EXT_JS)):
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    continue
        except OSError:
            pass
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    mark = os.path.join(DATA, "sambungan-siap")
    if os.path.exists(mark):   # jika pengguna mematikannya sendiri, jangan hidupkan semula
        return
    code, out = run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"])
    if code:
        return
    now = re.findall(r"'([^']+)'", out)
    if EXT_ID not in now:
        run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(now + [EXT_ID])])
    if EXT_ID in run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"])[1]:
        os.makedirs(DATA, exist_ok=True)
        open(mark, "w").close()


def shell_call(method, *args):
    """Panggil sambungan. None = belum aktif (atau skrin PC berkunci)."""
    code, out = run(["busctl", "--user", "--json=short", "call", "org.gnome.Shell", "/org/abangmie/MieDash",
                     "org.abangmie.MieDash", method, *args], timeout=2)
    try:
        return json.loads(out)["data"][0] if code == 0 else None
    except (ValueError, KeyError, IndexError):
        return None


def window_app(w):
    """Padankan satu tetingkap dengan id app dalam senarai Apps berjalan."""
    pr = ytm_proc()
    if pr and (w["pid"] == pr.pid or w["wm"].startswith("chrome-music.youtube.com")):
        return "ytmusic"
    known = desktops()
    if known.get(w["app"]):
        return w["app"]
    i = app_of_pid(w["pid"])
    if i:
        return i
    return next((k for k, v in known.items() if v and w["wm"] and w["wm"].lower() in (k.lower(), v[0].lower())), "")


def windows_of(app):
    raw = shell_call("List")
    if raw is None:
        return None
    ws = [w for w in json.loads(raw) if window_app(w) == app]
    ws.sort(key=lambda w: (w["focus"], w["used"]), reverse=True)
    return [{k: w[k] for k in ("id", "title", "min", "max", "pin", "canMax")} for w in ws]


def window_act(app, wid, what):
    ws = windows_of(app)
    if not ws or not wid.isdigit() or int(wid) not in [w["id"] for w in ws]:
        return False
    if what not in ("show", "min", "max", "unmax", "pin", "unpin", "close"):
        return False
    return shell_call("Act", "us", wid, what) is True


def disk_of(dev):
    """/dev/nvme0n1p2 -> nvme0n1 (disk fizikal bagi satu partition)."""
    name = os.path.basename(os.path.realpath(dev))
    path = os.path.realpath("/sys/class/block/" + name)
    return os.path.basename(os.path.dirname(path)) if os.path.exists(path + "/partition") else name


def disk_info():
    """Jumlah semua partition (C + D) pada disk dalaman yang sama dengan sistem."""
    try:
        parts = {}
        for q in psutil.disk_partitions():
            parts.setdefault(q.device, q.mountpoint)
        root = next((d for d, m in parts.items() if m == "/"), None)
        mounts = [m for d, m in parts.items() if root and disk_of(d) == disk_of(root)] or ["/"]
        used = total = 0
        for m in mounts:
            try:
                u = psutil.disk_usage(m)
            except OSError:
                continue
            used += u.used
            total += u.total
        return {"pct": round(used * 100 / total), "label": f"{used/1e9:.0f} / {total/1e9:.0f} GB"}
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
    f, temp = fans(), cpu_temp()
    kipas = f"Kipas {max(f)} RPM" if f else "Kipas: tiada sensor"
    return {
        "apps": running_apps(), "now": now_playing(), "fans": f, "net": {"down": round(NET["down"]), "up": round(NET["up"])},
        "name": NAME, "os": platform.system(), "host": socket.gethostname(), "v": VERSION,
        "cpu": {"pct": round(psutil.cpu_percent(None)), "label": kipas},
        "mem": {"pct": round(m.percent), "label": f"{m.used/2**30:.1f} / {-int(-m.total // 2**30)} GB"},
        "disk": disk_info(),
        "gpu": {"pct": None, "temp": temp, "label": f"↓{speed(NET['down'])} ↑{speed(NET['up'])}"}, "bat": b, "t": int(time.time()),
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


# ---------- YouTube Music (butang Play) ----------
DATA = os.path.join(os.path.expanduser("~"), ".local", "share", "miedash")
LINK_FILE = os.path.join(DATA, "lagu.txt")
YTM_PROFILE = os.path.join(DATA, "ytmusic")   # profil Chrome berasingan untuk muzik
YTM_HOME = "https://music.youtube.com/"
_ytm = {"at": 0.0}
_ytm_lock = threading.Lock()


def clean_link(text):
    """Tukar pautan YouTube / YouTube Music kepada pautan yang terus main. None jika tak sah."""
    try:
        u = urlparse(text.strip())
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme != "https":
        return None
    q = parse_qs(u.query)
    vid, lst = q.get("v", [""])[0], q.get("list", [""])[0]
    if host == "youtu.be":
        vid = u.path.strip("/")
    elif host not in ("music.youtube.com", "www.youtube.com", "youtube.com", "m.youtube.com"):
        return None
    ok = re.compile(r"[A-Za-z0-9_-]+").fullmatch
    parts = [f"{k}={v}" for k, v in (("v", vid), ("list", lst)) if v and ok(v)]
    return YTM_HOME + "watch?" + "&".join(parts) if parts else None


def saved_link():
    try:
        with open(LINK_FILE) as f:
            return f.read().strip() or None
    except OSError:
        return None


def save_link(link):
    os.makedirs(DATA, exist_ok=True)
    with open(LINK_FILE, "w") as f:
        f.write(link)


def ytm_proc():
    """Proses utama tetingkap YouTube Music MieDash, jika masih terbuka."""
    want = "--user-data-dir=" + YTM_PROFILE
    for pr in psutil.process_iter(["cmdline"]):
        c = pr.info["cmdline"] or []
        joined = " ".join(c)
        if want in joined and "--type=" not in joined and "chrome" in joined:
            return pr
    return None


def players():
    code, out = run(["playerctl", "-l"])
    return out.splitlines() if code == 0 else []


def ytm_player():
    pr = ytm_proc()
    if pr:
        for n in players():
            if n.endswith(f"instance{pr.pid}"):
                return n
    return None


def status(name):
    return run(["playerctl", "-p", name, "status"])[1]


def ytm_nudge():
    """Jika lagu dimuat tetapi tidak bermula sendiri, tekan main."""
    for _ in range(12):
        time.sleep(2)
        n = ytm_player()
        if n:
            if status(n) != "Playing":
                run(["playerctl", "-p", n, "play"])
            return


def ytm_open():
    chrome = shutil.which("google-chrome") or shutil.which("google-chrome-stable") or shutil.which("chromium")
    link = saved_link() or YTM_HOME
    if not chrome:
        return try_cmds([["xdg-open", link]])
    old = ytm_proc()
    if old:
        old.terminate()
        try:
            old.wait(4)
        except psutil.TimeoutExpired:
            old.kill()
    subprocess.Popen([chrome, "--user-data-dir=" + YTM_PROFILE, "--app=" + link, "--no-first-run",
                      "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    _ytm["at"] = time.monotonic()
    if saved_link():
        threading.Thread(target=ytm_nudge, daemon=True).start()
    return True


def play_button():
    """Kawal player aktif. Tiada player langsung -> buka YouTube Music."""
    with _ytm_lock:
        p = active_player()
        if p:
            return run(["playerctl", "-p", p["inst"], "pause" if p["play"] else "play"])[0] == 0
        if locked_video():
            return False
        pr = ytm_proc()
        if pr and (not saved_link() or time.monotonic() - _ytm["at"] < 25):
            return True   # masih memuat, atau pengguna sedang pilih lagu / log masuk
        return ytm_open()


def skip_button(a):
    """Lagu sebelum/seterusnya jika player boleh; jika tidak, undur/maju 10 saat."""
    p = active_player()
    how = p and player_caps(p)[0 if a == "prev" else 1]
    if how == "track":
        return run(["playerctl", "-p", p["inst"], "previous" if a == "prev" else "next"])[0] == 0
    if how == "seek":
        return run(["playerctl", "-p", p["inst"], "position", "10-" if a == "prev" else "10+"])[0] == 0
    return False


# ---------- Player aktif: YouTube, YouTube Music, Netflix, Stremio, VLC, dll. ----------
FIELDS = ("playerInstance", "status", "position", "mpris:length", "mpris:artUrl", "title", "artist", "xesam:url")
SEP = "\x1f"
META = SEP.join("{{%s}}" % k for k in FIELDS) + SEP + "."   # titik penutup: medan kosong di hujung tidak hilang
SITES = {"music.youtube.com": "YouTube Music", "youtube.com": "YouTube", "netflix.com": "Netflix", "stremio.com": "Stremio"}
_seen = {}          # player -> (sedang main?, masa terakhir ia mula main / muncul)
_seen_lock = threading.Lock()


def scan_players():
    """Baca semua player dan catat bila setiap satu mula main."""
    _, out = run(["playerctl", "-a", "metadata", "--format", META], timeout=1)
    rows = []
    for line in out.splitlines():
        c = line.split(SEP)
        if len(c) == len(FIELDS) + 1 and c[1] in ("Playing", "Paused"):
            rows.append({"inst": c[0], "play": c[1] == "Playing", "pos": c[2], "len": c[3], "artUrl": c[4],
                         "title": c[5], "artist": c[6], "url": c[7]})
    now = time.monotonic()
    with _seen_lock:
        for p in rows:
            old = _seen.get(p["inst"])
            at = now if old is None or (p["play"] and not old[0]) else old[1]
            _seen[p["inst"]] = (p["play"], at)
            p["at"] = at
        for gone in set(_seen) - {p["inst"] for p in rows}:
            del _seen[gone]
    return rows


def active_player():
    """Yang sedang main didahulukan; jika lebih satu, yang paling baru dimulakan."""
    return max(scan_players(), key=lambda p: (p["play"], p["at"]), default=None)


def app_of_pid(pid):
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            ids = unit_ids(f.read())
    except OSError:
        return None
    return next((i for i in ids if desktops().get(i)), None)


def player_source(p):
    """(id ikon, nama) app yang memiliki player ini."""
    m = re.search(r"instance(\d+)$", p["inst"])
    pr = ytm_proc() if m else None
    if pr and pr.pid == int(m.group(1)):
        return "ytmusic", "YouTube Music"
    host = (urlparse(p["url"]).hostname or "") if p["url"].startswith("http") else ""
    site = next((n for h, n in SITES.items() if host == h or host.endswith("." + h)), None)
    known, base = desktops(), p["inst"].split(".")[0].lower()
    i = app_of_pid(m.group(1)) if m else None
    if m and not i and pr and not site:   # Chrome tanpa app = tetingkap yang dibuka oleh agent
        return "ytmusic", "YouTube Music"
    if not i:
        i = next((k for k, v in known.items() if v and base in (k.lower(), k.lower().split(".")[-1], v[0].lower())), None)
    if not site and re.search(r"\bnetflix\b", p["title"], re.I):
        site = "Netflix"
    elif not site and p["title"].endswith(" - YouTube"):
        site = "YouTube"
    if site:
        i = next((k for k, v in known.items() if v and v[0].lower() == site.lower()), None) or i
    return i or "", site or (known[i][0] if i else base.capitalize())


def player_caps(p):
    """Apa yang butang sebelum/seterusnya boleh buat: "track", "seek" atau None."""
    _, out = run(["gdbus", "call", "--session", "--dest", "org.mpris.MediaPlayer2." + p["inst"],
                  "--object-path", "/org/mpris/MediaPlayer2", "--method", "org.freedesktop.DBus.Properties.GetAll",
                  "org.mpris.MediaPlayer2.Player"], timeout=1)
    can = lambda k: f"'{k}': <true>" in out
    # Netflix keluar ralat jika kedudukan video diubah dari luar, jadi jangan seek
    seek = "seek" if can("CanSeek") and p["len"].isdigit() and int(p["len"]) > 0 and player_source(p)[1] != "Netflix" else None
    return ("track" if can("CanGoPrevious") else seek, "track" if can("CanGoNext") else seek)


NETFLIX_ID = "netflix-electron_netflix-electron"


def setup_netflix():
    """App Netflix (snap) menyekat kawalan luar. Pelancar pengguna dengan id yang sama membuat ikon
    Netflix membuka netflix.com dalam tetingkap Chrome sendiri. Dibuat sekali sahaja; untuk kembali
    kepada app asal, padam ~/.local/share/applications/netflix-electron_netflix-electron.desktop"""
    mark, target = os.path.join(DATA, "netflix-siap"), f"{HOME}/.local/share/applications/{NETFLIX_ID}.desktop"
    snap = read_desktop(f"/var/lib/snapd/desktop/applications/{NETFLIX_ID}.desktop")
    chrome = shutil.which("google-chrome-stable") or shutil.which("google-chrome")
    if not snap or not chrome or os.path.exists(mark) or os.path.exists(target):
        return
    os.makedirs(DATA, exist_ok=True)
    icon = icon_file(snap.get("Icon", "")) or ""
    if icon:   # salin supaya ikon kekal walaupun snap dikemas kini
        copy = os.path.join(DATA, "netflix-ikon" + os.path.splitext(icon)[1])
        shutil.copyfile(icon, copy)
        icon = copy
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Netflix\nComment=Netflix (boleh dikawal dari MieDash)\n"
                f"Exec={chrome} --user-data-dir={DATA}/netflix --app=https://www.netflix.com/ --no-first-run --no-default-browser-check\n"
                f"Icon={icon}\nTerminal=false\nCategories=AudioVideo;Video;\nStartupWMClass=chrome-www.netflix.com__-Default\n")
    open(mark, "w").close()
    _desk["map"] = {}


def locked_video():
    """App Netflix yang sedang berbunyi tetapi tidak membenarkan kawalan luar."""
    _, out = run(["pactl", "--format=json", "list", "sink-inputs"], timeout=1)
    try:
        for x in json.loads(out or "[]"):
            i = app_of_pid(x.get("properties", {}).get("application.process.id", "0"))
            if i and "netflix" in i.lower() and not x.get("corked"):
                return i
    except (ValueError, AttributeError):
        pass
    return None


# ---------- Lagu yang sedang main ----------
_art = {"key": "", "path": ""}


def now_playing():
    p = active_player()
    if not p or not p["play"]:
        i = locked_video()
        if i:
            return {"title": desktops()[i][0], "artist": "", "play": True, "locked": True, "pos": 0, "len": 0, "art": "",
                    "src": desktops()[i][0], "srcId": i, "prev": None, "next": None}
    if not p:
        return None
    sec = lambda v: int(v) / 1e6 if v.isdigit() else 0
    src_id, src = player_source(p)
    u = urlparse(p["artUrl"])
    path = urllib.request.url2pathname(u.path) if u.scheme == "file" else p["artUrl"] if u.scheme == "https" else ""
    ok = path.startswith("https:") or (path and os.path.isfile(path))
    key = hashlib.sha1((p["artUrl"] + p["title"]).encode()).hexdigest()[:12] if ok else ""
    _art.update(key=key, path=path)
    prev, nxt = player_caps(p)
    return {"title": p["title"] or src, "artist": p["artist"], "play": p["play"], "pos": round(sec(p["pos"]), 1),
            "len": round(sec(p["len"]), 1), "art": key, "src": src, "srcId": src_id, "prev": prev, "next": nxt}


def art_image(key):
    """Gambar album lagu semasa sahaja, dan hanya jika ia memang fail gambar."""
    if not key or key != _art["key"]:
        return None
    try:
        if _art["path"].startswith("https:"):
            with urllib.request.urlopen(_art["path"], timeout=4) as f:
                data = f.read(5_000_000)
        else:
            with open(_art["path"], "rb") as f:
                data = f.read(5_000_000)
    except (OSError, ValueError):
        return None
    for magic, kind in ((b"\x89PNG", "png"), (b"\xff\xd8", "jpeg"), (b"RIFF", "webp")):
        if data.startswith(magic):
            return data, "image/" + kind
    return None


def linux_cmd(a):
    if a == "play":
        return play_button()
    if a in ("prev", "next"):
        return skip_button(a)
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
<div>Masukkan alamat ini dalam Tetapan dashboard di tablet.</div><form method="post" action="/lagu" style="margin:34px auto 20px;max-width:560px">
<label for="l">Lagu untuk butang Play (tampal pautan YouTube Music)</label>
<input id="l" name="link" value="%LINK%" placeholder="https://music.youtube.com/playlist?list=..." style="box-sizing:border-box;width:100%;font:16px system-ui;padding:13px;margin:10px 0;border:0;border-radius:10px">
<button style="font:700 17px system-ui;padding:12px 28px;border:0;border-radius:10px;background:#5cc8f0;color:#0f1d33;cursor:pointer">Simpan</button>
<p role="status">%MSG%</p></form><small>Port 5005 · versi %V%</small></div></html>"""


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
        if u.path == "/win":
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            ok = window_act(q.get("app", ""), q.get("id", ""), q["do"]) if "do" in q else True
            if "do" in q:
                time.sleep(.35)   # beri masa animasi tetingkap
            ws = windows_of(q.get("app", ""))
            return self.send_json({"ok": ok, "ready": ws is not None, "windows": ws or []})
        if u.path == "/art":
            a = art_image(parse_qs(u.query).get("k", [""])[0])
            if a:
                self.head(200, a[1])
                return self.wfile.write(a[0])
            return self.send_json({"error": "tiada"}, 404)
        if u.path == "/icon":
            i = parse_qs(u.query).get("id", [""])[0]
            if i == "ytmusic":
                data = ytm_icon()
                self.head(200, "image/png" if data else "image/svg+xml")
                return self.wfile.write(data or MUSIC_SVG)
            p = icon_file((desktops().get(i) or ("", ""))[1])
            if p:
                with open(p, "rb") as f:
                    data = f.read()
                self.head(200, "image/svg+xml" if p.endswith(".svg") else "image/png")
                return self.wfile.write(data)
            return self.send_json({"error": "tiada"}, 404)
        if u.path == "/ping":
            return self.send_json({"app": "miedash", "name": NAME, "v": VERSION})
        if u.path == "/setup":
            return self.setup_page()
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

    def setup_page(self, msg=""):
        self.head(200, "text/html")
        self.wfile.write(SETUP.replace("%NAME%", NAME).replace("%IP%", lan_ip()).replace("%V%", VERSION)
                         .replace("%LINK%", html.escape(saved_link() or "", quote=True)).replace("%MSG%", msg).encode())

    def do_POST(self):
        if urlparse(self.path).path != "/lagu":
            return self.do_GET()
        n = min(int(self.headers.get("Content-Length") or 0), 4096)
        link = clean_link(parse_qs(self.rfile.read(n).decode("utf-8", "replace")).get("link", [""])[0])
        if not link:
            return self.setup_page("Pautan tidak sah. Salin pautan lagu atau playlist dari YouTube Music.")
        save_link(link)
        self.setup_page("Disimpan. Tekan Play di tablet untuk main.")


def watch_self():
    """Bila fail ini dikemas kini, hidupkan semula agent sendiri (tak perlu restart PC)."""
    me = os.path.abspath(__file__)
    start = last = os.path.getmtime(me)
    while True:
        time.sleep(5)
        try:
            now = os.path.getmtime(me)
            if now != start and now == last:
                with open(me, encoding="utf-8") as f:
                    compile(f.read(), me, "exec")
                os.execv(sys.executable, [sys.executable, me] + sys.argv[1:])
            last = now
        except Exception:
            pass


def main():
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    except OSError:
        print(f"Port {PORT} sudah digunakan - agent mungkin sudah berjalan.")
        return
    threading.Thread(target=net_loop, daemon=True).start()
    try:
        setup_netflix()
        setup_extension()
    except OSError:
        pass
    threading.Thread(target=watch_self, daemon=True).start()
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
