import tkinter as tk
import subprocess
import threading
import re
import time
import csv
import io
import json
import os
import ctypes
from collections import deque, Counter

# Enable crystal-clear High-DPI text rendering on Windows 10/11
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

DEFAULT_SERVERS = [
    ("Cloudflare", "1.1.1.1"),
    ("Google", "8.8.8.8"),
    ("Quad9", "9.9.9.9"),
    ("AdGuard", "94.140.14.14"),
    ("OpenDNS", "208.67.222.222"),
]

PROTECTED_PROCS = {
    "system", "idle", "svchost.exe", "lsass.exe", "csrss.exe",
    "wininit.exe", "services.exe", "explorer.exe", "dwm.exe",
    "smss.exe", "winlogon.exe", "fontdrvhost.exe", "python.exe",
    "pythonw.exe", "pingpulse.exe", "memory compression"
}

# --- MODERN OBSIDIAN DESIGN SYSTEM ---
BG_BASE = "#090d16"
BG_CARD = "#111827"
BG_WELL = "#0c1220"
BG_HOVER = "#1e293b"
BORDER = "#1f2937"
BORDER_BRIGHT = "#334155"

TEXT_PRIMARY = "#f8fafc"
TEXT_SECONDARY = "#94a3b8"
TEXT_MUTED = "#64748b"

ACCENT_CYAN = "#38bdf8"
ACCENT_VIOLET = "#a78bfa"
ACCENT_AMBER = "#f59e0b"
ACCENT_GREEN = "#10b981"
ACCENT_RED = "#f43f5e"

ACCENT_THEMES = {
    "Cyan":    {"accent": "#38bdf8", "tint": "#0e2238", "hover": "#7dd3fc", "btn_fg": "#05131f"},
    "Emerald": {"accent": "#10b981", "tint": "#0b2e26", "hover": "#34d399", "btn_fg": "#051912"},
    "Violet":  {"accent": "#a78bfa", "tint": "#1f1738", "hover": "#c4b5fd", "btn_fg": "#120c24"},
    "Amber":   {"accent": "#f59e0b", "tint": "#30220a", "hover": "#fbbf24", "btn_fg": "#1a1103"},
    "Rose":    {"accent": "#f43f5e", "tint": "#36111c", "hover": "#fb7185", "btn_fg": "#ffffff"},
}

SIZE_PRESETS = {
    "Small": 0.86,
    "Normal": 1.00,
    "Large": 1.15,
}

INTERVAL_PRESETS = [0.5, 1.0, 2.0]
OPACITY_LEVELS = [1.00, 0.92, 0.80, 0.65]

CONFIG_DIR = os.path.join(os.getenv("APPDATA", os.path.expanduser("~")), "PingPulse")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


def format_speed(bps):
    if bps < 1024 * 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{bps / (1024 * 1024):.1f} MB/s"


def detect_gateway():
    """Auto-detect active router or USB/hotspot gateway (language-independent)."""
    try:
        res = subprocess.run(
            ["route", "print", "0.0.0.0"],
            capture_output=True, text=True, timeout=3,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        for line in res.stdout.splitlines():
            m = re.match(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)\s+", line)
            if m and m.group(1) != "0.0.0.0":
                return m.group(1)
    except Exception:
        pass
    return "192.168.1.1"


def ping_host(host, count=1, timeout_ms=1000):
    """Run Windows ping and parse reply ms values across any Windows language."""
    try:
        res = subprocess.run(
            ["ping", "-n", str(count), "-w", str(timeout_ms), host],
            capture_output=True, text=True, timeout=count * 2 + 3,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        times = []
        for line in res.stdout.splitlines():
            if "ttl=" in line.lower():
                m = re.search(r"[=<]\s*(\d+)\s*ms", line, re.IGNORECASE)
                if m:
                    times.append(int(m.group(1)))
        return times
    except Exception:
        return []


def get_net_bytes():
    try:
        res = subprocess.run(
            ["netstat", "-e"],
            capture_output=True, text=True, timeout=2,
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        for line in res.stdout.splitlines():
            m = re.search(r"(\d+)\s+(\d+)", line)
            if m:
                return int(m.group(1)), int(m.group(2))
    except Exception:
        pass
    return None, None


class PingPulseApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PingPulse")
        self.root.overrideredirect(True)
        self.root.configure(bg=BG_BASE)

        # Load saved settings
        self.config = self.load_config()
        self.pinned = self.config.get("pinned", True)
        self.opacity_idx = self.config.get("opacity_idx", 1) % len(OPACITY_LEVELS)
        self.size_name = self.config.get("size_name", "Normal")
        if self.size_name not in SIZE_PRESETS:
            self.size_name = "Normal"
        self.accent_name = self.config.get("accent_name", "Cyan")
        if self.accent_name not in ACCENT_THEMES:
            self.accent_name = "Cyan"
        self.ping_interval = self.config.get("ping_interval", 1.0)
        if self.ping_interval not in INTERVAL_PRESETS:
            self.ping_interval = 1.0
        self.show_graph = self.config.get("show_graph", True)

        self.custom_servers = self.config.get("custom_servers", [])
        self.current_name = self.config.get("server_name", "Cloudflare")
        self.current_host = self.config.get("server_host", "1.1.1.1")
        self.start_x = self.config.get("x", 60)
        self.start_y = self.config.get("y", 60)

        self._apply_theme_vars()

        self.root.attributes("-topmost", self.pinned)
        self.root.attributes("-alpha", OPACITY_LEVELS[self.opacity_idx])

        # Runtime state
        self.gateway_ip = "192.168.1.1"
        self.ping_history = deque(maxlen=40)
        self.running = True
        self.mini_mode = False
        self.active_panel = None  # None, "diagnose", "targets", "dns", "apps", "settings"
        self.confirm_kill_proc = None
        self.pulse_bright = True
        self.status_color = ACCENT_GREEN

        self.last_ms = None
        self.last_avg = None
        self.last_min = None
        self.last_max = None
        self.last_jitter = 0
        self.last_loss = 0
        self.last_dl_bps = 0.0
        self.last_ul_bps = 0.0
        self.dl_text = "0 KB/s"
        self.ul_text = "0 KB/s"
        self.last_verdict = "Not run yet"

        self.offset_x = 0
        self.offset_y = 0
        self.graph = None

        # Outer shell with crisp 1px border
        self.shell = tk.Frame(
            self.root, bg=BG_BASE,
            highlightbackground=BORDER_BRIGHT, highlightthickness=1
        )
        self.shell.pack(fill="both", expand=True)

        # Smooth drag anywhere except buttons/inputs
        self.root.bind("<Button-1>", self.start_move)
        self.root.bind("<B1-Motion>", self.do_move)

        self._build_mini_ui()
        self._build_full_ui()
        self.full_frame.pack(fill="both", expand=True)

        self.root.geometry(f"+{self.start_x}+{self.start_y}")
        self._apply_win11_style()
        self._fit_window(self.start_x, self.start_y)

        # Background initialization & workers
        self._animate_pulse()
        threading.Thread(target=self._init_gateway, daemon=True).start()
        threading.Thread(target=self.ping_loop, daemon=True).start()
        threading.Thread(target=self.traffic_loop, daemon=True).start()

    def _init_gateway(self):
        self.gateway_ip = detect_gateway()

    def _apply_theme_vars(self):
        self.scale = SIZE_PRESETS[self.size_name]
        theme = ACCENT_THEMES[self.accent_name]
        self.accent = theme["accent"]
        self.accent_tint = theme["tint"]
        self.accent_hover = theme["hover"]
        self.accent_btn_fg = theme["btn_fg"]

    def fs(self, base):
        return max(6, int(round(base * self.scale)))

    def px(self, base):
        return max(1, int(round(base * self.scale)))

    # ---------------- LIVE UI REBUILD (FOR SIZE / COLOR / GRAPH) ----------------
    def _rebuild_ui(self, reopen_panel=None):
        x, y = self.root.winfo_x(), self.root.winfo_y()
        self._apply_theme_vars()

        for w in self.shell.winfo_children():
            w.destroy()

        self.graph = None
        self.active_panel = None
        self._build_mini_ui()
        self._build_full_ui()

        if self.mini_mode:
            self.mini_frame.pack(fill="both", expand=True)
        else:
            self.full_frame.pack(fill="both", expand=True)

        self._sync_ui_from_state()

        if not self.mini_mode and reopen_panel:
            self.toggle_panel(reopen_panel)
        else:
            self._fit_window(x, y)

        self._apply_win11_style()

    def _sync_ui_from_state(self):
        self.update_traffic_ui()
        if self.ping_history:
            self.update_ping_ui(self.last_ms)

    # ---------------- WINDOWS 11 NATIVE POLISH ----------------
    def _apply_win11_style(self):
        try:
            self.root.update_idletasks()
            hwnd = self.root.winfo_id()
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(ctypes.c_int(2)), 4)
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass

    def _fit_window(self, x=None, y=None):
        self.root.update_idletasks()
        if x is None:
            x = self.root.winfo_x()
        if y is None:
            y = self.root.winfo_y()
        if self.mini_mode:
            w = max(self.px(295), self.shell.winfo_reqwidth())
            h = self.shell.winfo_reqheight()
        else:
            w = max(self.px(416), self.shell.winfo_reqwidth())
            h = self.shell.winfo_reqheight()
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    # ---------------- CONFIG ----------------
    def load_config(self):
        try:
            if os.path.exists(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def save_config(self):
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            data = {
                "x": self.root.winfo_x(),
                "y": self.root.winfo_y(),
                "pinned": self.pinned,
                "opacity_idx": self.opacity_idx,
                "size_name": self.size_name,
                "accent_name": self.accent_name,
                "ping_interval": self.ping_interval,
                "show_graph": self.show_graph,
                "server_name": self.current_name,
                "server_host": self.current_host,
                "custom_servers": self.custom_servers[-3:],
            }
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    # ---------------- MINI GAMING HUD ----------------
    def _build_mini_ui(self):
        self.mini_frame = tk.Frame(self.shell, bg=BG_BASE)

        inner = tk.Frame(self.mini_frame, bg=BG_BASE)
        inner.pack(fill="x", padx=self.px(10), pady=self.px(7))

        dot_s = self.px(10)
        self.mini_dot = tk.Canvas(inner, width=dot_s, height=dot_s, bg=BG_BASE, highlightthickness=0)
        self.mini_dot.pack(side="left", padx=(0, self.px(6)))
        self.mini_dot_id = self.mini_dot.create_oval(
            self.px(2), self.px(2), dot_s - self.px(2), dot_s - self.px(2),
            fill=self.status_color, outline=""
        )

        self.mini_ping_lbl = tk.Label(
            inner, text="-- ms", fg=self.status_color, bg=BG_BASE,
            font=("Consolas", self.fs(11), "bold")
        )
        self.mini_ping_lbl.pack(side="left", padx=(0, self.px(8)))

        self.mini_spark_w = self.px(54)
        self.mini_spark_h = self.px(18)
        self.mini_spark = tk.Canvas(
            inner, width=self.mini_spark_w, height=self.mini_spark_h,
            bg=BG_CARD, highlightthickness=0
        )
        self.mini_spark.pack(side="left", padx=(0, self.px(8)))

        self.mini_net_lbl = tk.Label(
            inner, text="↓ 0 KB/s", fg=self.accent, bg=BG_BASE,
            font=("Consolas", self.fs(8))
        )
        self.mini_net_lbl.pack(side="left", padx=(0, self.px(8)))

        self._icon_btn(inner, "✕", self.close_app, hover_fg=ACCENT_RED).pack(side="right")
        self._icon_btn(inner, "▢", self.toggle_mini_mode, fg=self.accent).pack(side="right", padx=(0, 2))

    # ---------------- FULL PRO UI ----------------
    def _build_full_ui(self):
        self.full_frame = tk.Frame(self.shell, bg=BG_BASE)
        pad_outer = self.px(14)

        # 1) TOP HEADER BAR
        header = tk.Frame(self.full_frame, bg=BG_BASE)
        header.pack(fill="x", padx=pad_outer, pady=(self.px(10), self.px(6)))

        brand = tk.Frame(header, bg=BG_BASE)
        brand.pack(side="left")

        p_size = self.px(12)
        self.pulse_dot = tk.Canvas(brand, width=p_size, height=p_size, bg=BG_BASE, highlightthickness=0)
        self.pulse_dot.pack(side="left", padx=(0, self.px(6)))
        self.pulse_halo_id = self.pulse_dot.create_oval(1, 1, p_size - 1, p_size - 1, fill="#0b2e26", outline="")
        self.pulse_core_id = self.pulse_dot.create_oval(
            self.px(3), self.px(3), p_size - self.px(3), p_size - self.px(3),
            fill=self.status_color, outline=""
        )

        tk.Label(
            brand, text="PINGPULSE", fg=TEXT_PRIMARY, bg=BG_BASE,
            font=("Segoe UI", self.fs(9), "bold")
        ).pack(side="left")

        self.target_pill = tk.Label(
            brand, text=f" {self.current_name} ", fg=self.accent, bg=BG_CARD,
            font=("Segoe UI", self.fs(8)), padx=self.px(5), pady=1
        )
        self.target_pill.pack(side="left", padx=(self.px(8), 0))

        ctrl = tk.Frame(header, bg=BG_BASE)
        ctrl.pack(side="right")

        self.settings_btn = tk.Button(
            ctrl, text="⚙", command=lambda: self.toggle_panel("settings"),
            fg=TEXT_SECONDARY, bg=BG_BASE,
            activebackground=BG_HOVER, activeforeground=self.accent,
            bd=0, padx=self.px(5), pady=1, font=("Segoe UI", self.fs(9)), cursor="hand2"
        )
        self.settings_btn.pack(side="left", padx=(0, 2))

        self.pin_btn = tk.Button(
            ctrl, text="PIN", command=self.toggle_pin,
            fg=self.accent if self.pinned else TEXT_MUTED,
            bg=self.accent_tint if self.pinned else BG_BASE,
            activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
            bd=0, padx=self.px(6), pady=1, font=("Segoe UI", self.fs(7), "bold"), cursor="hand2"
        )
        self.pin_btn.pack(side="left", padx=(0, 3))

        self._icon_btn(ctrl, "◐", self.cycle_opacity).pack(side="left", padx=1)
        self._icon_btn(ctrl, "—", self.toggle_mini_mode).pack(side="left", padx=1)
        self._icon_btn(ctrl, "✕", self.close_app, hover_fg=ACCENT_RED).pack(side="left", padx=(1, 0))

        # 2) HERO LATENCY CARD
        hero_card = tk.Frame(
            self.full_frame, bg=BG_CARD,
            highlightbackground=BORDER, highlightthickness=1
        )
        hero_card.pack(fill="x", padx=pad_outer, pady=(0, self.px(8)))

        hero_in = tk.Frame(hero_card, bg=BG_CARD)
        hero_in.pack(fill="x", padx=self.px(14), pady=self.px(10))

        left_hero = tk.Frame(hero_in, bg=BG_CARD)
        left_hero.pack(side="left")

        num_row = tk.Frame(left_hero, bg=BG_CARD)
        num_row.pack(anchor="w")

        self.ping_num_lbl = tk.Label(
            num_row, text="--", fg=ACCENT_GREEN, bg=BG_CARD,
            font=("Consolas", self.fs(28), "bold")
        )
        self.ping_num_lbl.pack(side="left")

        self.ping_unit_lbl = tk.Label(
            num_row, text=" ms", fg=TEXT_MUTED, bg=BG_CARD,
            font=("Segoe UI", self.fs(10), "bold")
        )
        self.ping_unit_lbl.pack(side="left", anchor="s", pady=(0, self.px(6)))

        self.host_sub_lbl = tk.Label(
            left_hero, text=f"Target: {self.current_host}", fg=TEXT_MUTED,
            bg=BG_CARD, font=("Consolas", self.fs(8))
        )
        self.host_sub_lbl.pack(anchor="w")

        right_hero = tk.Frame(hero_in, bg=BG_CARD)
        right_hero.pack(side="right", fill="y")

        self.status_badge = tk.Label(
            right_hero, text="● CONNECTING", fg=TEXT_SECONDARY, bg=BG_WELL,
            font=("Segoe UI", self.fs(7), "bold"), padx=self.px(8), pady=self.px(2)
        )
        self.status_badge.pack(anchor="e")

        net_box = tk.Frame(right_hero, bg=BG_CARD)
        net_box.pack(anchor="e", pady=(self.px(10), 0))

        self.dl_lbl = tk.Label(
            net_box, text="↓ 0 KB/s", fg=self.accent, bg=BG_CARD,
            font=("Consolas", self.fs(8), "bold")
        )
        self.dl_lbl.pack(anchor="e")

        self.ul_lbl = tk.Label(
            net_box, text="↑ 0 KB/s", fg=ACCENT_VIOLET, bg=BG_CARD,
            font=("Consolas", self.fs(8))
        )
        self.ul_lbl.pack(anchor="e")

        # 3) THREE KPI METRIC CARDS (AVG | JITTER | LOSS)
        kpi_row = tk.Frame(self.full_frame, bg=BG_BASE)
        kpi_row.pack(fill="x", padx=pad_outer, pady=(0, self.px(8)))
        for col in range(3):
            kpi_row.columnconfigure(col, weight=1, uniform="kpi")

        self.kpi_avg_val, self.kpi_avg_sub = self._make_kpi_card(kpi_row, 0, "AVERAGE", "-- ms", "min -- / max --")
        self.kpi_jit_val, self.kpi_jit_sub = self._make_kpi_card(kpi_row, 1, "JITTER", "-- ms", "Stability")
        self.kpi_loss_val, self.kpi_loss_sub = self._make_kpi_card(kpi_row, 2, "PACKET LOSS", "0%", "0 / 0 ok")

        # 4) TELEMETRY GRAPH CARD (OPTIONAL VIA SETTINGS)
        if self.show_graph:
            graph_card = tk.Frame(
                self.full_frame, bg=BG_CARD,
                highlightbackground=BORDER, highlightthickness=1
            )
            graph_card.pack(fill="x", padx=pad_outer, pady=(0, self.px(10)))

            g_hdr = tk.Frame(graph_card, bg=BG_CARD)
            g_hdr.pack(fill="x", padx=self.px(10), pady=(self.px(7), self.px(3)))

            tk.Label(
                g_hdr, text="LIVE TELEMETRY", fg=TEXT_MUTED, bg=BG_CARD,
                font=("Segoe UI", self.fs(7), "bold")
            ).pack(side="left")

            g_btns = tk.Frame(g_hdr, bg=BG_CARD)
            g_btns.pack(side="right")

            self.reset_btn = tk.Button(
                g_btns, text="Reset", command=self.reset_stats,
                fg=TEXT_SECONDARY, bg=BG_WELL, activebackground=BG_HOVER,
                activeforeground=TEXT_PRIMARY, bd=0, padx=self.px(7), pady=1,
                font=("Segoe UI", self.fs(7)), cursor="hand2"
            )
            self.reset_btn.pack(side="left", padx=(0, self.px(5)))

            self.copy_btn = tk.Button(
                g_btns, text="Copy Report", command=self.copy_report,
                fg=TEXT_SECONDARY, bg=BG_WELL, activebackground=BG_HOVER,
                activeforeground=TEXT_PRIMARY, bd=0, padx=self.px(7), pady=1,
                font=("Segoe UI", self.fs(7)), cursor="hand2"
            )
            self.copy_btn.pack(side="left")

            self.graph = tk.Canvas(
                graph_card, height=self.px(64), bg=BG_WELL, highlightthickness=0
            )
            self.graph.pack(fill="x", padx=self.px(8), pady=(0, self.px(8)))
            self.graph.bind("<Configure>", lambda e: self.draw_graph())
        else:
            self.graph = None
            self.copy_btn = None

        # 5) SEGMENTED ACTION DOCK
        dock = tk.Frame(self.full_frame, bg=BG_BASE)
        dock.pack(fill="x", padx=pad_outer, pady=(0, self.px(12)))

        self.tab_buttons = {}
        self.tab_buttons["diagnose"] = self._make_tab_btn(dock, "Diagnose", lambda: self.toggle_panel("diagnose"))
        self.tab_buttons["diagnose"].pack(side="left", padx=(0, self.px(5)))

        self.tab_buttons["targets"] = self._make_tab_btn(dock, "Targets", lambda: self.toggle_panel("targets"))
        self.tab_buttons["targets"].pack(side="left", padx=(0, self.px(5)))

        self.tab_buttons["dns"] = self._make_tab_btn(dock, "DNS", lambda: self.toggle_panel("dns"))
        self.tab_buttons["dns"].pack(side="left", padx=(0, self.px(5)))

        self.tab_buttons["apps"] = self._make_tab_btn(dock, "Apps", lambda: self.toggle_panel("apps"))
        self.tab_buttons["apps"].pack(side="left", padx=(0, self.px(5)))

        self.flush_btn = tk.Button(
            dock, text="⚡ Flush DNS", command=self.flush_dns,
            fg=self.accent_btn_fg, bg=self.accent, activebackground=self.accent_hover,
            activeforeground=self.accent_btn_fg, bd=0, padx=self.px(9), pady=self.px(4),
            font=("Segoe UI", self.fs(8), "bold"), cursor="hand2"
        )
        self.flush_btn.pack(side="right")

        # 6) EXPANDABLE PRO DRAWER
        self.drawer = tk.Frame(
            self.full_frame, bg=BG_CARD,
            highlightbackground=BORDER, highlightthickness=1
        )

    def _make_kpi_card(self, parent, col, title, val_text, sub_text):
        pad_l = 0 if col == 0 else self.px(4)
        pad_r = 0 if col == 2 else self.px(4)
        card = tk.Frame(
            parent, bg=BG_CARD,
            highlightbackground=BORDER, highlightthickness=1
        )
        card.grid(row=0, column=col, sticky="nsew", padx=(pad_l, pad_r))

        tk.Label(
            card, text=title, fg=TEXT_MUTED, bg=BG_CARD,
            font=("Segoe UI", self.fs(7), "bold")
        ).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 0))

        val_lbl = tk.Label(
            card, text=val_text, fg=TEXT_PRIMARY, bg=BG_CARD,
            font=("Consolas", self.fs(11), "bold")
        )
        val_lbl.pack(anchor="w", padx=self.px(8), pady=(1, 0))

        sub_lbl = tk.Label(
            card, text=sub_text, fg=TEXT_MUTED, bg=BG_CARD,
            font=("Segoe UI", self.fs(7))
        )
        sub_lbl.pack(anchor="w", padx=self.px(8), pady=(0, self.px(6)))

        return val_lbl, sub_lbl

    def _icon_btn(self, parent, text, cmd, fg=TEXT_SECONDARY, hover_fg=TEXT_PRIMARY):
        btn = tk.Button(
            parent, text=text, command=cmd, fg=fg, bg=BG_BASE,
            activebackground=BG_HOVER, activeforeground=hover_fg,
            bd=0, padx=self.px(5), pady=1, font=("Segoe UI", self.fs(9), "bold"), cursor="hand2"
        )
        btn.bind("<Enter>", lambda e: btn.config(bg=BG_HOVER, fg=hover_fg))
        btn.bind("<Leave>", lambda e: btn.config(bg=BG_BASE, fg=fg))
        return btn

    def _make_tab_btn(self, parent, text, cmd):
        return tk.Button(
            parent, text=text, command=cmd, fg=TEXT_SECONDARY, bg=BG_CARD,
            activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
            bd=0, padx=self.px(9), pady=self.px(4), font=("Segoe UI", self.fs(8), "bold"), cursor="hand2"
        )

    def _update_tab_styles(self):
        for key, btn in self.tab_buttons.items():
            if self.active_panel == key:
                btn.config(bg=self.accent_tint, fg=self.accent)
            else:
                btn.config(bg=BG_CARD, fg=TEXT_SECONDARY)

        if self.active_panel == "settings":
            self.settings_btn.config(bg=self.accent_tint, fg=self.accent)
        else:
            self.settings_btn.config(bg=BG_BASE, fg=TEXT_SECONDARY)

    # ---------------- WINDOW CONTROLS ----------------
    def start_move(self, event):
        if not isinstance(event.widget, (tk.Button, tk.Entry)):
            self.offset_x = event.x_root - self.root.winfo_x()
            self.offset_y = event.y_root - self.root.winfo_y()

    def do_move(self, event):
        if not isinstance(event.widget, (tk.Button, tk.Entry)):
            x = event.x_root - self.offset_x
            y = event.y_root - self.offset_y
            self.root.geometry(f"+{x}+{y}")

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.root.attributes("-topmost", self.pinned)
        self.pin_btn.config(
            fg=self.accent if self.pinned else TEXT_MUTED,
            bg=self.accent_tint if self.pinned else BG_BASE
        )
        self.save_config()

    def cycle_opacity(self):
        self.opacity_idx = (self.opacity_idx + 1) % len(OPACITY_LEVELS)
        self.root.attributes("-alpha", OPACITY_LEVELS[self.opacity_idx])
        self.save_config()
        if self.active_panel == "settings":
            self.render_settings_panel()

    def reset_stats(self):
        self.ping_history.clear()
        self.last_min = self.last_max = self.last_avg = None
        self.last_jitter = self.last_loss = 0
        self.kpi_avg_val.config(text="-- ms")
        self.kpi_avg_sub.config(text="min -- / max --")
        self.kpi_jit_val.config(text="-- ms", fg=TEXT_PRIMARY)
        self.kpi_jit_sub.config(text="Stability")
        self.kpi_loss_val.config(text="0%", fg=ACCENT_GREEN)
        self.kpi_loss_sub.config(text="0 / 0 ok")
        self.draw_graph()

    def toggle_mini_mode(self):
        if not self.mini_mode:
            self.mini_mode = True
            self.full_frame.pack_forget()
            self.mini_frame.pack(fill="both", expand=True)
            self.draw_mini_spark()
        else:
            self.mini_mode = False
            self.mini_frame.pack_forget()
            self.full_frame.pack(fill="both", expand=True)
        self._fit_window()

    def toggle_panel(self, mode):
        if self.active_panel == mode:
            self.active_panel = None
            self.drawer.pack_forget()
            self._update_tab_styles()
            self._fit_window()
            return

        self.active_panel = mode
        self._update_tab_styles()
        for w in self.drawer.winfo_children():
            w.destroy()
        self.drawer.pack(fill="x", padx=self.px(14), pady=(0, self.px(12)))

        if mode == "diagnose":
            self.start_diagnose()
        elif mode == "targets":
            self.render_targets_panel()
        elif mode == "dns":
            self.run_dns_retest()
        elif mode == "apps":
            self.refresh_net_apps()
        elif mode == "settings":
            self.render_settings_panel()

        self._fit_window()

    # ---------------- SETTINGS PANEL ----------------
    def render_settings_panel(self):
        for w in self.drawer.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.drawer, bg=BG_CARD)
        hdr.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(6)))
        tk.Label(
            hdr, text="SETTINGS", fg=TEXT_MUTED, bg=BG_CARD,
            font=("Segoe UI", self.fs(7), "bold")
        ).pack(side="left")
        tk.Button(
            hdr, text="Reset Defaults", command=self.reset_settings,
            fg=TEXT_SECONDARY, bg=BG_WELL, activebackground=BG_HOVER,
            activeforeground=TEXT_PRIMARY, bd=0, padx=self.px(8), pady=1,
            font=("Segoe UI", self.fs(7)), cursor="hand2"
        ).pack(side="right")

        # 1) UI SIZE
        r_size = self._setting_row("UI Size")
        for name in ("Small", "Normal", "Large"):
            active = (self.size_name == name)
            tk.Button(
                r_size, text=name, command=lambda n=name: self.set_size(n),
                fg=self.accent_btn_fg if active else TEXT_SECONDARY,
                bg=self.accent if active else BG_CARD,
                activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
                bd=0, padx=self.px(8), pady=self.px(2),
                font=("Segoe UI", self.fs(7), "bold" if active else "normal"), cursor="hand2"
            ).pack(side="left", padx=(self.px(4), 0))

        # 2) ACCENT COLOR
        r_color = self._setting_row("Accent Color")
        for cname, tdata in ACCENT_THEMES.items():
            active = (self.accent_name == cname)
            tk.Button(
                r_color, text="●" if active else " ",
                command=lambda c=cname: self.set_accent(c),
                fg=tdata["btn_fg"], bg=tdata["accent"],
                activebackground=tdata["hover"], activeforeground=tdata["btn_fg"],
                bd=0, width=2, pady=1,
                font=("Segoe UI", self.fs(7), "bold"), cursor="hand2"
            ).pack(side="left", padx=(self.px(5), 0))

        # 3) PING SPEED (INTERVAL)
        r_speed = self._setting_row("Ping Speed")
        for sec in INTERVAL_PRESETS:
            active = (self.ping_interval == sec)
            lbl = f"{sec}s"
            tk.Button(
                r_speed, text=lbl, command=lambda s=sec: self.set_interval(s),
                fg=self.accent_btn_fg if active else TEXT_SECONDARY,
                bg=self.accent if active else BG_CARD,
                activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
                bd=0, padx=self.px(8), pady=self.px(2),
                font=("Consolas", self.fs(7), "bold" if active else "normal"), cursor="hand2"
            ).pack(side="left", padx=(self.px(4), 0))

        # 4) OPACITY
        r_op = self._setting_row("Opacity")
        for idx, alpha in enumerate(OPACITY_LEVELS):
            active = (self.opacity_idx == idx)
            tk.Button(
                r_op, text=f"{int(alpha * 100)}%", command=lambda i=idx: self.set_opacity_idx(i),
                fg=self.accent_btn_fg if active else TEXT_SECONDARY,
                bg=self.accent if active else BG_CARD,
                activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
                bd=0, padx=self.px(6), pady=self.px(2),
                font=("Consolas", self.fs(7), "bold" if active else "normal"), cursor="hand2"
            ).pack(side="left", padx=(self.px(4), 0))

        # 5) LIVE GRAPH TOGGLE
        r_graph = self._setting_row("Live Graph", bottom_pad=self.px(9))
        tk.Button(
            r_graph, text="ON" if self.show_graph else "OFF",
            command=self.toggle_show_graph,
            fg=self.accent_btn_fg if self.show_graph else TEXT_SECONDARY,
            bg=ACCENT_GREEN if self.show_graph else BG_CARD,
            activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
            bd=0, padx=self.px(12), pady=self.px(2),
            font=("Segoe UI", self.fs(7), "bold"), cursor="hand2"
        ).pack(side="left")

        self._fit_window()

    def _setting_row(self, label_text, bottom_pad=None):
        if bottom_pad is None:
            bottom_pad = self.px(5)
        row = tk.Frame(self.drawer, bg=BG_WELL)
        row.pack(fill="x", padx=self.px(10), pady=(0, bottom_pad))

        tk.Label(
            row, text=label_text, fg=TEXT_PRIMARY, bg=BG_WELL,
            font=("Segoe UI", self.fs(8), "bold")
        ).pack(side="left", padx=self.px(8), pady=self.px(6))

        controls = tk.Frame(row, bg=BG_WELL)
        controls.pack(side="right", padx=self.px(6), pady=self.px(4))
        return controls

    def set_size(self, name):
        if self.size_name != name:
            self.size_name = name
            self.save_config()
            self._rebuild_ui(reopen_panel="settings")

    def set_accent(self, name):
        if self.accent_name != name:
            self.accent_name = name
            self.save_config()
            self._rebuild_ui(reopen_panel="settings")

    def set_interval(self, sec):
        self.ping_interval = sec
        self.save_config()
        if self.active_panel == "settings":
            self.render_settings_panel()

    def set_opacity_idx(self, idx):
        self.opacity_idx = idx % len(OPACITY_LEVELS)
        self.root.attributes("-alpha", OPACITY_LEVELS[self.opacity_idx])
        self.save_config()
        if self.active_panel == "settings":
            self.render_settings_panel()

    def toggle_show_graph(self):
        self.show_graph = not self.show_graph
        self.save_config()
        self._rebuild_ui(reopen_panel="settings")

    def reset_settings(self):
        self.size_name = "Normal"
        self.accent_name = "Cyan"
        self.ping_interval = 1.0
        self.opacity_idx = 1
        self.show_graph = True
        self.root.attributes("-alpha", OPACITY_LEVELS[self.opacity_idx])
        self.save_config()
        self._rebuild_ui(reopen_panel="settings")

    # ---------------- SMART LAG DIAGNOSE ----------------
    def start_diagnose(self):
        for w in self.drawer.winfo_children():
            w.destroy()
        tk.Label(
            self.drawer, text="Running 3-point lag diagnosis...",
            fg=TEXT_SECONDARY, bg=BG_CARD, font=("Segoe UI", self.fs(8))
        ).pack(pady=self.px(30))
        self._fit_window()
        threading.Thread(target=self.run_diagnose, daemon=True).start()

    def run_diagnose(self):
        gw = detect_gateway()
        self.gateway_ip = gw

        gw_times = ping_host(gw, count=3, timeout_ms=800)
        isp_times = ping_host("1.1.1.1", count=4, timeout_ms=1000)

        gw_avg = round(sum(gw_times) / len(gw_times)) if gw_times else None
        gw_loss = round(((3 - len(gw_times)) / 3) * 100)

        isp_avg = round(sum(isp_times) / len(isp_times)) if isp_times else None
        isp_loss = round(((4 - len(isp_times)) / 4) * 100)
        isp_jitter = (
            round(sum(abs(isp_times[i] - isp_times[i - 1]) for i in range(1, len(isp_times))) / (len(isp_times) - 1))
            if len(isp_times) > 1 else 0
        )

        dl_kbps = self.last_dl_bps / 1024.0
        ul_kbps = self.last_ul_bps / 1024.0
        heavy_load = dl_kbps > 250 or ul_kbps > 150

        if gw_avg is None or gw_loss >= 34:
            v_title = "Local Link Issue"
            v_desc = f"Unstable connection to your gateway ({gw}). Check Wi-Fi, USB cable, or router."
            v_color = ACCENT_RED
        elif isp_avg is None or isp_loss == 100:
            v_title = "No Internet Access"
            v_desc = "Your router/gateway responds, but your ISP or mobile data is offline."
            v_color = ACCENT_RED
        elif gw_avg > 25:
            v_title = "Local Router / Wi-Fi Delay"
            v_desc = f"Gateway latency is high ({gw_avg} ms). Move closer to router or use a cable."
            v_color = ACCENT_AMBER
        elif heavy_load:
            v_title = "Background Traffic Detected"
            v_desc = f"High usage ({self.dl_text} down / {self.ul_text} up). Open 'Apps' tab to pause hogs."
            v_color = ACCENT_AMBER
        elif isp_loss > 0 or isp_avg > 130 or isp_jitter > 25:
            v_title = "ISP / Signal Congestion"
            v_desc = "Your PC & local link are healthy. Lag is coming from your ISP or cell tower."
            v_color = ACCENT_AMBER
        else:
            v_title = "Game-Ready Connection"
            v_desc = "Local link is fast, background traffic is low, and ping is stable."
            v_color = ACCENT_GREEN

        self.last_verdict = v_title
        payload = {
            "gw": gw, "gw_avg": gw_avg, "gw_loss": gw_loss,
            "isp_avg": isp_avg, "isp_loss": isp_loss, "isp_jitter": isp_jitter,
            "heavy_load": heavy_load,
            "v_title": v_title, "v_desc": v_desc, "v_color": v_color,
        }
        if self.running:
            self.root.after(0, lambda: self.render_diagnose(payload))

    def render_diagnose(self, d):
        if self.active_panel != "diagnose":
            return
        for w in self.drawer.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.drawer, bg=BG_CARD)
        hdr.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(6)))
        tk.Label(hdr, text="LAG DOCTOR • 3-POINT CHECK", fg=TEXT_MUTED, bg=BG_CARD, font=("Segoe UI", self.fs(7), "bold")).pack(side="left")
        tk.Button(
            hdr, text="Run Again", command=self.start_diagnose, fg=TEXT_PRIMARY, bg=BG_WELL,
            activebackground=BG_HOVER, bd=0, padx=self.px(8), pady=1, font=("Segoe UI", self.fs(7)), cursor="hand2"
        ).pack(side="right")

        gw_ok = d["gw_avg"] is not None and d["gw_avg"] <= 25 and d["gw_loss"] == 0
        gw_txt = f"{d['gw_avg']} ms" if d["gw_avg"] is not None else "Timeout"
        self._diag_row("1. Local Gateway", d["gw"], gw_txt, ACCENT_GREEN if gw_ok else ACCENT_RED)

        isp_ok = d["isp_avg"] is not None and d["isp_avg"] <= 130 and d["isp_loss"] == 0 and d["isp_jitter"] <= 25
        isp_txt = f"{d['isp_avg']} ms • {d['isp_loss']}% loss" if d["isp_avg"] is not None else "Offline"
        self._diag_row("2. Internet / ISP", "1.1.1.1", isp_txt, ACCENT_GREEN if isp_ok else ACCENT_AMBER)

        load_txt = f"↓ {self.dl_text} / ↑ {self.ul_text}"
        self._diag_row("3. Background Load", "Live", load_txt, ACCENT_AMBER if d["heavy_load"] else ACCENT_GREEN)

        vcard = tk.Frame(
            self.drawer, bg=BG_WELL,
            highlightbackground=d["v_color"], highlightthickness=1
        )
        vcard.pack(fill="x", padx=self.px(10), pady=(self.px(4), self.px(10)))

        tk.Label(
            vcard, text=f"● {d['v_title']}", fg=d["v_color"], bg=BG_WELL,
            font=("Segoe UI", self.fs(8), "bold")
        ).pack(anchor="w", padx=self.px(8), pady=(self.px(6), 1))

        tk.Label(
            vcard, text=d["v_desc"], fg=TEXT_SECONDARY, bg=BG_WELL,
            font=("Segoe UI", self.fs(7)), justify="left", wraplength=self.px(350)
        ).pack(anchor="w", padx=self.px(8), pady=(0, self.px(6)))

        self._fit_window()

    def _diag_row(self, title, sub, result_txt, color):
        row = tk.Frame(self.drawer, bg=BG_WELL)
        row.pack(fill="x", padx=self.px(10), pady=(0, self.px(4)))

        tk.Label(row, text=title, fg=TEXT_PRIMARY, bg=BG_WELL, font=("Segoe UI", self.fs(8), "bold")).pack(side="left", padx=(self.px(8), self.px(4)), pady=self.px(4))
        tk.Label(row, text=sub, fg=TEXT_MUTED, bg=BG_WELL, font=("Consolas", self.fs(7))).pack(side="left")
        tk.Label(row, text=result_txt, fg=color, bg=BG_WELL, font=("Consolas", self.fs(8), "bold")).pack(side="right", padx=self.px(8))

    # ---------------- TARGETS PANEL ----------------
    def select_target(self, name, host):
        self.current_name = name
        self.current_host = host
        self.ping_history.clear()
        self.target_pill.config(text=f" {name} ")
        self.host_sub_lbl.config(text=f"Target: {host}")
        if self.graph:
            self.graph.delete("all")
        self.save_config()
        if self.active_panel == "targets":
            self.render_targets_panel()

    def render_targets_panel(self):
        for w in self.drawer.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.drawer, bg=BG_CARD)
        hdr.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(6)))
        tk.Label(hdr, text="PING TARGETS", fg=TEXT_MUTED, bg=BG_CARD, font=("Segoe UI", self.fs(7), "bold")).pack(side="left")
        tk.Label(hdr, text=self.current_host, fg=self.accent, bg=BG_CARD, font=("Consolas", self.fs(8))).pack(side="right")

        grid = tk.Frame(self.drawer, bg=BG_CARD)
        grid.pack(fill="x", padx=self.px(10))
        grid.columnconfigure(0, weight=1, uniform="t")
        grid.columnconfigure(1, weight=1, uniform="t")

        presets = list(DEFAULT_SERVERS) + [("My Gateway", self.gateway_ip)]
        for i, (name, ip) in enumerate(presets):
            active = (self.current_host == ip)
            btn = tk.Button(
                grid, text=f"{'● ' if active else ''}{name}",
                command=lambda n=name, h=ip: self.select_target(n, h),
                fg=self.accent_btn_fg if active else TEXT_PRIMARY,
                bg=self.accent if active else BG_WELL,
                activebackground=BG_HOVER, activeforeground=TEXT_PRIMARY,
                bd=0, pady=self.px(5), font=("Segoe UI", self.fs(8), "bold" if active else "normal"), cursor="hand2"
            )
            btn.grid(row=i // 2, column=i % 2, sticky="ew", padx=3, pady=3)

        add_row = tk.Frame(self.drawer, bg=BG_CARD)
        add_row.pack(fill="x", padx=self.px(12), pady=(self.px(8), self.px(8)))

        self.custom_entry = tk.Entry(
            add_row, bg=BG_WELL, fg=TEXT_PRIMARY, insertbackground=self.accent,
            bd=0, font=("Consolas", self.fs(8)),
            highlightbackground=BORDER_BRIGHT, highlightthickness=1
        )
        self.custom_entry.insert(0, "Custom IP or domain (e.g. 1.0.0.1)")
        self.custom_entry.bind("<FocusIn>", self._clear_placeholder)
        self.custom_entry.bind("<Return>", lambda e: self.add_custom_target())
        self.custom_entry.pack(side="left", fill="x", expand=True, ipady=self.px(4), padx=(0, self.px(6)))

        tk.Button(
            add_row, text="Ping", command=self.add_custom_target,
            fg="#05131f", bg=ACCENT_GREEN, activebackground="#34d399",
            bd=0, padx=self.px(12), pady=self.px(4), font=("Segoe UI", self.fs(8), "bold"), cursor="hand2"
        ).pack(side="right")

        if self.custom_servers:
            c_row = tk.Frame(self.drawer, bg=BG_CARD)
            c_row.pack(fill="x", padx=self.px(12), pady=(0, self.px(8)))
            for host in self.custom_servers[-3:]:
                active = (self.current_host == host)
                tk.Button(
                    c_row, text=host[:18],
                    command=lambda h=host: self.select_target(h[:14], h),
                    fg=self.accent_btn_fg if active else TEXT_SECONDARY,
                    bg=self.accent if active else BG_WELL,
                    bd=0, padx=self.px(7), pady=2, font=("Consolas", self.fs(7)), cursor="hand2"
                ).pack(side="left", padx=(0, self.px(5)))

        self._fit_window()

    def _clear_placeholder(self, event):
        if "Custom IP" in self.custom_entry.get():
            self.custom_entry.delete(0, tk.END)

    def add_custom_target(self):
        raw = self.custom_entry.get().strip().lower()
        raw = re.sub(r"^https?://", "", raw).split("/")[0]
        if not raw or "custom ip" in raw or not re.match(r"^[a-z0-9.-]+$", raw):
            return
        if raw not in self.custom_servers:
            self.custom_servers.append(raw)
            self.custom_servers = self.custom_servers[-3:]
        self.select_target(raw[:14], raw)

    # ---------------- DNS BENCHMARK ----------------
    def run_dns_retest(self):
        for w in self.drawer.winfo_children():
            w.destroy()
        tk.Label(
            self.drawer, text="Benchmarking 5 global DNS servers...",
            fg=TEXT_SECONDARY, bg=BG_CARD, font=("Segoe UI", self.fs(8))
        ).pack(pady=self.px(30))
        self._fit_window()
        threading.Thread(target=self.run_dns_benchmark, daemon=True).start()

    def run_dns_benchmark(self):
        results = []
        lock = threading.Lock()

        def test_one(name, ip):
            times = ping_host(ip, count=3, timeout_ms=1000)
            avg = round(sum(times) / len(times)) if times else None
            with lock:
                results.append((name, ip, avg))

        threads = [threading.Thread(target=test_one, args=(n, ip)) for n, ip in DEFAULT_SERVERS]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        results.sort(key=lambda r: r[2] if r[2] is not None else 9999)
        if self.running:
            self.root.after(0, lambda: self.render_dns_results(results))

    def render_dns_results(self, results):
        if self.active_panel != "dns":
            return
        for w in self.drawer.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.drawer, bg=BG_CARD)
        hdr.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(6)))
        tk.Label(hdr, text="DNS SPEED BENCHMARK", fg=TEXT_MUTED, bg=BG_CARD, font=("Segoe UI", self.fs(7), "bold")).pack(side="left")
        tk.Button(
            hdr, text="Retest", command=self.run_dns_retest, fg=TEXT_PRIMARY, bg=BG_WELL,
            activebackground=BG_HOVER, bd=0, padx=self.px(8), pady=1, font=("Segoe UI", self.fs(7)), cursor="hand2"
        ).pack(side="right")

        valid_avgs = [r[2] for r in results if r[2] is not None]
        max_ms = max(valid_avgs, default=120)

        for rank, (name, ip, avg) in enumerate(results):
            row = tk.Frame(self.drawer, bg=BG_WELL)
            row.pack(fill="x", padx=self.px(10), pady=(0, self.px(5)))

            top_r = tk.Frame(row, bg=BG_WELL)
            top_r.pack(fill="x", padx=self.px(8), pady=(self.px(5), 2))

            is_best = (rank == 0 and avg is not None)
            name_color = ACCENT_GREEN if is_best else (TEXT_PRIMARY if avg is not None else TEXT_MUTED)
            tag = "★ FASTEST  " if is_best else ""

            tk.Label(
                top_r, text=f"{tag}{name}", fg=name_color, bg=BG_WELL,
                font=("Segoe UI", self.fs(8), "bold" if is_best else "normal")
            ).pack(side="left")

            tk.Label(
                top_r, text=f"  {ip}", fg=TEXT_MUTED, bg=BG_WELL,
                font=("Consolas", self.fs(7))
            ).pack(side="left")

            if avg is not None:
                tk.Button(
                    top_r, text=f"{avg} ms • Use",
                    command=lambda n=name, h=ip: self.select_target(n, h),
                    fg="#05131f" if is_best else TEXT_PRIMARY,
                    bg=ACCENT_GREEN if is_best else BG_HOVER,
                    bd=0, padx=self.px(7), pady=1, font=("Consolas", self.fs(7), "bold"), cursor="hand2"
                ).pack(side="right")
            else:
                tk.Label(
                    top_r, text="Timeout", fg=ACCENT_RED, bg=BG_WELL,
                    font=("Consolas", self.fs(7), "bold")
                ).pack(side="right")

            bar = tk.Canvas(row, height=4, bg=BG_CARD, highlightthickness=0)
            bar.pack(fill="x", padx=self.px(8), pady=(1, self.px(6)))
            if avg is not None:
                ratio = max(0.12, min(1.0, avg / max(max_ms, 1)))
                bar_color = ACCENT_GREEN if is_best else (ACCENT_AMBER if avg < 130 else ACCENT_RED)
                bar.create_rectangle(0, 0, int(self.px(340) * ratio), 4, fill=bar_color, outline="")

        self._fit_window()

    # ---------------- ACTIVE NETWORK APPS ----------------
    def refresh_net_apps(self):
        self.confirm_kill_proc = None
        for w in self.drawer.winfo_children():
            w.destroy()
        tk.Label(
            self.drawer, text="Scanning active internet connections...",
            fg=TEXT_SECONDARY, bg=BG_CARD, font=("Segoe UI", self.fs(8))
        ).pack(pady=self.px(30))
        self._fit_window()
        threading.Thread(target=self.scan_net_apps, daemon=True).start()

    def scan_net_apps(self):
        try:
            net = subprocess.run(
                ["netstat", "-ano", "-p", "tcp"],
                capture_output=True, text=True, timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW
            ).stdout
            pids = []
            for line in net.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[0] == "TCP" and parts[3] == "ESTABLISHED":
                    pids.append(parts[4])

            tasks = subprocess.run(
                ["tasklist", "/fo", "csv", "/nh"],
                capture_output=True, text=True, timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW
            ).stdout
            pid_map = {}
            for row in csv.reader(io.StringIO(tasks)):
                if len(row) >= 2:
                    pid_map[row[1]] = row[0]

            counts = Counter()
            for pid in pids:
                name = pid_map.get(pid)
                if name and name.lower() not in PROTECTED_PROCS:
                    counts[name] += 1

            top_apps = counts.most_common(5)
        except Exception:
            top_apps = []

        if self.running:
            self.root.after(0, lambda: self.render_net_apps(top_apps))

    def render_net_apps(self, top_apps):
        if self.active_panel != "apps":
            return
        for w in self.drawer.winfo_children():
            w.destroy()

        hdr = tk.Frame(self.drawer, bg=BG_CARD)
        hdr.pack(fill="x", padx=self.px(10), pady=(self.px(8), self.px(6)))
        tk.Label(hdr, text="ACTIVE NETWORK APPS", fg=TEXT_MUTED, bg=BG_CARD, font=("Segoe UI", self.fs(7), "bold")).pack(side="left")
        tk.Button(
            hdr, text="Refresh", command=self.refresh_net_apps, fg=TEXT_PRIMARY, bg=BG_WELL,
            activebackground=BG_HOVER, bd=0, padx=self.px(8), pady=1, font=("Segoe UI", self.fs(7)), cursor="hand2"
        ).pack(side="right")

        if not top_apps:
            tk.Label(
                self.drawer, text="Clean — no background apps using the network.",
                fg=TEXT_SECONDARY, bg=BG_CARD, font=("Segoe UI", self.fs(8))
            ).pack(pady=self.px(24))
            self._fit_window()
            return

        for proc, conn_count in top_apps:
            row = tk.Frame(self.drawer, bg=BG_WELL)
            row.pack(fill="x", padx=self.px(10), pady=(0, self.px(5)))

            tk.Label(
                row, text=proc[:24], fg=TEXT_PRIMARY, bg=BG_WELL,
                font=("Segoe UI", self.fs(8), "bold")
            ).pack(side="left", padx=(self.px(8), self.px(4)), pady=self.px(5))

            tk.Label(
                row, text=f"{conn_count} active", fg=ACCENT_AMBER, bg=BG_WELL,
                font=("Consolas", self.fs(7))
            ).pack(side="left")

            btn = tk.Button(
                row, text="End", fg=TEXT_PRIMARY, bg="#3b1620",
                activebackground=ACCENT_RED, activeforeground="white",
                bd=0, padx=self.px(9), pady=self.px(2), font=("Segoe UI", self.fs(7), "bold"), cursor="hand2"
            )
            btn.config(command=lambda p=proc, b=btn: self.handle_end_click(p, b))
            btn.pack(side="right", padx=self.px(6), pady=self.px(4))

        self._fit_window()

    def handle_end_click(self, proc_name, btn):
        if self.confirm_kill_proc == proc_name:
            self.confirm_kill_proc = None
            btn.config(text="...", bg=BG_HOVER)
            self.kill_app(proc_name)
        else:
            self.confirm_kill_proc = proc_name
            btn.config(text="Sure?", bg=ACCENT_RED)
            self.root.after(2500, lambda: self._reset_confirm(proc_name, btn))

    def _reset_confirm(self, proc_name, btn):
        if self.confirm_kill_proc == proc_name:
            self.confirm_kill_proc = None
            try:
                btn.config(text="End", bg="#3b1620")
            except Exception:
                pass

    def kill_app(self, proc_name):
        def task():
            subprocess.run(
                ["taskkill", "/IM", proc_name, "/F"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            time.sleep(0.4)
            if self.running:
                self.root.after(0, self.refresh_net_apps)
        threading.Thread(target=task, daemon=True).start()

    # ---------------- FLUSH DNS & COPY REPORT ----------------
    def flush_dns(self):
        def task():
            subprocess.run(
                ["ipconfig", "/flushdns"],
                creationflags=subprocess.CREATE_NO_WINDOW,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            if self.running:
                self.root.after(0, self._set_flush_done)
            time.sleep(1.5)
            if self.running:
                self.root.after(0, self._set_flush_idle)
        threading.Thread(target=task, daemon=True).start()

    def _set_flush_done(self):
        try:
            self.flush_btn.config(text="✓ Flushed", bg=ACCENT_GREEN, fg="#05131f")
        except tk.TclError:
            pass

    def _set_flush_idle(self):
        try:
            self.flush_btn.config(text="⚡ Flush DNS", bg=self.accent, fg=self.accent_btn_fg)
        except tk.TclError:
            pass

    def copy_report(self):
        report = (
            f"PingPulse Telemetry ({self.current_name} • {self.current_host})\n"
            f"Ping: {self.last_ms if self.last_ms is not None else 'Timeout'} ms | "
            f"Avg: {self.last_avg if self.last_avg is not None else '--'} ms | "
            f"Min/Max: {self.last_min if self.last_min is not None else '--'}/{self.last_max if self.last_max is not None else '--'} ms\n"
            f"Jitter: {self.last_jitter} ms | Loss: {self.last_loss}% | "
            f"Speed: ↓ {self.dl_text} / ↑ {self.ul_text}\n"
            f"Gateway: {self.gateway_ip} | Diagnosis: {self.last_verdict}"
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(report)
        if self.copy_btn:
            self.copy_btn.config(text="✓ Copied", fg=ACCENT_GREEN)
            self.root.after(1500, self._reset_copy_btn)

    def _reset_copy_btn(self):
        try:
            if self.running and self.copy_btn:
                self.copy_btn.config(text="Copy Report", fg=TEXT_SECONDARY)
        except tk.TclError:
            pass

    # ---------------- LIVE ENGINES & ANIMATION ----------------
    def _animate_pulse(self):
        if not self.running:
            return
        self.pulse_bright = not self.pulse_bright
        halo_map = {
            ACCENT_GREEN: ("#0d3b2e", BG_BASE),
            ACCENT_AMBER: ("#3d2c0b", BG_BASE),
            ACCENT_RED: ("#451220", BG_BASE),
        }
        halo = halo_map.get(self.status_color, (self.accent_tint, BG_BASE))[0 if self.pulse_bright else 1]
        try:
            self.pulse_dot.itemconfig(self.pulse_halo_id, fill=halo)
            self.pulse_dot.itemconfig(self.pulse_core_id, fill=self.status_color)
            self.mini_dot.itemconfig(self.mini_dot_id, fill=self.status_color if self.pulse_bright else BG_HOVER)
        except tk.TclError:
            pass
        self.root.after(700, self._animate_pulse)

    def traffic_loop(self):
        prev_rx, prev_tx = get_net_bytes()
        prev_t = time.monotonic()
        while self.running:
            time.sleep(1.0)
            rx, tx = get_net_bytes()
            now = time.monotonic()
            dt = max(now - prev_t, 0.1)
            if rx is not None and prev_rx is not None:
                self.last_dl_bps = max(0, rx - prev_rx) / dt
                self.last_ul_bps = max(0, tx - prev_tx) / dt
                self.dl_text = format_speed(self.last_dl_bps)
                self.ul_text = format_speed(self.last_ul_bps)
                if self.running:
                    self.root.after(0, self.update_traffic_ui)
            prev_rx, prev_tx, prev_t = rx, tx, now

    def update_traffic_ui(self):
        try:
            self.dl_lbl.config(text=f"↓ {self.dl_text}")
            self.ul_lbl.config(text=f"↑ {self.ul_text}")
            self.mini_net_lbl.config(text=f"↓ {self.dl_text}")
        except tk.TclError:
            pass

    def ping_loop(self):
        while self.running:
            host = self.current_host
            times = ping_host(host, count=1, timeout_ms=1000)
            ms = times[0] if times else None

            if host == self.current_host:
                self.ping_history.append(ms)
                if self.running:
                    self.root.after(0, self.update_ping_ui, ms)
            time.sleep(self.ping_interval)

    def update_ping_ui(self, ms):
        self.last_ms = ms
        try:
            if ms is None:
                color, badge_txt, badge_bg = ACCENT_RED, "● TIMEOUT", "#36111c"
                self.ping_num_lbl.config(text="LOST", fg=color)
                self.ping_unit_lbl.config(text="")
                self.mini_ping_lbl.config(text="LOST", fg=color)
            else:
                if ms < 70:
                    color, badge_txt, badge_bg = ACCENT_GREEN, "● EXCELLENT", "#0b2e26"
                elif ms < 130:
                    color, badge_txt, badge_bg = ACCENT_AMBER, "● FAIR", "#33240a"
                else:
                    color, badge_txt, badge_bg = ACCENT_RED, "● HIGH LAG", "#36111c"
                self.ping_num_lbl.config(text=f"{ms}", fg=color)
                self.ping_unit_lbl.config(text=" ms")
                self.mini_ping_lbl.config(text=f"{ms} ms", fg=color)

            self.status_color = color
            self.status_badge.config(text=badge_txt, fg=color, bg=badge_bg)

            valid = [p for p in self.ping_history if p is not None]
            if valid:
                self.last_min = min(valid)
                self.last_max = max(valid)
                self.last_avg = round(sum(valid) / len(valid))
                self.last_jitter = (
                    round(sum(abs(valid[i] - valid[i - 1]) for i in range(1, len(valid))) / (len(valid) - 1))
                    if len(valid) > 1 else 0
                )
                self.kpi_avg_val.config(text=f"{self.last_avg} ms")
                self.kpi_avg_sub.config(text=f"{self.last_min}–{self.last_max} ms")

                jit_color = ACCENT_GREEN if self.last_jitter <= 12 else (ACCENT_AMBER if self.last_jitter <= 30 else ACCENT_RED)
                jit_word = "Stable" if self.last_jitter <= 12 else ("Bumpy" if self.last_jitter <= 30 else "Spiking")
                self.kpi_jit_val.config(text=f"{self.last_jitter} ms", fg=jit_color)
                self.kpi_jit_sub.config(text=jit_word)

            total = len(self.ping_history)
            if total:
                lost = self.ping_history.count(None)
                self.last_loss = int((lost / total) * 100)
                loss_color = ACCENT_GREEN if self.last_loss == 0 else (ACCENT_AMBER if self.last_loss < 10 else ACCENT_RED)
                self.kpi_loss_val.config(text=f"{self.last_loss}%", fg=loss_color)
                self.kpi_loss_sub.config(text=f"{total - lost}/{total} ok")

            self.draw_graph()
            if self.mini_mode:
                self.draw_mini_spark()
        except tk.TclError:
            pass

    # ---------------- PRO TELEMETRY GRAPH ----------------
    def draw_graph(self):
        if not self.graph:
            return
        try:
            self.graph.delete("all")
            w = max(self.graph.winfo_width(), self.px(340))
            h = max(self.graph.winfo_height(), self.px(64))

            self.graph.create_line(0, int(h * 0.33), w, int(h * 0.33), fill="#162033", dash=(2, 4))
            self.graph.create_line(0, int(h * 0.66), w, int(h * 0.66), fill="#162033", dash=(2, 4))

            data = list(self.ping_history)
            if len(data) < 2:
                self.graph.create_text(w // 2, h // 2, text="Collecting telemetry...", fill=TEXT_MUTED, font=("Segoe UI", self.fs(8)))
                return

            valid = [p for p in data if p is not None]
            raw_max = max(max(valid, default=80), 100)
            max_val = ((raw_max + 19) // 20) * 20

            self.graph.create_text(w - 5, self.px(9), text=f"{max_val}ms", anchor="e", fill=TEXT_MUTED, font=("Consolas", self.fs(7)))
            self.graph.create_text(w - 5, h - self.px(8), text="0ms", anchor="e", fill="#334155", font=("Consolas", self.fs(7)))

            pad_x = 6
            usable_w = w - pad_x * 2
            step = usable_w / (self.ping_history.maxlen - 1)

            fill_map = {
                ACCENT_GREEN: "#0b2421",
                ACCENT_AMBER: "#241c0d",
                ACCENT_RED: "#261019",
            }
            area_fill = fill_map.get(self.status_color, self.accent_tint)

            segments = []
            current_seg = []
            for i, val in enumerate(data):
                x = pad_x + i * step
                if val is None:
                    if current_seg:
                        segments.append(current_seg)
                        current_seg = []
                    self.graph.create_line(x, 6, x, h - 4, fill=ACCENT_RED, width=2)
                else:
                    y = h - 6 - int((val / max_val) * (h - 16))
                    current_seg.append((x, y, val))
            if current_seg:
                segments.append(current_seg)

            for seg in segments:
                if len(seg) >= 2:
                    poly = [seg[0][0], h]
                    for x, y, _ in seg:
                        poly.extend([x, y])
                    poly.extend([seg[-1][0], h])
                    self.graph.create_polygon(poly, fill=area_fill, outline="")

                    for j in range(1, len(seg)):
                        x1, y1, _ = seg[j - 1]
                        x2, y2, v2 = seg[j]
                        c = ACCENT_GREEN if v2 < 70 else (ACCENT_AMBER if v2 < 130 else ACCENT_RED)
                        self.graph.create_line(x1, y1, x2, y2, fill=c, width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)

                lx, ly, lv = seg[-1]
                lc = ACCENT_GREEN if lv < 70 else (ACCENT_AMBER if lv < 130 else ACCENT_RED)
                self.graph.create_oval(lx - 5, ly - 5, lx + 5, ly + 5, fill=area_fill, outline=lc, width=1)
                self.graph.create_oval(lx - 2.5, ly - 2.5, lx + 2.5, ly + 2.5, fill=lc, outline="")
        except tk.TclError:
            pass

    def draw_mini_spark(self):
        try:
            self.mini_spark.delete("all")
            data = list(self.ping_history)[-14:]
            if not data:
                return
            w, h = self.mini_spark_w, self.mini_spark_h
            valid = [p for p in data if p is not None]
            max_v = max(max(valid, default=100), 100)
            bar_w = max(2, int(w / 26))
            gap = (w - 4 - bar_w * 14) / 13.0
            for i, val in enumerate(data):
                x = 2 + i * (bar_w + gap)
                if val is None:
                    self.mini_spark.create_rectangle(x, 2, x + bar_w, h - 2, fill=ACCENT_RED, outline="")
                else:
                    bh = max(2, int((val / max_v) * (h - 4)))
                    c = ACCENT_GREEN if val < 70 else (ACCENT_AMBER if val < 130 else ACCENT_RED)
                    self.mini_spark.create_rectangle(x, h - 2 - bh, x + bar_w, h - 2, fill=c, outline="")
        except tk.TclError:
            pass

    def close_app(self):
        self.running = False
        self.save_config()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    PingPulseApp(root)
    root.mainloop()