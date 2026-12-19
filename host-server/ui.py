"""Dark-themed Tkinter desktop status panel for iPadPenHost."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from network import DEFAULT_UDP_PORT, HostController

BG = "#121418"
CARD = "#1B1F26"
TEXT = "#E8ECF1"
MUTED = "#8B95A5"
ACCENT = "#3B82F6"
OK_COLOR = "#22C55E"
WARN_COLOR = "#F59E0B"
ERR_COLOR = "#EF4444"


class HostStatusUI:
    def __init__(self, controller: HostController) -> None:
        self.controller = controller
        self.root = tk.Tk()
        self.root.title("iPadPenHost — Grafik Tablet Sunucusu")
        self.root.geometry("460x500")
        self.root.minsize(420, 470)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._mode_var = tk.StringVar(value=controller.mode)
        self._monitor_var = tk.StringVar(value=controller.selected_monitor.label)
        self._aspect_var = tk.BooleanVar(value=controller.lock_aspect)
        self._monitors_by_label = {m.label: m for m in controller.monitors}

        self._configure_styles()
        self._build_layout()
        self.controller.start(mode=self._mode_var.get())
        self._tick()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 14, "bold"))
        style.configure("TRadiobutton", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
        style.configure(
            "Pressure.Horizontal.TProgressbar",
            troughcolor="#0E1014",
            background=ACCENT,
            thickness=14,
            borderwidth=0,
        )

    def _build_layout(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(outer)
        header.pack(fill=tk.X, pady=(0, 12))
        ttk.Label(header, text="iPadPenHost", style="Title.TLabel").pack(side=tk.LEFT)
        self._status_dot = tk.Label(
            header,
            text="● Başlatılıyor",
            bg=BG,
            fg=WARN_COLOR,
            font=("Segoe UI", 10, "bold"),
        )
        self._status_dot.pack(side=tk.RIGHT)

        # Connection card
        conn_card = ttk.Frame(outer, style="Card.TFrame", padding=12)
        conn_card.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(conn_card, text="Bağlantı Modu", style="Muted.TLabel").pack(anchor=tk.W, pady=(0, 6))

        mode_row = ttk.Frame(conn_card, style="Card.TFrame")
        mode_row.pack(fill=tk.X, pady=(0, 8))
        for label, val in [("Otomatik", "auto"), ("USB Kablo", "usb"), ("Wi-Fi UDP", "wifi")]:
            ttk.Radiobutton(
                mode_row,
                text=label,
                variable=self._mode_var,
                value=val,
                command=self._on_mode_change,
            ).pack(side=tk.LEFT, padx=(0, 14))

        self._ip_label = ttk.Label(conn_card, text="", style="Card.TLabel")
        self._ip_label.pack(anchor=tk.W)
        self._source_label = ttk.Label(conn_card, text="", style="Muted.TLabel")
        self._source_label.pack(anchor=tk.W, pady=(2, 0))
        self._usb_label = ttk.Label(conn_card, text="", style="Muted.TLabel")
        self._usb_label.pack(anchor=tk.W, pady=(2, 0))

        # Display card
        disp_card = ttk.Frame(outer, style="Card.TFrame", padding=12)
        disp_card.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(disp_card, text="Hedef Monitör", style="Muted.TLabel").pack(anchor=tk.W, pady=(0, 6))

        mon_row = ttk.Frame(disp_card, style="Card.TFrame")
        mon_row.pack(fill=tk.X)
        self._mon_combo = ttk.Combobox(
            mon_row,
            textvariable=self._monitor_var,
            values=list(self._monitors_by_label.keys()),
            state="readonly",
        )
        self._mon_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self._mon_combo.bind("<<ComboboxSelected>>", self._on_monitor_change)
        tk.Button(
            mon_row,
            text="Yenile",
            command=self._on_refresh_monitors,
            bg="#262C36",
            fg=TEXT,
            relief=tk.FLAT,
            padx=10,
        ).pack(side=tk.RIGHT)

        ttk.Checkbutton(
            disp_card,
            text="En-boy oranına kilitle (4:3 Force Proportions)",
            variable=self._aspect_var,
            command=self._on_aspect_change,
        ).pack(anchor=tk.W, pady=(8, 0))

        # Telemetry card
        tel_card = ttk.Frame(outer, style="Card.TFrame", padding=12)
        tel_card.pack(fill=tk.X, pady=(0, 10))
        ttk.Label(tel_card, text="Canlı Kalem Telemetrisi", style="Muted.TLabel").pack(anchor=tk.W, pady=(0, 6))

        self._pressure_bar = ttk.Progressbar(
            tel_card,
            orient=tk.HORIZONTAL,
            mode="determinate",
            maximum=100,
            style="Pressure.Horizontal.TProgressbar",
        )
        self._pressure_bar.pack(fill=tk.X, pady=(0, 8))

        self._telemetry_label = ttk.Label(tel_card, text="Basınç: 0%  |  Eğim: 0°, 0°", style="Card.TLabel")
        self._telemetry_label.pack(anchor=tk.W)
        self._perf_label = ttk.Label(tel_card, text="Hız: 0 Hz  |  Gecikme: —", style="Muted.TLabel")
        self._perf_label.pack(anchor=tk.W, pady=(2, 0))
        self._backend_label = ttk.Label(tel_card, text="", style="Muted.TLabel", wraplength=390)
        self._backend_label.pack(anchor=tk.W, pady=(6, 0))

        # Action row
        btn_row = ttk.Frame(outer)
        btn_row.pack(fill=tk.X, pady=(6, 0))
        self._toggle_btn = tk.Button(
            btn_row,
            text="Durdur",
            command=self._on_toggle_running,
            bg=ERR_COLOR,
            fg="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            relief=tk.FLAT,
            pady=8,
        )
        self._toggle_btn.pack(fill=tk.X)

    def _on_mode_change(self) -> None:
        self.controller.set_mode(self._mode_var.get())

    def _on_monitor_change(self, _event=None) -> None:
        mon = self._monitors_by_label.get(self._monitor_var.get())
        if mon is not None:
            self.controller.set_monitor(mon)

    def _on_refresh_monitors(self) -> None:
        monitors = self.controller.refresh_monitors()
        self._monitors_by_label = {m.label: m for m in monitors}
        self._mon_combo["values"] = list(self._monitors_by_label.keys())
        self._monitor_var.set(self.controller.selected_monitor.label)

    def _on_aspect_change(self) -> None:
        self.controller.set_lock_aspect(self._aspect_var.get())

    def _on_toggle_running(self) -> None:
        if self.controller.get_metrics().running:
            self.controller.stop()
        else:
            self.controller.start(mode=self._mode_var.get())

    def _tick(self) -> None:
        m = self.controller.get_metrics()
        if not m.running:
            self._status_dot.config(text="● Durduruldu", fg=MUTED)
            self._toggle_btn.config(text="Başlat", bg=OK_COLOR)
        elif not m.backend_ok:
            self._status_dot.config(text="● Sürücü Uyarısı", fg=WARN_COLOR)
            self._toggle_btn.config(text="Durdur", bg=ERR_COLOR)
        elif m.usb_connected or (m.active_source.startswith("Wi-Fi")):
            self._status_dot.config(text="● Bağlı", fg=OK_COLOR)
            self._toggle_btn.config(text="Durdur", bg=ERR_COLOR)
        else:
            self._status_dot.config(text="● Bekleniyor", fg=WARN_COLOR)
            self._toggle_btn.config(text="Durdur", bg=ERR_COLOR)

        bonjour_txt = "Açık" if m.bonjour_active else "Kapalı"
        self._ip_label.config(text=f"Yerel IP: {m.local_ip}:{DEFAULT_UDP_PORT}  (mDNS: {bonjour_txt})")
        self._source_label.config(text=f"Aktif Kaynak: {m.active_source}")
        self._usb_label.config(text=f"USB Durumu: {m.usb_status}")

        pct = int(round(m.pressure * 100))
        self._pressure_bar["value"] = pct
        state_txt = "Temas" if m.in_contact else ("Hover" if m.in_hover else "Boşta")
        self._telemetry_label.config(
            text=f"Basınç: {pct}% ({state_txt})  |  Eğim: {m.tilt_x}°, {m.tilt_y}°"
        )
        rtt_txt = f"{m.latency_ms:.1f} ms" if m.latency_ms > 0 else "—"
        self._perf_label.config(
            text=f"Hız: {m.packets_per_sec} Hz  |  Gecikme: {rtt_txt}  |  Toplam: {m.total_packets}"
        )

        backend_txt = f"Sürücü: {m.backend_name}"
        if m.backend_error:
            backend_txt += f"\nUyarı: {m.backend_error}"
        self._backend_label.config(text=backend_txt)

        self.root.after(100, self._tick)

    def _on_close(self) -> None:
        self.controller.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
