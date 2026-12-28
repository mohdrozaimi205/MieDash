# MieDash

Dashboard tablet (jam, cuaca, apps berjalan, kalendar) yang bersambung dengan **Laptop L** (Windows) dan **Laptop D** (Cutefish) melalui WiFi rumah.

| Bahagian | Fungsi |
|---|---|
| `app/` | APK Android (WebView penuh skrin, landskap, skrin sentiasa hidup) |
| `web/dashboard.html` | Dashboard — satu sumber untuk APK dan versi web |
| `agent/mieagent.py` | Agent laptop: hantar CPU/RAM/GPU, terima arahan media & Kunci PC (port 5005) |
| `agent/pasang-linux.sh` | Pemasang agent untuk Laptop D |
| `Untuk PC Ubuntu/` | Agent PC Ubuntu: tambah kipas, network, storan & butang Play → YouTube Music (`bash pasang-ubuntu.sh`) |

Versi semasa ada dalam fail `VERSION`. Setiap push ke `main`, GitHub Actions bina `MieDash.apk`, `MieDashAgent.exe` dan `MieDashAgent-LaptopD.zip` ke **Releases**.

Versi web: buka `http://ALAMAT-LAPTOP:5005` dalam Chrome tablet.

## Cara terbitkan update
1. Ubah `web/dashboard.html` (naikkan `const VER`) — tablet & web app terus dapat bila dibuka semula.
2. Jika APK berubah: bina APK bertandatangan, letak sebagai `web/MieDash.apk`, naikkan `versionCode`/`versionName` dalam `web/version.json` dan fail `VERSION`.
3. Push ke `main`. App di tablet akan keluarkan kotak **Versi baru tersedia → Kemas kini**.

## Tandatangan APK
Mulai v2.1, APK ditandatangani dengan kunci `MieDash-kunci.p12` (disimpan peribadi oleh pemilik, bukan dalam repo ini). Guna kunci yang sama untuk setiap versi, supaya tablet boleh kemas kini tanpa padam app.
