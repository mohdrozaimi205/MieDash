# MieDash

Dashboard tablet (jam, cuaca, to-do, kalendar) yang bersambung dengan **Laptop L** (Windows) dan **Laptop D** (Cutefish) melalui WiFi rumah.

| Bahagian | Fungsi |
|---|---|
| `app/` | APK Android (WebView penuh skrin, landskap, skrin sentiasa hidup) |
| `web/dashboard.html` | Dashboard — satu sumber untuk APK dan versi web |
| `agent/mieagent.py` | Agent laptop: hantar CPU/RAM/GPU, terima arahan media & Kunci PC (port 5005) |
| `agent/pasang-linux.sh` | Pemasang agent untuk Laptop D |

Versi semasa ada dalam fail `VERSION`. Setiap push ke `main`, GitHub Actions bina `MieDash.apk`, `MieDashAgent.exe` dan `MieDashAgent-LaptopD.zip` ke **Releases**.

Versi web: buka `http://ALAMAT-LAPTOP:5005` dalam Chrome tablet.
