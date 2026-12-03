# ⚡ PingPulse

A feather-light, zero-dependency Windows desktop utility for gamers and power users. Monitor real-time ping, jitter, packet loss, and live bandwidth from a sleek always-on-top HUD—with a built-in Lag Doctor and DNS Benchmark.

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square&logo=windows)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-10b981?style=flat-square)

---

## ✨ Features

- **Real-Time Telemetry:** Live Ping, Min/Avg/Max, Jitter, Packet Loss, and Download/Upload speed with a live telemetry graph.
- **Mini Gaming HUD (`—`):** Shrinks into a compact single-line pill with a live mini sparkline while you play.
- **Lag Doctor (`Diagnose`):** 3-point check (Local Gateway, ISP, Background Load) that tells you whether lag comes from your router, a background app, or your ISP.
- **DNS Speed Benchmark:** Benchmarks Cloudflare, Google, Quad9, AdGuard, and OpenDNS simultaneously to find your fastest server.
- **Active Network Apps:** Lists background apps with active internet connections so you can safely close bandwidth hogs (protected Windows system processes are hidden).
- **1-Click Flush DNS & Copy Report:** Refresh Windows DNS cache or copy a full diagnostics summary to your clipboard.
- **Customizable UI (`⚙`):** Change UI size (`Small` / `Normal` / `Large`), accent color (5 themes), ping speed, opacity, and graph visibility.
- **100% Pure Python & Safe:** Zero external dependencies, no admin rights required, and no telemetry sent anywhere.

---

## 🚀 Download & Run (No Python Required)

1. Go to the **[Releases](../../releases)** page on the right side of this repository.
2. Download **`PingPulse.exe`** from the latest release.
3. Double-click **`PingPulse.exe`** to launch.

---

## 🛠️ Run from Source

```bash
git clone [https://github.com/YOUR_USERNAME/PingPulse.git](https://github.com/YOUR_USERNAME/PingPulse.git)
cd PingPulse
python main.py