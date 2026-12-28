#!/usr/bin/env python3
"""ZPITT · GF10 LUT Studio — Windows Offline High-Bit .cube Converter, Sample Previewer,
LUT Thumbnail Wall, Visual ZPITT.CFG Recipe/Favorites Editor & One-Click SD Card Sync.

100% pure PC offline. Zero camera / USB / Flash operations.
Requires only Python 3 + NumPy + standard Tkinter (uses Windows native GDI+ for JPG/PNG/BMP).
Matches the ZPITT in-camera HUD aesthetic (Obsidian Dark + Warm Lumix Amber) and mirrors
m4_src/lut_synth.c & A:\\ZPITT.CFG bit-for-bit.
"""
from __future__ import annotations

import ctypes
import json
import struct
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import numpy as np

HERE = Path(__file__).resolve().parent
WS_ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gf10_lut_core as core  # noqa: E402

# ---------------------------------------------------------------------------
# ZPITT Obsidian + Warm Lumix Amber Color System
# ---------------------------------------------------------------------------
BG_MAIN       = "#0D0F14"   # Deep obsidian app canvas
BG_CARD       = "#141821"   # Elevated card surface
BG_CARD_ALT   = "#191E2A"   # Secondary inset surface
BG_CTRL       = "#202636"   # Button / input fill
BG_HOVER      = "#2B3347"   # Hover state
BG_CANVAS     = "#090B0F"   # Darkroom viewport backdrop
BG_SEL        = "#382B13"   # Warm amber-tinted row selection

BORDER        = "#242A3A"   # Crisp hairline card border
BORDER_SOFT   = "#1D2230"

FG_TEXT       = "#F1F5F9"   # Crisp off-white primary text
FG_SUB        = "#CBD5E1"   # Secondary readable text
FG_MUTED      = "#8B95A8"   # Dim metadata text
FG_DARK       = "#111318"   # Dark text on bright amber pills

ACCENT        = "#F6B634"   # ZPITT signature Lumix amber-gold
ACCENT_HOVER  = "#E2A220"
ACCENT_DIM    = "#8A6620"
GREEN         = "#34D399"   # Verified / success emerald
GREEN_DARK    = "#10B981"
GREEN_BG      = "#122B24"
BLUE_SOFT     = "#60A5FA"
DANGER        = "#F87171"
DANGER_BG     = "#331D22"
DANGER_HOVER  = "#4A252D"

FONT_UI       = ("Microsoft YaHei UI", 9)
FONT_SM       = ("Microsoft YaHei UI", 8)
FONT_BOLD     = ("Microsoft YaHei UI", 9, "bold")
FONT_TITLE    = ("Microsoft YaHei UI", 10, "bold")
FONT_BRAND    = ("Bahnschrift", 15, "bold")
FONT_MONO     = ("Consolas", 9)
FONT_MONO_SM  = ("Consolas", 8)

PREVIEW_MODES = [
    ("split_orig_hw", "分屏对比 · 原图 | GF10 机内 9×9×9"),
    ("split_cube_hw", "分屏对比 · 原始 .cube | GF10 机内 9×9×9"),
    ("side_orig_hw",  "并排对比 · 原图 vs GF10 机内模拟"),
    ("hw_only",       "仅看 GF10 机内模拟 (9×9×9 YCbCr)"),
    ("cube_only",     "仅看原始高精度 .cube"),
    ("diff_heat",     "量化差异热力图 (6× 放大)"),
]

RECIPE_PRESETS = [
    ("中性归零", dict(strength_pct=100, fade=0, sat=0, temp=0, tint=0)),
    ("柔和胶片", dict(strength_pct=80, fade=3, sat=-1, temp=1, tint=0)),
    ("日系暖阳", dict(strength_pct=90, fade=2, sat=1, temp=3, tint=1)),
    ("清冷青调", dict(strength_pct=80, fade=2, sat=-1, temp=-3, tint=-1)),
]


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _enable_windows_dark_titlebar(window: tk.Misc) -> None:
    """Enable native Windows 10/11 dark titlebar & obsidian caption color via DWM."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        dwmapi = ctypes.windll.dwmapi
        val = ctypes.c_int(1)
        for attr in (20, 19):
            dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
        cap_col = ctypes.c_int(0x00211814)  # #141821
        dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_col), ctypes.sizeof(cap_col))
    except Exception:
        pass


def _find_default_ldr_path() -> Path | None:
    """Locate the latest compiled ZPITT GF10LDR.BIN release binary."""
    candidates = [
        WS_ROOT / "zpitt_release" / "GF10LDR.BIN",
        WS_ROOT / "m4_output" / "GF10LDR.BIN",
        WS_ROOT / "m5_firmware_v013c" / "sd_card_package" / "GF10LDR.BIN",
    ]
    for p in candidates:
        if p.is_file():
            try:
                core.verify_gf10ldr(p.read_bytes())
                return p
            except Exception:
                continue
    return None


class FlatBtn(tk.Label):
    """Crisp flat modern button with smooth hover highlight and active-pill state."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        bg: str = BG_CTRL,
        hover_bg: str = BG_HOVER,
        fg: str = FG_TEXT,
        font=FONT_UI,
        padx: int = 11,
        pady: int = 5,
        border: str = BORDER,
    ) -> None:
        super().__init__(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            font=font,
            padx=padx,
            pady=pady,
            cursor="hand2",
            highlightbackground=border,
            highlightthickness=1,
        )
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._border = border
        self._command = command
        self._enabled = True
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def set_colors(self, *, bg: str, hover_bg: str, fg: str, border: str) -> None:
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._border = border
        self.configure(bg=bg, fg=fg, highlightbackground=border)

    def set_active(self, active: bool) -> None:
        if active:
            self.set_colors(bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM)
        else:
            self.set_colors(bg=BG_CTRL, hover_bg=BG_HOVER, fg=FG_SUB, border=BORDER)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if self._enabled:
            self.configure(bg=self._bg, fg=self._fg, cursor="hand2")
        else:
            self.configure(bg=BG_CARD_ALT, fg="#515A6E", cursor="arrow")

    def _on_enter(self, _e=None) -> None:
        if self._enabled:
            self.configure(bg=self._hover_bg)

    def _on_leave(self, _e=None) -> None:
        if self._enabled:
            self.configure(bg=self._bg)

    def _on_click(self, _e=None) -> None:
        if self._enabled and self._command:
            self._command()


class RecipeStepperSlider(tk.Frame):
    """Custom sleek dark-studio slider with +/- steppers, center tick (for bipolar), and live readout."""

    def __init__(
        self,
        parent: tk.Widget,
        *,
        label: str,
        min_val: int,
        max_val: int,
        step: int = 1,
        default_val: int = 0,
        unit: str = "",
        signed: bool = False,
        on_change=None,
    ) -> None:
        super().__init__(parent, bg=BG_CARD_ALT)
        self.min_val = int(min_val)
        self.max_val = int(max_val)
        self.step = max(1, int(step))
        self.default_val = int(default_val)
        self.unit = unit
        self.signed = signed
        self._on_change = on_change
        self._value = int(default_val)
        self._enabled = True

        # Top row: label + value readout (double-click resets to default)
        top = tk.Frame(self, bg=BG_CARD_ALT)
        top.pack(fill="x", pady=(0, 2))
        lbl = tk.Label(top, text=label, bg=BG_CARD_ALT, fg=FG_SUB, font=FONT_SM, cursor="hand2")
        lbl.pack(side="left")
        self.val_lbl = tk.Label(top, text="", bg=BG_CARD_ALT, fg=ACCENT, font=FONT_MONO_SM, cursor="hand2")
        self.val_lbl.pack(side="right")
        lbl.bind("<Double-Button-1>", lambda _e: self._reset())
        self.val_lbl.bind("<Double-Button-1>", lambda _e: self._reset())

        # Bottom row: [-]  [====o====]  [+]
        row = tk.Frame(self, bg=BG_CARD_ALT)
        row.pack(fill="x")
        self.btn_dec = tk.Label(
            row, text="−", bg=BG_CTRL, fg=FG_TEXT, font=("Consolas", 9, "bold"),
            width=2, cursor="hand2", highlightbackground=BORDER, highlightthickness=1,
        )
        self.btn_dec.pack(side="left", padx=(0, 6))
        self.btn_dec.bind("<Button-1>", lambda _e: self._nudge(-self.step))
        self.btn_dec.bind("<Enter>", lambda _e: self.btn_dec.configure(bg=BG_HOVER) if self._enabled else None)
        self.btn_dec.bind("<Leave>", lambda _e: self.btn_dec.configure(bg=BG_CTRL))

        self.btn_inc = tk.Label(
            row, text="+", bg=BG_CTRL, fg=FG_TEXT, font=("Consolas", 9, "bold"),
            width=2, cursor="hand2", highlightbackground=BORDER, highlightthickness=1,
        )
        self.btn_inc.pack(side="right", padx=(6, 0))
        self.btn_inc.bind("<Button-1>", lambda _e: self._nudge(self.step))
        self.btn_inc.bind("<Enter>", lambda _e: self.btn_inc.configure(bg=BG_HOVER) if self._enabled else None)
        self.btn_inc.bind("<Leave>", lambda _e: self.btn_inc.configure(bg=BG_CTRL))

        self.track = tk.Canvas(row, width=100, height=20, bg=BG_CARD_ALT, highlightthickness=0, cursor="hand2")
        self.track.pack(side="left", fill="x", expand=True)
        self.track.bind("<Configure>", lambda _e: self._redraw())
        self.track.bind("<Button-1>", self._on_track_drag)
        self.track.bind("<B1-Motion>", self._on_track_drag)

        self._update_label()
        self._redraw()

    def get(self) -> int:
        return self._value

    def set(self, val: int, *, notify: bool = False) -> None:
        clamped = max(self.min_val, min(self.max_val, int(val)))
        # Snap to step grid relative to min_val
        snapped = self.min_val + int(round((clamped - self.min_val) / float(self.step))) * self.step
        snapped = max(self.min_val, min(self.max_val, snapped))
        changed = (snapped != self._value)
        self._value = snapped
        self._update_label()
        self._redraw()
        if notify and changed and self._on_change:
            self._on_change(self._value)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self._update_label()
        self._redraw()

    def _reset(self) -> None:
        if self._enabled:
            self.set(self.default_val, notify=True)

    def _nudge(self, delta: int) -> None:
        if self._enabled:
            self.set(self._value + delta, notify=True)

    def _on_track_drag(self, event) -> None:
        if not self._enabled:
            return
        w = max(20, self.track.winfo_width())
        pad = 8
        frac = max(0.0, min(1.0, (event.x - pad) / float(max(1, w - 2 * pad))))
        raw = self.min_val + frac * (self.max_val - self.min_val)
        self.set(int(round(raw)), notify=True)

    def _update_label(self) -> None:
        v = self._value
        if self.signed and v > 0:
            txt = f"+{v}{self.unit}"
        elif not self.signed and self.min_val == 0 and self.default_val == 0 and v > 0 and not self.unit:
            txt = f"+{v}"
        else:
            txt = f"{v}{self.unit}"
        is_mod = (v != self.default_val)
        fg = ACCENT if (is_mod and self._enabled) else (FG_MUTED if self._enabled else "#4A5264")
        self.val_lbl.configure(text=txt, fg=fg)

    def _redraw(self) -> None:
        c = self.track
        w = max(24, c.winfo_width())
        h = max(16, c.winfo_height())
        cy = h // 2
        pad = 8
        span = max(1, w - 2 * pad)
        c.delete("all")

        # Background rail
        c.create_line(pad, cy, w - pad, cy, fill="#0F1219", width=4, capstyle="round")
        c.create_line(pad, cy, w - pad, cy, fill="#262E40", width=2, capstyle="round")

        frac = (self._value - self.min_val) / float(max(1, self.max_val - self.min_val))
        kx = pad + int(round(frac * span))

        fill_col = ACCENT if self._enabled else "#4B5468"
        if self.min_val < 0 < self.max_val:
            zfrac = (0 - self.min_val) / float(self.max_val - self.min_val)
            zx = pad + int(round(zfrac * span))
            c.create_line(zx, cy - 5, zx, cy + 5, fill="#434D63", width=1)
            if kx != zx:
                c.create_line(zx, cy, kx, cy, fill=fill_col, width=3, capstyle="round")
        else:
            if kx > pad:
                c.create_line(pad, cy, kx, cy, fill=fill_col, width=3, capstyle="round")

        # Thumb knob
        r = 5
        knob_fill = ACCENT if (self._value != self.default_val and self._enabled) else ("#CBD5E1" if self._enabled else "#4B5468")
        c.create_oval(kx - r, cy - r, kx + r, cy + r, fill=knob_fill, outline="#0D0F14", width=1)


# ---------------------------------------------------------------------------
# Feature 1: One-Click SD Card Auto-Detect & Sync Deployment Dialog
# ---------------------------------------------------------------------------
class SdSyncDialog(tk.Toplevel):
    """Modal dialog for auto-detecting SD card readers, inspecting card health,
    pulling existing ZPITT files from SD, and one-click verified sync deployment.
    """

    def __init__(self, app: "GF10LutStudio") -> None:
        super().__init__(app)
        self.app = app
        self.title("ZPITT · 一键同步部署到 SD 卡")
        self.configure(bg=BG_MAIN)
        self.resizable(False, False)
        self.transient(app)
        self.grab_set()

        self.drives: list[core.SdDriveInfo] = []
        self.custom_info: core.SdDriveInfo | None = None
        self.ldr_path: Path | None = _find_default_ldr_path()
        self.ldr_info: dict | None = None
        if self.ldr_path is not None:
            try:
                self.ldr_info = core.verify_gf10ldr(self.ldr_path.read_bytes())
            except Exception:
                self.ldr_path = None

        self._build_ui()
        _enable_windows_dark_titlebar(self)
        self.refresh_drives()
        self._center_over_parent()

    def _center_over_parent(self) -> None:
        self.update_idletasks()
        w = max(660, self.winfo_reqwidth())
        h = max(580, self.winfo_reqheight())
        px = self.app.winfo_rootx() + (self.app.winfo_width() - w) // 2
        py = self.app.winfo_rooty() + (self.app.winfo_height() - h) // 2
        self.geometry(f"{w}x{h}+{max(20, px)}+{max(20, py)}")

    def _build_ui(self) -> None:
        # Header banner
        hdr = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        hdr.pack(fill="x", padx=14, pady=(12, 10))
        h_in = tk.Frame(hdr, bg=BG_CARD)
        h_in.pack(fill="x", padx=14, pady=10)
        tk.Label(h_in, text="⚡ SD 卡一键同步部署", bg=BG_CARD, fg=ACCENT, font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        tk.Label(h_in, text="自动识别读卡器盘符 · 原子写入 · 回读 CRC32/SHA-256 校验", bg=BG_CARD, fg=FG_MUTED, font=FONT_SM).pack(side="right")

        # Section 1: Target Drive Selector
        sec1 = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        sec1.pack(fill="x", padx=14, pady=(0, 10))
        s1_top = tk.Frame(sec1, bg=BG_CARD)
        s1_top.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(s1_top, text="1. 目标 SD 卡 / 读卡器", bg=BG_CARD, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        FlatBtn(s1_top, "📁 手动选目录", self.on_browse_custom, padx=9, pady=3, font=FONT_SM).pack(side="right", padx=(4, 0))
        FlatBtn(s1_top, "🔄 刷新盘符", self.refresh_drives, padx=9, pady=3, font=FONT_SM).pack(side="right", padx=4)

        self.drive_var = tk.StringVar(value="")
        self.drive_combo = ttk.Combobox(
            sec1, textvariable=self.drive_var, state="readonly", style="Zpitt.TCombobox", width=66
        )
        self.drive_combo.pack(fill="x", padx=14, pady=(0, 6))
        self.drive_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_drive_selected())

        self.drive_hint_var = tk.StringVar(value="")
        tk.Label(sec1, textvariable=self.drive_hint_var, bg=BG_CARD, fg=FG_MUTED, font=FONT_SM, anchor="w").pack(
            fill="x", padx=14, pady=(0, 10)
        )

        # Section 2: Current Card Health + Reverse Read
        sec2 = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        sec2.pack(fill="x", padx=14, pady=(0, 10))
        s2_top = tk.Frame(sec2, bg=BG_CARD)
        s2_top.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(s2_top, text="2. 卡内现有 ZPITT 文件状态", bg=BG_CARD, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        self.btn_pull_sd = FlatBtn(
            s2_top, "⬇ 从 SD 卡载入到电脑", self.on_pull_from_sd,
            bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM, padx=10, pady=3, font=FONT_SM,
        )
        self.btn_pull_sd.pack(side="right")

        self.card_status_lbl = tk.Label(
            sec2, text="正在扫描可移动磁盘...", bg="#0F1219", fg=FG_SUB, font=FONT_MONO_SM,
            justify="left", anchor="nw", padx=10, pady=8, highlightbackground=BORDER_SOFT, highlightthickness=1,
        )
        self.card_status_lbl.pack(fill="x", padx=14, pady=(0, 10))

        # Section 3: Deployment Checklist
        sec3 = tk.Frame(self, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        sec3.pack(fill="x", padx=14, pady=(0, 10))
        tk.Label(sec3, text="3. 本次同步写入内容", bg=BG_CARD, fg=FG_TEXT, font=FONT_BOLD).pack(anchor="w", padx=14, pady=(10, 6))

        chk_wrap = tk.Frame(sec3, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        chk_wrap.pack(fill="x", padx=14, pady=(0, 10))

        n_luts = len(self.app.entries)
        fav_n = self.app.zpitt_cfg.fav_count(n_luts)
        slot_idx = self.app.get_startup_slot_idx()
        slot_desc = "OFF (原厂格调)" if slot_idx == 0 else f"#{slot_idx:02d} {self.app.entries[slot_idx - 1].name}"

        self.sync_luts_var = tk.BooleanVar(value=(n_luts > 0))
        self.sync_zcfg_var = tk.BooleanVar(value=True)
        self.sync_gcfg_var = tk.BooleanVar(value=(n_luts > 0))
        self.sync_ldr_var = tk.BooleanVar(value=False)
        self.reset_fuse_var = tk.BooleanVar(value=False)

        ttk.Checkbutton(
            chk_wrap,
            text=f"GF10LUTS.BIN — 同步全部 {n_luts} 套 LUT（9×9×9 硬件表 + 三重 CRC32 校验）",
            variable=self.sync_luts_var,
            style="Zpitt.TCheckbutton",
        ).pack(anchor="w", padx=10, pady=(8, 4))

        ttk.Checkbutton(
            chk_wrap,
            text=f"ZPITT.CFG — 同步星标收藏（{fav_n} 套）+ 机内配方（{self.app.zpitt_cfg.recipe_summary(self.app.entries)}）",
            variable=self.sync_zcfg_var,
            style="Zpitt.TCheckbutton",
        ).pack(anchor="w", padx=10, pady=4)

        ttk.Checkbutton(
            chk_wrap,
            text=f"GF10.CFG — 写入开机默认启用槽位：{slot_desc}",
            variable=self.sync_gcfg_var,
            style="Zpitt.TCheckbutton",
        ).pack(anchor="w", padx=10, pady=4)

        ldr_txt = (
            f"GF10LDR.BIN — 部署 ZPITT 机内全功能版 ({self.ldr_info['size']/1024:.1f} KiB, {self.ldr_path.parent.name})"
            if self.ldr_info and self.ldr_path
            else "GF10LDR.BIN — 本地未找到 zpitt_release/GF10LDR.BIN（不可用）"
        )
        self.chk_ldr = ttk.Checkbutton(
            chk_wrap, text=ldr_txt, variable=self.sync_ldr_var, style="Zpitt.TCheckbutton"
        )
        self.chk_ldr.pack(anchor="w", padx=10, pady=4)
        if not self.ldr_info:
            self.chk_ldr.configure(state="disabled")

        self.chk_fuse = ttk.Checkbutton(
            chk_wrap,
            text="清除 GF10.RUN 熔断标记（仅在触发过启动保护时勾选）",
            variable=self.reset_fuse_var,
            style="Zpitt.TCheckbutton",
        )
        self.chk_fuse.pack(anchor="w", padx=10, pady=(4, 8))

        # Result log box
        self.result_var = tk.StringVar(value="准备就绪：确认盘符后点击右侧「一键同步并回读校验」。")
        self.result_lbl = tk.Label(
            self, textvariable=self.result_var, bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_MONO_SM,
            anchor="w", justify="left", padx=12, pady=8, highlightbackground=BORDER, highlightthickness=1,
        )
        self.result_lbl.pack(fill="x", padx=14, pady=(0, 10))

        # Bottom buttons
        foot = tk.Frame(self, bg=BG_MAIN)
        foot.pack(fill="x", padx=14, pady=(0, 12))
        FlatBtn(foot, "关闭", self.destroy, padx=16, pady=7).pack(side="right", padx=(8, 0))
        self.btn_deploy = FlatBtn(
            foot, "⚡ 一键同步并回读校验", self.on_deploy,
            bg=ACCENT, hover_bg=ACCENT_HOVER, fg=FG_DARK, border=ACCENT, font=FONT_BOLD, padx=18, pady=7,
        )
        self.btn_deploy.pack(side="right")

    def _all_targets(self) -> list[core.SdDriveInfo]:
        out = list(self.drives)
        if self.custom_info is not None:
            out.append(self.custom_info)
        return out

    def _current_target(self) -> core.SdDriveInfo | None:
        targets = self._all_targets()
        idx = self.drive_combo.current()
        if 0 <= idx < len(targets):
            return targets[idx]
        return None

    def refresh_drives(self) -> None:
        self.drives = core.detect_sd_cards()
        targets = self._all_targets()
        if targets:
            self.drive_combo.configure(values=[d.display_title for d in targets])
            self.drive_combo.current(0)
            self.drive_hint_var.set(f"已自动识别 {len(self.drives)} 个可移动读卡器盘符（按 ZPITT / LUMIX 特征优先排序）。")
            self.btn_deploy.set_enabled(True)
            self.btn_pull_sd.set_enabled(True)
        else:
            self.drive_combo.configure(values=["(未检测到已插入的 SD 卡读卡器)"])
            self.drive_combo.current(0)
            self.drive_hint_var.set("提示：请插入 GF10 SD 卡读卡器后点「刷新盘符」，或点「手动选目录」测试导出到文件夹。")
            self.btn_deploy.set_enabled(False)
            self.btn_pull_sd.set_enabled(False)
        self._on_drive_selected()

    def on_browse_custom(self) -> None:
        folder = filedialog.askdirectory(parent=self, title="手动选择 SD 卡盘符或本地测试目录")
        if not folder:
            return
        p = Path(folder)
        self.custom_info = core.inspect_sd_target(p, label=p.name or str(p), fs_type="目录", drive_type="custom")
        targets = self._all_targets()
        self.drive_combo.configure(values=[d.display_title for d in targets])
        self.drive_combo.current(len(targets) - 1)
        self.drive_hint_var.set(f"已选择自定义部署目标：{p}")
        self.btn_deploy.set_enabled(True)
        self.btn_pull_sd.set_enabled(True)
        self._on_drive_selected()

    def _on_drive_selected(self) -> None:
        info = self._current_target()
        if info is None:
            self.card_status_lbl.configure(text="未选中有效 SD 卡盘符。\n插入读卡器后点击「🔄 刷新盘符」即可自动识别。", fg=FG_MUTED)
            return

        # Re-inspect fresh from disk
        fresh = core.inspect_sd_target(
            Path(info.root),
            label=info.label,
            fs_type=info.fs_type,
            drive_type=info.drive_type,
            total_bytes=info.total_bytes,
            free_bytes=info.free_bytes,
        )
        # Update stored entry
        targets = self._all_targets()
        idx = self.drive_combo.current()
        if 0 <= idx < len(self.drives):
            self.drives[idx] = fresh
        elif self.custom_info is not None and idx == len(targets) - 1:
            self.custom_info = fresh

        # Smart auto-toggle for GF10LDR.BIN & GF10.RUN fuse
        ldr_line = "GF10LDR.BIN  : [未安装] 建议勾选一键部署最新 ZPITT 全功能版"
        if self.ldr_info:
            if not fresh.has_ldr or not fresh.ldr_valid:
                self.sync_ldr_var.set(True)
                if fresh.has_ldr:
                    ldr_line = "GF10LDR.BIN  : [异常] 卡内文件校验失败（建议覆盖更新）"
            elif fresh.ldr_sha256 == self.ldr_info["sha256"]:
                self.sync_ldr_var.set(False)
                ldr_line = f"GF10LDR.BIN  : [最新] 已安装 ZPITT 全功能版 ({fresh.ldr_size/1024:.1f} KiB)"
            else:
                self.sync_ldr_var.set(True)
                ldr_line = f"GF10LDR.BIN  : [旧版] 卡内为旧版 ({fresh.ldr_size/1024:.1f} KiB，已自动勾选更新)"
        elif fresh.has_ldr:
            ldr_line = f"GF10LDR.BIN  : [已存在] ({fresh.ldr_size/1024:.1f} KiB)"

        if fresh.has_luts and fresh.luts_valid:
            luts_line = f"GF10LUTS.BIN : [有效] 已有 {fresh.luts_count} 套 LUT（CRC32 正常）"
        elif fresh.has_luts:
            luts_line = "GF10LUTS.BIN : [损坏] 校验异常（同步将重新覆盖）"
        else:
            luts_line = "GF10LUTS.BIN : [无] 尚未部署"

        if fresh.has_zpitt_cfg and fresh.zpitt_cfg_valid:
            zcfg_line = "ZPITT.CFG    : [有效] 已有星标收藏与机内配方配置"
        elif fresh.has_zpitt_cfg:
            zcfg_line = "ZPITT.CFG    : [损坏] 校验异常（同步将覆盖）"
        else:
            zcfg_line = "ZPITT.CFG    : [无] 尚未生成"

        if fresh.run_fuse_state == "ready":
            fuse_line = "GF10.RUN     : [正常] ready（上次开机启动一切正常）"
            self.reset_fuse_var.set(False)
        elif fresh.run_fuse_state in ("starting", "skipped"):
            fuse_line = f"GF10.RUN     : [熔断] {fresh.run_fuse_state}（触发过安全保护，已自动勾选清除）"
            self.reset_fuse_var.set(True)
        else:
            fuse_line = "GF10.RUN     : [首次] 干净初始状态"
            self.reset_fuse_var.set(False)

        self.card_status_lbl.configure(
            text=f"{ldr_line}\n{luts_line}\n{zcfg_line}\n{fuse_line}",
            fg=FG_SUB,
        )

    def on_pull_from_sd(self) -> None:
        info = self._current_target()
        if info is None:
            return
        try:
            loaded = core.read_from_sd_card(Path(info.root))
            msg_parts: list[str] = []
            if loaded["entries"] is not None:
                self.app.entries = loaded["entries"]
                msg_parts.append(f"GF10LUTS.BIN ({len(self.app.entries)} 套 LUT)")
            if loaded["zpitt_cfg"] is not None:
                self.app.zpitt_cfg = loaded["zpitt_cfg"].sanitize(len(self.app.entries))
                msg_parts.append(f"ZPITT.CFG (收藏 {self.app.zpitt_cfg.fav_count(len(self.app.entries))} 套)")
            if loaded["active_slot"] is not None:
                act = loaded["active_slot"]
                self.app.startup_slot_override = act
                msg_parts.append(f"GF10.CFG (默认槽位 #{act:02d})" if act > 0 else "GF10.CFG (默认 OFF)")

            sel = None
            if self.app.entries:
                act_s = loaded["active_slot"] or 1
                sel = max(0, min(len(self.app.entries) - 1, act_s - 1))
            self.app._refresh_all_after_cfg_change(select_idx=sel)

            if msg_parts:
                summary = "已从 SD 卡同步载入：" + " · ".join(msg_parts)
                self.result_lbl.configure(fg=GREEN)
                self.result_var.set(f"✅ {summary}")
                self.app.status_var.set(summary)
                messagebox.showinfo("从 SD 卡载入成功", summary + (("\n\n备注：\n" + "\n".join(loaded["warnings"])) if loaded["warnings"] else ""), parent=self)
                self.destroy()
            else:
                warn = "\n".join(loaded["warnings"]) or "该目录中未找到 ZPITT 文件。"
                messagebox.showwarning("未找到可载入文件", warn, parent=self)
        except Exception as exc:
            messagebox.showerror("读取 SD 卡失败", str(exc), parent=self)

    def on_deploy(self) -> None:
        info = self._current_target()
        if info is None:
            messagebox.showwarning("未选择目标", "请先插入 SD 卡或手动选择一个目标目录。", parent=self)
            return

        do_luts = bool(self.sync_luts_var.get())
        do_zcfg = bool(self.sync_zcfg_var.get())
        do_gcfg = bool(self.sync_gcfg_var.get())
        do_ldr = bool(self.sync_ldr_var.get() and self.ldr_path is not None)
        do_fuse = bool(self.reset_fuse_var.get())

        if not any((do_luts, do_zcfg, do_gcfg, do_ldr, do_fuse)):
            messagebox.showinfo("提示", "请至少勾选一项要同步的文件。", parent=self)
            return
        if do_luts and not self.app.entries:
            messagebox.showwarning("LUT 列表为空", "当前没有可打包的 LUT，请先导入 .cube 或取消勾选 GF10LUTS.BIN。", parent=self)
            return

        try:
            report = core.deploy_to_sd_card(
                Path(info.root),
                entries=self.app.entries if do_luts else None,
                zpitt_cfg=self.app.zpitt_cfg if do_zcfg else None,
                gf10_active_slot=self.app.get_startup_slot_idx() if do_gcfg else None,
                ldr_source_path=self.ldr_path if do_ldr else None,
                reset_run_fuse=do_fuse,
            )
            lines = [f"✅ 已同步至 {report['target']}（全部文件回读校验 100% 通过）："]
            for f in report["files"]:
                sz = f"{f['bytes']:,} B" if f["bytes"] else "已清除"
                lines.append(f"  • {f['name']:<13s} ({sz:>9s})  {f['detail']}")
            summary = "\n".join(lines)
            self.result_lbl.configure(fg=GREEN)
            self.result_var.set(f"✅ 同步成功！共写入并校验 {len(report['files'])} 项文件 → {report['target']}")
            self.app.status_var.set(f"⚡ SD 卡一键同步完成 ({len(report['files'])} 项文件已回读校验) → {report['target']}")
            self._on_drive_selected()
            messagebox.showinfo("ZPITT SD 卡同步成功", summary + "\n\n安全弹出读卡器并插回 LUMIX GF10 即可直接生效！", parent=self)
        except Exception as exc:
            self.result_lbl.configure(fg=DANGER)
            self.result_var.set(f"❌ 同步失败：{exc}")
            messagebox.showerror("SD 卡同步失败", str(exc), parent=self)


# ---------------------------------------------------------------------------
# Main ZPITT · GF10 LUT Studio Application
# ---------------------------------------------------------------------------
class GF10LutStudio(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ZPITT · GF10 LUT Studio — 机内 3D LUT 转换、选片墙、配方编辑与 SD 同步")
        self.geometry("1480x880")
        self.minsize(1260, 740)
        self.configure(bg=BG_MAIN)

        self.entries: list[core.LutEntry] = []
        self.selected_idx: int | None = None

        # ZPITT.CFG & GF10.CFG state (Feature 3)
        self.zpitt_cfg: core.ZpittConfig = core.ZpittConfig()
        self.apply_recipe_preview_var = tk.BooleanVar(value=True)
        self.startup_slot_override: int | None = None  # None = follow selected slot
        self.left_fav_filter: bool = False

        # View modes
        self.center_view_mode: str = "single"   # "single" | "wall"
        self.right_tab_mode: str = "props"      # "props" | "cfg"

        # Sample image state
        self.full_sample_rgb: np.ndarray = core.make_builtin_sample_image(760, 500)
        self.preview_base_rgb: np.ndarray = self.full_sample_rgb.copy()
        self.thumb_base_rgb: np.ndarray = core.resize_rgb_bilinear(self.full_sample_rgb, 340)
        self.sample_label_text: str = "内置标准色卡 (760×500)"

        # Single-view rendered cache for 60fps interactive split drag
        self._cache_key: tuple | None = None
        self._cached_hw_rgb: np.ndarray | None = None
        self._cached_cube_rgb: np.ndarray | None = None
        self._cached_diff: dict | None = None
        self._last_composite_rgb: np.ndarray | None = None
        self._tk_photo: tk.PhotoImage | None = None

        # Thumbnail wall state (Feature 2)
        self.wall_cols: int = 3
        self.wall_fav_only_var = tk.BooleanVar(value=False)
        self.wall_apply_recipe_var = tk.BooleanVar(value=True)
        self.wall_search_var = tk.StringVar(value="")
        self._wall_thumb_cache: dict[tuple, tuple[np.ndarray, tk.PhotoImage]] = {}
        self._wall_card_widgets: dict[int, dict] = {}
        self._wall_render_job: str | None = None
        self._wall_render_queue: list[tuple] = []
        self._wall_photos_keepalive: list[tk.PhotoImage] = []

        # Split divider state
        self.split_ratio: float = 0.5
        self._img_box: tuple[int, int, int, int] = (0, 0, 1, 1)
        self._dragging_split: bool = False
        self._syncing_controls: bool = False

        self._setup_styles()
        self._build_ui()
        self._bind_shortcuts()
        _enable_windows_dark_titlebar(self)
        self._try_autoload_initial_pack()

    # ------------------------------------------------------------------
    # Styles & Theme
    # ------------------------------------------------------------------
    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG_MAIN, foreground=FG_TEXT, font=FONT_UI)
        style.configure("TFrame", background=BG_MAIN)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("TLabel", background=BG_CARD, foreground=FG_TEXT, font=FONT_UI)
        style.configure("Muted.TLabel", background=BG_CARD, foreground=FG_MUTED, font=FONT_SM)
        style.configure("Title.TLabel", background=BG_CARD, foreground=FG_TEXT, font=FONT_TITLE)

        style.configure(
            "Zpitt.Treeview",
            background=BG_CARD,
            fieldbackground=BG_CARD,
            foreground=FG_TEXT,
            rowheight=32,
            borderwidth=0,
            bordercolor=BG_CARD,
            lightcolor=BG_CARD,
            darkcolor=BG_CARD,
            relief="flat",
            font=FONT_UI,
        )
        style.layout("Zpitt.Treeview", [("Zpitt.Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Zpitt.Treeview.Heading",
            background=BG_CARD_ALT,
            foreground=FG_MUTED,
            borderwidth=0,
            relief="flat",
            padding=(4, 7),
            font=FONT_BOLD,
        )
        style.map(
            "Zpitt.Treeview.Heading",
            background=[("active", BG_CTRL)],
            foreground=[("active", FG_TEXT)],
        )
        style.map(
            "Zpitt.Treeview",
            background=[("selected", BG_SEL)],
            foreground=[("selected", ACCENT)],
        )

        style.configure(
            "Zpitt.Vertical.TScrollbar",
            background=BG_CTRL,
            troughcolor=BG_CARD,
            bordercolor=BG_CARD,
            arrowcolor=FG_MUTED,
            relief="flat",
            width=10,
        )
        style.map("Zpitt.Vertical.TScrollbar", background=[("active", ACCENT_DIM)])

        style.configure("Zpitt.TCheckbutton", background=BG_CARD_ALT, foreground=FG_TEXT, font=FONT_UI)
        style.map("Zpitt.TCheckbutton", background=[("active", BG_CARD_ALT)])
        style.configure("Zpitt.TRadiobutton", background=BG_CARD_ALT, foreground=FG_TEXT, font=FONT_UI)
        style.map("Zpitt.TRadiobutton", background=[("active", BG_CARD_ALT)])

        style.configure(
            "Zpitt.TCombobox",
            fieldbackground=BG_CTRL,
            background=BG_CTRL,
            foreground=FG_TEXT,
            arrowcolor=ACCENT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=(8, 4),
        )
        style.map(
            "Zpitt.TCombobox",
            fieldbackground=[("readonly", BG_CTRL)],
            foreground=[("readonly", FG_TEXT)],
            selectbackground=[("readonly", BG_CTRL)],
            selectforeground=[("readonly", FG_TEXT)],
        )
        self.option_add("*TCombobox*Listbox.background", BG_CARD_ALT)
        self.option_add("*TCombobox*Listbox.foreground", FG_TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", BG_SEL)
        self.option_add("*TCombobox*Listbox.selectForeground", ACCENT)
        self.option_add("*TCombobox*Listbox.font", FONT_UI)

    def _bind_shortcuts(self) -> None:
        self.bind("<Control-o>", lambda _e: self.on_add_cubes())
        self.bind("<Control-s>", lambda _e: self.on_export_pack())
        self.bind("<Control-d>", lambda _e: self.on_open_sd_sync())
        self.bind("<Key-g>", self._on_hotkey_wall)
        self.bind("<Key-f>", self._on_hotkey_star)
        self.bind("<Delete>", self._on_delete_key)

    def _is_typing(self, event) -> bool:
        return isinstance(event.widget, (tk.Entry, tk.Text, ttk.Combobox))

    def _on_delete_key(self, event) -> None:
        if self._is_typing(event):
            return
        self.on_delete_entry()

    def _on_hotkey_wall(self, event) -> None:
        if self._is_typing(event):
            return
        self.set_center_view("wall" if self.center_view_mode == "single" else "single")

    def _on_hotkey_star(self, event) -> None:
        if self._is_typing(event):
            return
        self.on_toggle_current_star()

    # ------------------------------------------------------------------
    # Top-Level Layout Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # ---- Top Studio Header Bar ----
        top = tk.Frame(self, bg=BG_CARD, height=62, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x", side="top", padx=12, pady=(10, 8))
        top.pack_propagate(False)

        brand_wrap = tk.Frame(top, bg=BG_CARD)
        brand_wrap.pack(side="left", padx=(16, 10))
        brand_row = tk.Frame(brand_wrap, bg=BG_CARD)
        brand_row.pack(anchor="w")

        logo_col = tk.Frame(brand_row, bg=BG_CARD)
        logo_col.pack(side="left")
        tk.Label(logo_col, text="ZPITT", bg=BG_CARD, fg=ACCENT, font=FONT_BRAND).pack(anchor="w")
        tk.Frame(logo_col, bg=ACCENT, height=2).pack(fill="x", pady=(0, 1))

        tk.Frame(brand_row, bg=BORDER, width=1, height=22).pack(side="left", padx=12, pady=2)

        sub_col = tk.Frame(brand_row, bg=BG_CARD)
        sub_col.pack(side="left")
        tk.Label(sub_col, text="GF10 LUT Studio", bg=BG_CARD, fg=FG_TEXT, font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Label(
            sub_col,
            text="9×9×9 YCbCr · 网格选片墙 · ZPITT.CFG 配方 · SD 一键同步",
            bg=BG_CARD, fg=FG_MUTED, font=FONT_SM,
        ).pack(anchor="w")

        # Action toolbar on right
        btn_bar = tk.Frame(top, bg=BG_CARD)
        btn_bar.pack(side="right", padx=14)

        FlatBtn(btn_bar, "+ 导入 .cube", self.on_add_cubes, bg=BG_CTRL, hover_bg=BG_HOVER, fg=FG_TEXT, font=FONT_BOLD).pack(side="left", padx=3)
        FlatBtn(btn_bar, "+ 文件夹", self.on_add_folder).pack(side="left", padx=3)
        FlatBtn(btn_bar, "打开 BIN", self.on_open_pack).pack(side="left", padx=3)
        FlatBtn(btn_bar, "25 套基线", self.on_load_baseline_25).pack(side="left", padx=3)
        FlatBtn(btn_bar, "校验/解包", self.on_unpack_pack).pack(side="left", padx=3)
        FlatBtn(
            btn_bar, "导出 BIN", self.on_export_pack,
            bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM, font=FONT_BOLD, padx=12,
        ).pack(side="left", padx=(6, 3))
        FlatBtn(
            btn_bar,
            "⚡ 一键同步 SD 卡",
            self.on_open_sd_sync,
            bg=ACCENT,
            hover_bg=ACCENT_HOVER,
            fg=FG_DARK,
            font=FONT_BOLD,
            padx=15,
            border=ACCENT,
        ).pack(side="left", padx=(4, 0))

        # ---- Main 3-Column Studio Body ----
        body = tk.Frame(self, bg=BG_MAIN)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        body.grid_columnconfigure(0, weight=0, minsize=346)
        body.grid_columnconfigure(1, weight=1, minsize=460)
        body.grid_columnconfigure(2, weight=0, minsize=370)
        body.grid_rowconfigure(0, weight=1)

        self._build_left_list(body)
        self._build_center_workspace(body)
        self._build_right_inspector(body)

        # ---- Bottom Status Bar ----
        status_bar = tk.Frame(self, bg=BG_CARD, height=30, highlightbackground=BORDER, highlightthickness=1)
        status_bar.pack(fill="x", side="bottom", padx=12, pady=(0, 10))
        status_bar.pack_propagate(False)

        tk.Label(status_bar, text="●", bg=BG_CARD, fg=GREEN, font=("Segoe UI", 9)).pack(side="left", padx=(12, 4))
        self.status_var = tk.StringVar(value="就绪 — 支持缩略图墙选片、ZPITT.CFG 配方与星标可视化编辑、一键同步部署 SD 卡。")
        tk.Label(status_bar, textvariable=self.status_var, bg=BG_CARD, fg=FG_MUTED, font=FONT_SM, anchor="w").pack(
            side="left", fill="x", expand=True, padx=4
        )
        tk.Label(
            status_bar,
            text="Ctrl+D 同步SD  |  G 缩略图墙  |  F 星标收藏  |  Ctrl+S 导出",
            bg=BG_CARD, fg="#5E687B", font=FONT_SM,
        ).pack(side="right", padx=12)

    # ------------------------------------------------------------------
    # Left Column: LUT Slot List with Star Column & Filter
    # ------------------------------------------------------------------
    def _build_left_list(self, parent: tk.Widget) -> None:
        card = tk.Frame(parent, bg=BG_CARD, width=346, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        card.pack_propagate(False)

        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill="x", padx=12, pady=(11, 8))
        tk.Label(hdr, text="LUT 槽位列表", bg=BG_CARD, fg=FG_TEXT, font=FONT_TITLE).pack(side="left")

        self.count_badge_var = tk.StringVar(value="00 / 64")
        tk.Label(
            hdr, textvariable=self.count_badge_var, bg=BG_SEL, fg=ACCENT,
            font=FONT_MONO_SM, padx=7, pady=2,
        ).pack(side="right")

        self.btn_left_fav = FlatBtn(
            hdr, "★ 收藏 0", self.on_toggle_left_fav_filter,
            padx=8, pady=2, font=FONT_SM,
        )
        self.btn_left_fav.pack(side="right", padx=(0, 6))

        tree_wrap = tk.Frame(card, bg=BG_CARD, highlightbackground=BORDER_SOFT, highlightthickness=1)
        tree_wrap.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        cols = ("idx", "fav", "name", "size", "mode")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", style="Zpitt.Treeview", selectmode="browse")
        self.tree.heading("idx", text="#")
        self.tree.heading("fav", text="★")
        self.tree.heading("name", text="机内 OSD 名称")
        self.tree.heading("size", text="维度")
        self.tree.heading("mode", text="色域")
        self.tree.column("idx", width=28, anchor="center", stretch=False)
        self.tree.column("fav", width=26, anchor="center", stretch=False)
        self.tree.column("name", width=152, anchor="w", stretch=True)
        self.tree.column("size", width=40, anchor="center", stretch=False)
        self.tree.column("mode", width=46, anchor="center", stretch=False)

        self.tree.tag_configure("odd", background="#171C26")
        self.tree.tag_configure("even", background=BG_CARD)
        self.tree.tag_configure("starred_odd", background="#1B1F28", foreground="#FDE68A")
        self.tree.tag_configure("starred_even", background="#161A22", foreground="#FDE68A")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview, style="Zpitt.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_select_entry)
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-Button-1>", self._on_tree_double_click)

        # Compact slot management toolbar
        ops = tk.Frame(card, bg=BG_CARD)
        ops.pack(fill="x", padx=12, pady=(0, 10))
        FlatBtn(ops, "▲", lambda: self.on_move_entry(-1), padx=8, pady=4, font=FONT_SM).pack(side="left", padx=(0, 3))
        FlatBtn(ops, "▼", lambda: self.on_move_entry(1), padx=8, pady=4, font=FONT_SM).pack(side="left", padx=2)
        FlatBtn(ops, "★ 收藏", self.on_toggle_current_star, bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM, padx=8, pady=4, font=FONT_SM).pack(side="left", padx=3)
        FlatBtn(ops, "复制", self.on_duplicate_entry, padx=8, pady=4, font=FONT_SM).pack(side="left", padx=2)
        FlatBtn(ops, "删除", self.on_delete_entry, bg=DANGER_BG, hover_bg=DANGER_HOVER, fg=DANGER, border="#49262E", padx=8, pady=4, font=FONT_SM).pack(side="left", padx=2)
        FlatBtn(ops, "清空", self.on_clear_all, bg=DANGER_BG, hover_bg=DANGER_HOVER, fg=DANGER, border="#49262E", padx=8, pady=4, font=FONT_SM).pack(side="right")

        # Visual SD RAM Capacity Gauge
        cap_box = tk.Frame(card, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        cap_box.pack(fill="x", padx=12, pady=(0, 12))
        cap_hdr = tk.Frame(cap_box, bg=BG_CARD_ALT)
        cap_hdr.pack(fill="x", padx=10, pady=(7, 4))
        tk.Label(cap_hdr, text="GF10LUTS.BIN 空间占用", bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_SM).pack(side="left")
        self.pack_size_var = tk.StringVar(value="0.0 / 192.0 KiB")
        tk.Label(cap_hdr, textvariable=self.pack_size_var, bg=BG_CARD_ALT, fg=ACCENT, font=FONT_MONO_SM).pack(side="right")

        self.cap_canvas = tk.Canvas(cap_box, height=6, bg="#0F1219", highlightthickness=0)
        self.cap_canvas.pack(fill="x", padx=10, pady=(0, 8))
        self.cap_canvas.bind("<Configure>", lambda _e: self._draw_capacity_bar())

    # ------------------------------------------------------------------
    # Center Column: Dual View Switcher (Single Compare | Thumbnail Wall)
    # ------------------------------------------------------------------
    def _build_center_workspace(self, parent: tk.Widget) -> None:
        card = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=0, column=1, sticky="nsew", padx=0)

        # Top View Switcher + Sample Controls Bar
        bar1 = tk.Frame(card, bg=BG_CARD)
        bar1.pack(fill="x", padx=14, pady=(11, 6))

        view_sw = tk.Frame(bar1, bg=BG_CARD)
        view_sw.pack(side="left")
        self.btn_view_single = FlatBtn(view_sw, "▣ 单图精修对比", lambda: self.set_center_view("single"), padx=11, pady=4, font=FONT_BOLD)
        self.btn_view_single.pack(side="left", padx=(0, 4))
        self.btn_view_wall = FlatBtn(view_sw, "⊞ LUT 缩略图墙", lambda: self.set_center_view("wall"), padx=11, pady=4, font=FONT_BOLD)
        self.btn_view_wall.pack(side="left")
        self.btn_view_single.set_active(True)
        self.btn_view_wall.set_active(False)

        FlatBtn(bar1, "保存效果图", self.on_save_preview, padx=9, pady=4, font=FONT_SM).pack(side="right", padx=(4, 0))
        FlatBtn(bar1, "内置色卡", self.on_use_builtin_sample, padx=9, pady=4, font=FONT_SM).pack(side="right", padx=4)
        FlatBtn(
            bar1, "加载样张", self.on_load_sample_image,
            bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM, padx=10, pady=4, font=FONT_BOLD,
        ).pack(side="right", padx=4)

        # Stack container holding single_frame and wall_frame
        self.center_stack = tk.Frame(card, bg=BG_CARD)
        self.center_stack.pack(fill="both", expand=True)

        # ---- VIEW A: Single Interactive Split Preview ----
        self.single_frame = tk.Frame(self.center_stack, bg=BG_CARD)

        bar2 = tk.Frame(self.single_frame, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        bar2.pack(fill="x", padx=14, pady=(0, 8))

        tk.Label(bar2, text="对比视图", bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_SM).pack(side="left", padx=(10, 6), pady=6)
        self.preview_mode_var = tk.StringVar(value=PREVIEW_MODES[0][1])
        self.preview_mode_combo = ttk.Combobox(
            bar2,
            textvariable=self.preview_mode_var,
            values=[m[1] for m in PREVIEW_MODES],
            state="readonly",
            style="Zpitt.TCombobox",
            width=29,
        )
        self.preview_mode_combo.pack(side="left", pady=5)
        self.preview_mode_combo.bind("<<ComboboxSelected>>", lambda _e: self._render_composite_only())

        self.sample_info_var = tk.StringVar(value=self.sample_label_text)
        tk.Label(bar2, textvariable=self.sample_info_var, bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_SM).pack(
            side="right", padx=10
        )

        canvas_frame = tk.Frame(self.single_frame, bg=BG_CANVAS, highlightbackground=BORDER_SOFT, highlightthickness=1)
        canvas_frame.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        self.canvas = tk.Canvas(canvas_frame, bg=BG_CANVAS, highlightthickness=0, cursor="sb_h_double_arrow")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Button-1>", self._on_canvas_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)

        foot = tk.Frame(self.single_frame, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        foot.pack(fill="x", padx=14, pady=(0, 12))
        self.fidelity_var = tk.StringVar(value="准备就绪 — 导入或选中 LUT 即可查看 9×9×9 硬件量化精度。")
        self.fidelity_lbl = tk.Label(
            foot, textvariable=self.fidelity_var, bg=BG_CARD_ALT, fg=GREEN,
            font=FONT_MONO_SM, anchor="w", padx=10, pady=7,
        )
        self.fidelity_lbl.pack(fill="x")

        # ---- VIEW B: LUT Thumbnail Wall / Contact Sheet Picker (Feature 2) ----
        self.wall_frame = tk.Frame(self.center_stack, bg=BG_CARD)

        wbar = tk.Frame(self.wall_frame, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        wbar.pack(fill="x", padx=14, pady=(0, 8))

        tk.Label(wbar, text="筛选", bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_SM).pack(side="left", padx=(10, 4), pady=6)
        s_wrap = tk.Frame(wbar, bg=BG_CTRL, highlightbackground=BORDER, highlightthickness=1)
        s_wrap.pack(side="left", pady=4)
        self.wall_search_entry = tk.Entry(
            s_wrap, textvariable=self.wall_search_var, bg=BG_CTRL, fg=FG_TEXT,
            insertbackground=ACCENT, relief="flat", width=13, font=FONT_SM,
        )
        self.wall_search_entry.pack(padx=6, pady=3)
        self.wall_search_var.trace_add("write", lambda *_a: self._schedule_wall_rebuild())

        ttk.Checkbutton(
            wbar, text="仅★收藏", variable=self.wall_fav_only_var,
            style="Zpitt.TCheckbutton", command=self._schedule_wall_rebuild,
        ).pack(side="left", padx=(8, 4))

        ttk.Checkbutton(
            wbar, text="套用配方", variable=self.wall_apply_recipe_var,
            style="Zpitt.TCheckbutton", command=self._schedule_wall_rebuild,
        ).pack(side="left", padx=4)

        FlatBtn(wbar, "📷 导出拼图", self.on_export_contact_sheet, padx=8, pady=3, font=FONT_SM).pack(side="right", padx=(4, 8), pady=4)

        col_sw = tk.Frame(wbar, bg=BG_CARD_ALT)
        col_sw.pack(side="right", padx=4, pady=4)
        self._wall_col_btns: dict[int, FlatBtn] = {}
        for col_n in (2, 3, 4):
            b = FlatBtn(col_sw, f"{col_n}列", lambda n=col_n: self.set_wall_cols(n), padx=7, pady=2, font=FONT_SM)
            b.pack(side="left", padx=1)
            b.set_active(col_n == self.wall_cols)
            self._wall_col_btns[col_n] = b

        wall_box = tk.Frame(self.wall_frame, bg=BG_CANVAS, highlightbackground=BORDER_SOFT, highlightthickness=1)
        wall_box.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        self.wall_canvas = tk.Canvas(wall_box, bg=BG_CANVAS, highlightthickness=0)
        wall_sb = ttk.Scrollbar(wall_box, orient="vertical", command=self.wall_canvas.yview, style="Zpitt.Vertical.TScrollbar")
        self.wall_canvas.configure(yscrollcommand=wall_sb.set)
        self.wall_canvas.pack(side="left", fill="both", expand=True)
        wall_sb.pack(side="right", fill="y")

        self.wall_inner = tk.Frame(self.wall_canvas, bg=BG_CANVAS)
        self._wall_win_id = self.wall_canvas.create_window((0, 0), window=self.wall_inner, anchor="nw")
        self.wall_inner.bind("<Configure>", lambda _e: self.wall_canvas.configure(scrollregion=self.wall_canvas.bbox("all")))
        self.wall_canvas.bind("<Configure>", self._on_wall_canvas_configure)
        self._bind_mousewheel(self.wall_canvas, self.wall_canvas)
        self._bind_mousewheel(self.wall_inner, self.wall_canvas)

        wfoot = tk.Frame(self.wall_frame, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        wfoot.pack(fill="x", padx=14, pady=(0, 12))
        self.wall_status_var = tk.StringVar(value="单击卡片选中 · 双击进入单图分屏对比 · 点右上角 ☆/★ 收藏到 ZPITT.CFG")
        tk.Label(wfoot, textvariable=self.wall_status_var, bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_SM, anchor="w", padx=10, pady=6).pack(fill="x")

        # Default visible: Single View
        self.single_frame.pack(fill="both", expand=True)

    # ------------------------------------------------------------------
    # Right Column: Tabbed Inspector (LUT 属性 | ZPITT.CFG 配方)
    # ------------------------------------------------------------------
    def _build_right_inspector(self, parent: tk.Widget) -> None:
        card = tk.Frame(parent, bg=BG_CARD, width=370, highlightbackground=BORDER, highlightthickness=1)
        card.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        card.pack_propagate(False)

        # Tab Switcher Header
        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill="x", padx=12, pady=(11, 8))
        self.btn_tab_props = FlatBtn(hdr, "LUT 属性", lambda: self.set_right_tab("props"), padx=12, pady=4, font=FONT_BOLD)
        self.btn_tab_props.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.btn_tab_cfg = FlatBtn(hdr, "ZPITT.CFG 配方", lambda: self.set_right_tab("cfg"), padx=12, pady=4, font=FONT_BOLD)
        self.btn_tab_cfg.pack(side="left", fill="x", expand=True)
        self.btn_tab_props.set_active(True)
        self.btn_tab_cfg.set_active(False)

        self.right_stack = tk.Frame(card, bg=BG_CARD)
        self.right_stack.pack(fill="both", expand=True)

        self._build_right_tab_props(self.right_stack)
        self._build_right_tab_cfg(self.right_stack)
        self.tab_props_frame.pack(fill="both", expand=True)

    def _build_right_tab_props(self, parent: tk.Widget) -> None:
        f = tk.Frame(parent, bg=BG_CARD)
        self.tab_props_frame = f

        # 1. ZPITT In-Camera HUD Mini Preview + ASCII Name Editor
        osd_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        osd_card.pack(fill="x", padx=12, pady=(0, 9))

        sim_hud = tk.Frame(osd_card, bg="#0F131C", highlightbackground=ACCENT_DIM, highlightthickness=1)
        sim_hud.pack(fill="x", padx=10, pady=(10, 8))
        sim_top = tk.Frame(sim_hud, bg="#0F131C")
        sim_top.pack(fill="x", padx=8, pady=(5, 2))
        tk.Label(sim_top, text="●", bg="#0F131C", fg=GREEN, font=("Segoe UI", 8)).pack(side="left", padx=(0, 4))
        self.osd_slot_var = tk.StringVar(value="ZPITT LIVE")
        tk.Label(sim_top, textvariable=self.osd_slot_var, bg="#0F131C", fg=GREEN, font=("Bahnschrift", 9, "bold")).pack(side="left")
        self.osd_recipe_badge_var = tk.StringVar(value="100% 机内可调")
        tk.Label(sim_top, textvariable=self.osd_recipe_badge_var, bg="#0F131C", fg=ACCENT, font=FONT_SM).pack(side="right")

        self.osd_preview_var = tk.StringVar(value="—")
        tk.Label(sim_hud, textvariable=self.osd_preview_var, bg="#0F131C", fg=FG_TEXT, font=("Bahnschrift", 12, "bold"), anchor="w").pack(
            fill="x", padx=8, pady=(0, 6)
        )

        hdr_n = tk.Frame(osd_card, bg=BG_CARD_ALT)
        hdr_n.pack(fill="x", padx=10)
        tk.Label(hdr_n, text="机内菜单名称 (纯 ASCII)", bg=BG_CARD_ALT, fg=FG_SUB, font=FONT_SM).pack(side="left")
        self.name_len_var = tk.StringVar(value="0 / 23")
        tk.Label(hdr_n, textvariable=self.name_len_var, bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_MONO_SM).pack(side="right")

        entry_wrap = tk.Frame(osd_card, bg=BG_CTRL, highlightbackground=BORDER, highlightthickness=1)
        entry_wrap.pack(fill="x", padx=10, pady=(4, 10))
        self.name_var = tk.StringVar()
        self.name_entry = tk.Entry(
            entry_wrap, textvariable=self.name_var, bg=BG_CTRL, fg=FG_TEXT,
            insertbackground=ACCENT, relief="flat", font=("Consolas", 10, "bold"),
        )
        self.name_entry.pack(fill="x", padx=8, pady=5)
        self.name_var.trace_add("write", self._on_name_changed)

        # 2. Conversion Options Card
        opt_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        opt_card.pack(fill="x", padx=12, pady=(0, 9))

        opt_hdr = tk.Frame(opt_card, bg=BG_CARD_ALT)
        opt_hdr.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(opt_hdr, text="色域转换选项", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        tk.Label(opt_hdr, text="全量 100% 精度", bg=BG_SEL, fg=ACCENT, font=FONT_SM, padx=6, pady=1).pack(side="right")

        self.clip_var = tk.BooleanVar(value=False)
        ttk.Radiobutton(
            opt_card, text="Delta 模式（推荐，平滑保留超色域）",
            variable=self.clip_var, value=False, style="Zpitt.TRadiobutton",
            command=self._on_convert_option_changed,
        ).pack(anchor="w", padx=10, pady=(2, 2))
        ttk.Radiobutton(
            opt_card, text="Clip 模式（硬裁剪 [0,1] 越界输出）",
            variable=self.clip_var, value=True, style="Zpitt.TRadiobutton",
            command=self._on_convert_option_changed,
        ).pack(anchor="w", padx=10, pady=(0, 5))

        self.vlog_var = tk.BooleanVar(value=False)
        self.vlog_chk = ttk.Checkbutton(
            opt_card, text="启用 V-Log Lift 采样点（普通照片勿勾）",
            variable=self.vlog_var, style="Zpitt.TCheckbutton",
            command=self._on_convert_option_changed,
        )
        self.vlog_chk.pack(anchor="w", padx=10, pady=(0, 5))

        self.no_cube_warn_var = tk.StringVar(value="")
        tk.Label(
            opt_card, textvariable=self.no_cube_warn_var, bg=BG_CARD_ALT, fg=ACCENT,
            font=FONT_SM, wraplength=310, justify="left",
        ).pack(anchor="w", padx=10)

        btn_all_wrap = tk.Frame(opt_card, bg=BG_CARD_ALT)
        btn_all_wrap.pack(fill="x", padx=10, pady=(4, 9))
        FlatBtn(btn_all_wrap, "将色域模式批量应用到全部 .cube", self.on_apply_params_to_all, pady=4, font=FONT_SM).pack(fill="x")

        # 3. Live RGB Histogram Card
        hist_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        hist_card.pack(fill="x", padx=12, pady=(0, 9))

        hist_hdr = tk.Frame(hist_card, bg=BG_CARD_ALT)
        hist_hdr.pack(fill="x", padx=10, pady=(7, 3))
        tk.Label(hist_hdr, text="实时 RGB 色彩直方图", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        tk.Label(hist_hdr, text="R  G  B  Luma", bg=BG_CARD_ALT, fg=FG_MUTED, font=FONT_MONO_SM).pack(side="right")

        self.hist_canvas = tk.Canvas(hist_card, height=82, bg="#0B0D13", highlightthickness=0)
        self.hist_canvas.pack(fill="x", padx=10, pady=(0, 9))
        self.hist_canvas.bind("<Configure>", lambda _e: self._draw_histogram())

        # 4. Technical Readout Card
        tech_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        tech_card.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        tk.Label(tech_card, text="硬件表与校验签名", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(anchor="w", padx=10, pady=(7, 3))
        self.tech_text = tk.Text(
            tech_card, height=6, bg="#0F1219", fg=FG_SUB, font=FONT_MONO_SM,
            relief="flat", state="disabled", wrap="word", padx=8, pady=6,
        )
        self.tech_text.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def _build_right_tab_cfg(self, parent: tk.Widget) -> None:
        """Feature 3: Visual ZPITT.CFG Editor (Stars + Real-Time Recipe + Dual Mix + HUD Prefs)."""
        outer = tk.Frame(parent, bg=BG_CARD)
        self.tab_cfg_frame = outer

        # Scrollable container so every control stays accessible even at min height 740px
        cfg_cv = tk.Canvas(outer, bg=BG_CARD, highlightthickness=0)
        cfg_sb = ttk.Scrollbar(outer, orient="vertical", command=cfg_cv.yview, style="Zpitt.Vertical.TScrollbar")
        cfg_cv.configure(yscrollcommand=cfg_sb.set)
        cfg_cv.pack(side="left", fill="both", expand=True)
        cfg_sb.pack(side="right", fill="y")

        f = tk.Frame(cfg_cv, bg=BG_CARD)
        win_id = cfg_cv.create_window((0, 0), window=f, anchor="nw")
        f.bind("<Configure>", lambda _e: cfg_cv.configure(scrollregion=cfg_cv.bbox("all")))
        cfg_cv.bind("<Configure>", lambda e: cfg_cv.itemconfigure(win_id, width=e.width))
        self._bind_mousewheel(cfg_cv, cfg_cv)
        self._bind_mousewheel(f, cfg_cv)

        # ---- Card 1: Real-Time Film Recipe & Strength ----
        rec_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        rec_card.pack(fill="x", padx=10, pady=(0, 8))

        rh = tk.Frame(rec_card, bg=BG_CARD_ALT)
        rh.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(rh, text="机内配方预调 (位级一致)", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        FlatBtn(rh, "归零", self.on_reset_recipe, padx=8, pady=2, font=FONT_SM).pack(side="right")

        ttk.Checkbutton(
            rec_card, text="在样张与直方图中实时模拟机内配方",
            variable=self.apply_recipe_preview_var, style="Zpitt.TCheckbutton",
            command=self._on_cfg_preview_toggle,
        ).pack(anchor="w", padx=10, pady=(0, 5))

        # Quick style preset chips
        pre_row = tk.Frame(rec_card, bg=BG_CARD_ALT)
        pre_row.pack(fill="x", padx=10, pady=(0, 6))
        for pname, pvals in RECIPE_PRESETS:
            FlatBtn(
                pre_row, pname, lambda pv=pvals, pn=pname: self.on_apply_recipe_preset(pn, pv),
                padx=6, pady=2, font=FONT_SM,
            ).pack(side="left", expand=True, fill="x", padx=2)

        sl_box = tk.Frame(rec_card, bg=BG_CARD_ALT)
        sl_box.pack(fill="x", padx=10, pady=(2, 8))

        self.sl_strength = RecipeStepperSlider(
            sl_box, label="LUT 强度 Strength (0..100%)", min_val=0, max_val=100, step=10, default_val=100, unit="%",
            on_change=lambda v: self._on_recipe_param("strength_pct", v),
        )
        self.sl_strength.pack(fill="x", pady=2)

        self.sl_fade = RecipeStepperSlider(
            sl_box, label="胶片褪色 Fade (0..+10)", min_val=0, max_val=10, step=1, default_val=0,
            on_change=lambda v: self._on_recipe_param("fade", v),
        )
        self.sl_fade.pack(fill="x", pady=2)

        self.sl_sat = RecipeStepperSlider(
            sl_box, label="色彩饱和 Saturation (-5..+5)", min_val=-5, max_val=5, step=1, default_val=0, signed=True,
            on_change=lambda v: self._on_recipe_param("sat", v),
        )
        self.sl_sat.pack(fill="x", pady=2)

        self.sl_temp = RecipeStepperSlider(
            sl_box, label="色温暖冷 Warmth (-5..+5)", min_val=-5, max_val=5, step=1, default_val=0, signed=True,
            on_change=lambda v: self._on_recipe_param("temp", v),
        )
        self.sl_temp.pack(fill="x", pady=2)

        self.sl_tint = RecipeStepperSlider(
            sl_box, label="绿/洋红 Tint (-5..+5)", min_val=-5, max_val=5, step=1, default_val=0, signed=True,
            on_change=lambda v: self._on_recipe_param("tint", v),
        )
        self.sl_tint.pack(fill="x", pady=2)

        # ---- Card 2: Dual LUT Mix ----
        mix_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        mix_card.pack(fill="x", padx=10, pady=(0, 8))

        mh = tk.Frame(mix_card, bg=BG_CARD_ALT)
        mh.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(mh, text="双 LUT 混色 Dual Mix", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        FlatBtn(mh, "关闭混色", self.on_clear_mix, padx=8, pady=2, font=FONT_SM).pack(side="right")

        self.mix_sub_var = tk.StringVar(value="00 OFF (关闭混色)")
        self.mix_sub_combo = ttk.Combobox(
            mix_card, textvariable=self.mix_sub_var, state="readonly", style="Zpitt.TCombobox",
        )
        self.mix_sub_combo.pack(fill="x", padx=10, pady=(2, 6))
        self.mix_sub_combo.bind("<<ComboboxSelected>>", self._on_mix_sub_selected)

        mix_sl_wrap = tk.Frame(mix_card, bg=BG_CARD_ALT)
        mix_sl_wrap.pack(fill="x", padx=10, pady=(0, 8))
        self.sl_mix_pct = RecipeStepperSlider(
            mix_sl_wrap, label="副 LUT 混合比例 Mix Ratio (0..100%)", min_val=0, max_val=100, step=10, default_val=0, unit="%",
            on_change=lambda v: self._on_recipe_param("mix_pct", v),
        )
        self.sl_mix_pct.pack(fill="x")

        # ---- Card 3: Favorites & In-Camera HUD Preferences ----
        hud_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        hud_card.pack(fill="x", padx=10, pady=(0, 8))

        hh = tk.Frame(hud_card, bg=BG_CARD_ALT)
        hh.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(hh, text="星标收藏 & 机内菜单偏好", bg=BG_CARD_ALT, fg=FG_TEXT, font=FONT_BOLD).pack(side="left")
        self.cfg_fav_badge_var = tk.StringVar(value="★ 0 / 0")
        tk.Label(hh, textvariable=self.cfg_fav_badge_var, bg=BG_SEL, fg=ACCENT, font=FONT_MONO_SM, padx=6, pady=1).pack(side="right")

        fav_ops = tk.Frame(hud_card, bg=BG_CARD_ALT)
        fav_ops.pack(fill="x", padx=10, pady=(2, 6))
        FlatBtn(fav_ops, "★ 收藏/取消当前", self.on_toggle_current_star, bg=BG_SEL, hover_bg="#4D3A19", fg=ACCENT, border=ACCENT_DIM, padx=8, pady=3, font=FONT_SM).pack(side="left", fill="x", expand=True, padx=(0, 4))
        FlatBtn(fav_ops, "清空全部星标", self.on_clear_all_stars, padx=8, pady=3, font=FONT_SM).pack(side="left", fill="x", expand=True)

        self.cfg_fav_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            hud_card, text="机内默认仅显示星标收藏 (fav_only)",
            variable=self.cfg_fav_only_var, style="Zpitt.TCheckbutton",
            command=self._on_hud_pref_changed,
        ).pack(anchor="w", padx=10, pady=2)

        self.cfg_mini_mode_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            hud_card, text="机内默认迷你底部预览条 (mini_mode)",
            variable=self.cfg_mini_mode_var, style="Zpitt.TCheckbutton",
            command=self._on_hud_pref_changed,
        ).pack(anchor="w", padx=10, pady=(2, 6))

        tk.Label(hud_card, text="机内菜单背景透明度 (ui_opacity)", bg=BG_CARD_ALT, fg=FG_SUB, font=FONT_SM).pack(anchor="w", padx=10, pady=(0, 3))
        op_row = tk.Frame(hud_card, bg=BG_CARD_ALT)
        op_row.pack(fill="x", padx=10, pady=(0, 7))
        self._opacity_btns: dict[int, FlatBtn] = {}
        for oid, olabel in ((0, "通透 45%"), (1, "磨砂 60%"), (2, "深色 82%")):
            b = FlatBtn(op_row, olabel, lambda v=oid: self._set_ui_opacity(v), padx=6, pady=3, font=FONT_SM)
            b.pack(side="left", fill="x", expand=True, padx=2)
            b.set_active(oid == 0)
            self._opacity_btns[oid] = b

        tk.Label(hud_card, text="开机默认启用槽位 (GF10.CFG)", bg=BG_CARD_ALT, fg=FG_SUB, font=FONT_SM).pack(anchor="w", padx=10, pady=(0, 3))
        self.startup_slot_var = tk.StringVar(value="跟随当前选中槽位")
        self.startup_slot_combo = ttk.Combobox(
            hud_card, textvariable=self.startup_slot_var, state="readonly", style="Zpitt.TCombobox",
        )
        self.startup_slot_combo.pack(fill="x", padx=10, pady=(0, 9))
        self.startup_slot_combo.bind("<<ComboboxSelected>>", self._on_startup_slot_selected)

        # ---- Card 4: ZPITT.CFG Binary Read / Save / SD Sync ----
        io_card = tk.Frame(f, bg=BG_CARD_ALT, highlightbackground=BORDER_SOFT, highlightthickness=1)
        io_card.pack(fill="x", padx=10, pady=(0, 12))

        self.cfg_crc_var = tk.StringVar(value="ZPT1 v1 · 32 B · CRC32=0x00000000")
        tk.Label(
            io_card, textvariable=self.cfg_crc_var, bg="#0F1219", fg=GREEN, font=FONT_MONO_SM,
            anchor="w", padx=8, pady=5,
        ).pack(fill="x", padx=10, pady=(9, 6))

        io_btns = tk.Frame(io_card, bg=BG_CARD_ALT)
        io_btns.pack(fill="x", padx=10, pady=(0, 9))
        FlatBtn(io_btns, "打开 CFG", self.on_open_zpitt_cfg, padx=8, pady=5, font=FONT_SM).pack(side="left", fill="x", expand=True, padx=(0, 3))
        FlatBtn(io_btns, "保存 CFG", self.on_save_zpitt_cfg, padx=8, pady=5, font=FONT_SM).pack(side="left", fill="x", expand=True, padx=3)
        FlatBtn(
            io_btns, "⚡ 同步 SD", self.on_open_sd_sync,
            bg=ACCENT, hover_bg=ACCENT_HOVER, fg=FG_DARK, border=ACCENT, font=FONT_BOLD, padx=8, pady=5,
        ).pack(side="left", fill="x", expand=True, padx=(3, 0))

    # ------------------------------------------------------------------
    # Mousewheel Helper
    # ------------------------------------------------------------------
    def _bind_mousewheel(self, widget: tk.Widget, target_canvas: tk.Canvas) -> None:
        def _on_wheel(event):
            delta = -1 if event.delta > 0 else 1
            target_canvas.yview_scroll(delta * 3, "units")
            return "break"

        widget.bind("<Enter>", lambda _e: target_canvas.bind_all("<MouseWheel>", _on_wheel))
        widget.bind("<Leave>", lambda _e: target_canvas.unbind_all("<MouseWheel>"))

    # ------------------------------------------------------------------
    # View & Tab Switching
    # ------------------------------------------------------------------
    def set_center_view(self, mode: str) -> None:
        if mode not in ("single", "wall") or mode == self.center_view_mode:
            return
        self.center_view_mode = mode
        self.btn_view_single.set_active(mode == "single")
        self.btn_view_wall.set_active(mode == "wall")
        if mode == "single":
            self._cancel_wall_render()
            self.wall_frame.pack_forget()
            self.single_frame.pack(fill="both", expand=True)
            self._recompute_and_draw_preview()
        else:
            self.single_frame.pack_forget()
            self.wall_frame.pack(fill="both", expand=True)
            self._schedule_wall_rebuild()

    def set_right_tab(self, tab: str) -> None:
        if tab not in ("props", "cfg") or tab == self.right_tab_mode:
            return
        self.right_tab_mode = tab
        self.btn_tab_props.set_active(tab == "props")
        self.btn_tab_cfg.set_active(tab == "cfg")
        if tab == "props":
            self.tab_cfg_frame.pack_forget()
            self.tab_props_frame.pack(fill="both", expand=True)
            self._draw_histogram()
        else:
            self.tab_props_frame.pack_forget()
            self.tab_cfg_frame.pack(fill="both", expand=True)
            self._sync_cfg_panel()

    def set_wall_cols(self, cols: int) -> None:
        self.wall_cols = max(2, min(4, int(cols)))
        for n, btn in self._wall_col_btns.items():
            btn.set_active(n == self.wall_cols)
        self._schedule_wall_rebuild()

    # ------------------------------------------------------------------
    # Data Management, Stars & Tree Sync
    # ------------------------------------------------------------------
    def _try_autoload_initial_pack(self) -> None:
        default_pack = WS_ROOT / "m0_output" / "GF10LUTS.BIN"
        if default_pack.is_file():
            try:
                _, loaded = core.unpack_gf10luts(default_pack.read_bytes())
                if loaded:
                    self.entries = loaded
                    self._refresh_tree(select_idx=0)
                    self.status_var.set(f"已自动载入 {len(loaded)} 套默认基线 LUT（{default_pack.name}）")
                    return
            except Exception:
                pass
        cube_root = Path(r"C:\Users\ZP\Desktop\LUMIX GF10逆向固件")
        manifest_path = WS_ROOT / "a1_offline_candidate" / "tables" / "manifest.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                can_load_cubes = all((cube_root / r["snapshot_file"]).is_file() for r in manifest["tables"])
                if can_load_cubes:
                    self._load_baseline_25(silent=True)
                    return
            except Exception:
                pass
        self._refresh_tree(select_idx=None)

    def get_startup_slot_idx(self) -> int:
        if not self.entries:
            return 0
        if self.startup_slot_override is not None:
            return max(0, min(len(self.entries), self.startup_slot_override))
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.entries):
            return self.selected_idx + 1
        return 1

    def _draw_capacity_bar(self) -> None:
        c = self.cap_canvas
        w = max(10, c.winfo_width())
        h = max(4, c.winfo_height())
        c.delete("all")
        n = len(self.entries)
        frac = min(1.0, n / float(core.GF10LUTS_MAX_ENTRIES))
        fill_col = DANGER if n >= core.GF10LUTS_MAX_ENTRIES else (ACCENT if n > 0 else BG_CTRL)
        if frac > 0:
            c.create_rectangle(0, 0, max(3, int(round(w * frac))), h, fill=fill_col, outline="")

    def _refresh_all_after_cfg_change(self, *, select_idx: int | None = None) -> None:
        self.zpitt_cfg.sanitize(len(self.entries))
        self._refresh_tree(select_idx=select_idx if select_idx is not None else self.selected_idx)
        self._sync_cfg_panel()
        if self.center_view_mode == "wall":
            self._schedule_wall_rebuild()

    def _refresh_tree(self, *, select_idx: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        self.zpitt_cfg.sanitize(len(self.entries))

        visible_indices: list[int] = []
        for idx, e in enumerate(self.entries):
            starred = self.zpitt_cfg.is_fav(idx + 1)
            if self.left_fav_filter and not starred:
                continue
            visible_indices.append(idx)
            sz = f"{e.src_cube_size}³" if e.src_cube_size else "raw"
            mode = "clip" if e.clip else "delta"
            if e.vlog_lift:
                mode += "+V"
            fav_ch = "★" if starred else "·"
            if starred:
                tag = "starred_odd" if (idx % 2 == 1) else "starred_even"
            else:
                tag = "odd" if (idx % 2 == 1) else "even"
            self.tree.insert(
                "", "end", iid=str(idx),
                values=(f"{idx + 1:02d}", fav_ch, e.name, sz, mode),
                tags=(tag,),
            )

        n = len(self.entries)
        fav_n = self.zpitt_cfg.fav_count(n)
        total_b = (core.GF10LUTS_HEADER_SIZE + n * core.GF10LUTS_ENTRY_SIZE) if n else 0
        self.count_badge_var.set(f"{n:02d} / {core.GF10LUTS_MAX_ENTRIES}")
        self.btn_left_fav.configure(text=f"★ 收藏 {fav_n}")
        self.btn_left_fav.set_active(self.left_fav_filter)
        self.pack_size_var.set(f"{total_b / 1024:.1f} / 192.0 KiB")
        self._draw_capacity_bar()
        self._sync_cfg_panel()

        if n == 0:
            self.selected_idx = None
            self._sync_inspector()
            self._recompute_and_draw_preview()
            if self.center_view_mode == "wall":
                self._schedule_wall_rebuild()
            return

        if select_idx is None:
            select_idx = 0 if self.selected_idx is None else min(self.selected_idx, n - 1)
        select_idx = max(0, min(select_idx, n - 1))
        self.selected_idx = select_idx
        if str(select_idx) in self.tree.get_children():
            self.tree.selection_set(str(select_idx))
            self.tree.see(str(select_idx))
        elif visible_indices:
            self.selected_idx = visible_indices[0]
            self.tree.selection_set(str(self.selected_idx))
            self.tree.see(str(self.selected_idx))

        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall":
            self._schedule_wall_rebuild()

    def _sync_inspector(self) -> None:
        self._syncing_controls = True
        try:
            e = self.entries[self.selected_idx] if (self.selected_idx is not None and self.selected_idx < len(self.entries)) else None
            if e is None:
                self.name_var.set("")
                self.name_len_var.set("0 / 23")
                self.osd_slot_var.set("ZPITT LIVE")
                self.osd_recipe_badge_var.set("100% 机内可调")
                self.osd_preview_var.set("未选择 LUT")
                self.clip_var.set(False)
                self.vlog_var.set(False)
                self.no_cube_warn_var.set("")
                self._set_tech_text("尚未选中任何 LUT。\n点击顶部「+ 导入 .cube」或「25 套基线」开始。")
                return

            idx1 = self.selected_idx + 1
            starred = self.zpitt_cfg.is_fav(idx1)
            star_prefix = "★ " if starred else ""

            self.name_var.set(e.name)
            self.name_len_var.set(f"{len(e.name)} / {core.GF10LUTS_NAME_MAX_CHARS}")
            self.osd_slot_var.set(f"ZPITT #{idx1:02d}")
            if not self.zpitt_cfg.is_neutral(len(self.entries)):
                btxt = f"{self.zpitt_cfg.strength_pct}%"
                if self.zpitt_cfg.mix_idx > 0 and self.zpitt_cfg.mix_pct > 0:
                    btxt += f" · MIX #{self.zpitt_cfg.mix_idx:02d}"
                else:
                    btxt += " · 配方生效"
                self.osd_recipe_badge_var.set(btxt)
            else:
                self.osd_recipe_badge_var.set("100% 机内可调")
            self.osd_preview_var.set(f"{star_prefix}{e.name}")
            self.clip_var.set(e.clip)
            self.vlog_var.set(e.vlog_lift)

            has_cube = e.cube_data is not None
            self.vlog_chk.configure(state="normal" if has_cube else "disabled")
            if has_cube:
                self.no_cube_warn_var.set("")
                dec = e.cube_data.get("max_decimals", 0)
                shaper = "含 1D Shaper" if e.cube_data.get("shaper_1d") is not None else "纯 3D LUT"
                src_desc = f"{e.src_cube_size}³ ({shaper}, {dec} 位小数)"
            else:
                self.no_cube_warn_var.set("注：该条目来自已打包二进制（无源 .cube），支持改名/排序/预览/重打包。")
                src_desc = "已打包 2916B 硬件表"

            info = (
                f"槽位偏移 : #{idx1:02d} (+0x{core.GF10LUTS_HEADER_SIZE + self.selected_idx * core.GF10LUTS_ENTRY_SIZE:05X})\n"
                f"收藏状态 : {'★ 已加入 ZPITT 收藏夹' if starred else '未收藏（按 F 键切换）'}\n"
                f"来源格式 : {src_desc}\n"
                f"源文件名 : {Path(e.source_path).name if e.source_path else '(BIN 解包)'}\n"
                f"硬件签名 : 0x{e.sig0:08X} / 0x{e.sig1:08X}\n"
                f"SHA-256  : {e.table_sha256[:28]}..."
            )
            self._set_tech_text(info)
        finally:
            self._syncing_controls = False

    def _sync_cfg_panel(self) -> None:
        self._syncing_controls = True
        try:
            n = len(self.entries)
            cfg = self.zpitt_cfg.sanitize(n)
            self.sl_strength.set(cfg.strength_pct)
            self.sl_fade.set(cfg.fade)
            self.sl_sat.set(cfg.sat)
            self.sl_temp.set(cfg.temp)
            self.sl_tint.set(cfg.tint)
            self.sl_mix_pct.set(cfg.mix_pct)
            self.sl_mix_pct.set_enabled(n > 0)

            # Populate Dual Mix combobox
            mix_opts = ["00 OFF (关闭混色)"] + [f"#{i + 1:02d} {e.name}" for i, e in enumerate(self.entries)]
            self.mix_sub_combo.configure(values=mix_opts)
            self.mix_sub_combo.current(cfg.mix_idx if 0 <= cfg.mix_idx < len(mix_opts) else 0)

            # Populate startup slot combobox (GF10.CFG)
            st_opts = ["跟随当前选中槽位", "00 OFF (原厂格调)"] + [f"#{i + 1:02d} {e.name}" for i, e in enumerate(self.entries)]
            self.startup_slot_combo.configure(values=st_opts)
            if self.startup_slot_override is None:
                self.startup_slot_combo.current(0)
            else:
                clamped = max(0, min(n, self.startup_slot_override))
                self.startup_slot_override = clamped
                self.startup_slot_combo.current(1 + clamped)

            # Favorites & HUD toggles
            fav_n = cfg.fav_count(n)
            self.cfg_fav_badge_var.set(f"★ {fav_n} / {n}")
            self.cfg_fav_only_var.set(cfg.fav_only)
            self.cfg_mini_mode_var.set(cfg.mini_mode)
            for oid, btn in self._opacity_btns.items():
                btn.set_active(oid == cfg.ui_opacity)

            # Live 32-byte CRC32 readout + tab indicator dot
            raw = cfg.to_bytes()
            crc = struct.unpack_from("<I", raw, 28)[0]
            self.cfg_crc_var.set(f"ZPT1 v1 · 32 B · CRC32=0x{crc:08X} · ★{fav_n}")

            has_custom = (not cfg.is_neutral(n)) or fav_n > 0 or cfg.ui_opacity != 0 or cfg.mini_mode or cfg.fav_only
            self.btn_tab_cfg.configure(text="ZPITT.CFG 配方 ●" if has_custom else "ZPITT.CFG 配方")
        finally:
            self._syncing_controls = False

    def _set_tech_text(self, text: str) -> None:
        self.tech_text.configure(state="normal")
        self.tech_text.delete("1.0", "end")
        self.tech_text.insert("1.0", text)
        self.tech_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # Event Handlers: List Selection, Stars, Import / Export / Reorder
    # ------------------------------------------------------------------
    def _on_tree_click(self, event) -> str | None:
        region = self.tree.identify("region", event.x, event.y)
        if region != "cell":
            return None
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if col == "#2" and row_id:
            idx = int(row_id)
            self.toggle_star_at(idx)
            return "break"
        return None

    def _on_tree_double_click(self, _event) -> None:
        if self.selected_idx is not None and self.center_view_mode == "wall":
            self.set_center_view("single")

    def on_select_entry(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if idx != self.selected_idx:
            self.selected_idx = idx
            self._sync_inspector()
            self._recompute_and_draw_preview()
            if self.center_view_mode == "wall":
                self._highlight_wall_selection()

    def toggle_star_at(self, idx0: int) -> None:
        if not (0 <= idx0 < len(self.entries)):
            return
        new_state = self.zpitt_cfg.toggle_fav(idx0 + 1)
        e = self.entries[idx0]
        self.status_var.set(f"{'★ 已收藏' if new_state else '已取消收藏'} #{idx0 + 1:02d} {e.name}（将随 ZPITT.CFG 同步）")
        if self.left_fav_filter and not new_state:
            self._refresh_tree(select_idx=self.selected_idx)
        else:
            # Update just this row smoothly without losing scroll position
            if str(idx0) in self.tree.get_children():
                sz = f"{e.src_cube_size}³" if e.src_cube_size else "raw"
                mode = "clip" if e.clip else "delta"
                if e.vlog_lift:
                    mode += "+V"
                tag = ("starred_odd" if idx0 % 2 else "starred_even") if new_state else ("odd" if idx0 % 2 else "even")
                self.tree.item(str(idx0), values=(f"{idx0 + 1:02d}", "★" if new_state else "·", e.name, sz, mode), tags=(tag,))
            self.btn_left_fav.configure(text=f"★ 收藏 {self.zpitt_cfg.fav_count(len(self.entries))}")
            self._sync_inspector()
            self._sync_cfg_panel()
            if self.center_view_mode == "wall":
                if self.wall_fav_only_var.get() and not new_state:
                    self._schedule_wall_rebuild()
                else:
                    self._update_wall_card_star(idx0, new_state)

    def on_toggle_current_star(self) -> None:
        if self.selected_idx is not None:
            self.toggle_star_at(self.selected_idx)

    def on_toggle_left_fav_filter(self) -> None:
        self.left_fav_filter = not self.left_fav_filter
        self._refresh_tree(select_idx=self.selected_idx)

    def on_clear_all_stars(self) -> None:
        if self.zpitt_cfg.fav_count(len(self.entries)) == 0:
            return
        self.zpitt_cfg.clear_favs()
        self.left_fav_filter = False
        self._refresh_all_after_cfg_change()
        self.status_var.set("已清空全部星标收藏。")

    # ---- ZPITT.CFG Editor Handlers (Feature 3) ----
    def _on_recipe_param(self, field: str, value: int) -> None:
        if self._syncing_controls:
            return
        setattr(self.zpitt_cfg, field, int(value))
        if field == "mix_pct" and value > 0 and self.zpitt_cfg.mix_idx == 0 and self.entries:
            # Mirror camera behavior: auto-pick a secondary LUT when turning up Mix Ratio
            self.zpitt_cfg.mix_idx = 2 if (self.selected_idx == 0 and len(self.entries) >= 2) else 1
        self._sync_cfg_panel()
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall" and self.wall_apply_recipe_var.get():
            self._schedule_wall_rebuild()

    def _on_mix_sub_selected(self, _event=None) -> None:
        if self._syncing_controls:
            return
        idx = max(0, self.mix_sub_combo.current())
        prev = self.zpitt_cfg.mix_idx
        self.zpitt_cfg.mix_idx = idx
        if idx == 0:
            self.zpitt_cfg.mix_pct = 0
        elif prev == 0 and self.zpitt_cfg.mix_pct == 0:
            self.zpitt_cfg.mix_pct = 30  # Same instant visible blend as in-camera!
        self._sync_cfg_panel()
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall" and self.wall_apply_recipe_var.get():
            self._schedule_wall_rebuild()

    def _on_hud_pref_changed(self) -> None:
        if self._syncing_controls:
            return
        self.zpitt_cfg.fav_only = bool(self.cfg_fav_only_var.get())
        self.zpitt_cfg.mini_mode = bool(self.cfg_mini_mode_var.get())
        self._sync_cfg_panel()

    def _set_ui_opacity(self, val: int) -> None:
        self.zpitt_cfg.ui_opacity = max(0, min(2, int(val)))
        self._sync_cfg_panel()

    def _on_startup_slot_selected(self, _event=None) -> None:
        if self._syncing_controls:
            return
        idx = self.startup_slot_combo.current()
        self.startup_slot_override = None if idx <= 0 else (idx - 1)

    def _on_cfg_preview_toggle(self) -> None:
        self._cache_key = None
        self._recompute_and_draw_preview()

    def on_reset_recipe(self) -> None:
        self.zpitt_cfg.reset_recipe()
        self._sync_cfg_panel()
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall" and self.wall_apply_recipe_var.get():
            self._schedule_wall_rebuild()
        self.status_var.set("已将机内配方（强度/褪色/饱和/色温/色调/混色）归零。")

    def on_clear_mix(self) -> None:
        self.zpitt_cfg.mix_idx = 0
        self.zpitt_cfg.mix_pct = 0
        self._sync_cfg_panel()
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall" and self.wall_apply_recipe_var.get():
            self._schedule_wall_rebuild()

    def on_apply_recipe_preset(self, name: str, values: dict) -> None:
        for k, v in values.items():
            setattr(self.zpitt_cfg, k, v)
        self.apply_recipe_preview_var.set(True)
        self._sync_cfg_panel()
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall" and self.wall_apply_recipe_var.get():
            self._schedule_wall_rebuild()
        self.status_var.set(f"已套用机内配方预设：{name} ({self.zpitt_cfg.recipe_summary(self.entries)})")

    def on_open_zpitt_cfg(self) -> None:
        fpath = filedialog.askopenfilename(
            title="打开 ZPITT.CFG（32 字节机内配置文件）",
            filetypes=[("ZPITT 配置文件", "*.cfg *.CFG"), ("所有文件", "*.*")],
        )
        if not fpath:
            return
        try:
            loaded = core.ZpittConfig.from_bytes(Path(fpath).read_bytes())
            self.zpitt_cfg = loaded.sanitize(len(self.entries))
            self._refresh_all_after_cfg_change()
            self.status_var.set(
                f"已载入 {Path(fpath).name}：收藏 {self.zpitt_cfg.fav_count(len(self.entries))} 套 · {self.zpitt_cfg.recipe_summary(self.entries)}"
            )
        except Exception as exc:
            messagebox.showerror("打开 ZPITT.CFG 失败", str(exc))

    def on_save_zpitt_cfg(self) -> None:
        default_dir = WS_ROOT / "m0_output"
        default_dir.mkdir(parents=True, exist_ok=True)
        out_path = filedialog.asksaveasfilename(
            title="保存 ZPITT.CFG（拷至 SD 卡根目录 A:\\ZPITT.CFG）",
            initialdir=str(default_dir),
            initialfile="ZPITT.CFG",
            defaultextension=".CFG",
            filetypes=[("ZPITT 配置文件", "*.CFG *.cfg")],
        )
        if not out_path:
            return
        try:
            raw = self.zpitt_cfg.copy().sanitize(len(self.entries)).to_bytes()
            Path(out_path).write_bytes(raw)
            core.ZpittConfig.from_bytes(Path(out_path).read_bytes())
            crc = struct.unpack_from("<I", raw, 28)[0]
            self.status_var.set(f"已保存并校验 ZPITT.CFG ({len(raw)} B, CRC32=0x{crc:08X}) → {out_path}")
            messagebox.showinfo(
                "ZPITT.CFG 保存成功",
                f"文件：{out_path}\n大小：32 字节（ZPT1 v1, CRC32=0x{crc:08X}）\n"
                f"星标收藏：{self.zpitt_cfg.fav_count(len(self.entries))} 套\n"
                f"机内配方：{self.zpitt_cfg.recipe_summary(self.entries)}",
            )
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    def on_open_sd_sync(self) -> None:
        SdSyncDialog(self)

    # ---- Import / Export / Slot Operations ----
    def on_add_cubes(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择高位 .cube / .GX3 / .packed.bin 文件（可多选）",
            filetypes=[
                ("LUT 文件", "*.cube *.CUBE *.gx3 *.GX3 *.bin"),
                ("Adobe/Resolve 3D LUT", "*.cube"),
                ("所有文件", "*.*"),
            ],
        )
        if not paths:
            return
        self._import_paths([Path(p) for p in paths])

    def on_add_folder(self) -> None:
        folder = filedialog.askdirectory(title="选择包含 .cube 文件的文件夹")
        if not folder:
            return
        p = Path(folder)
        files = sorted(f for f in p.glob("*") if f.is_file() and f.suffix.lower() in {".cube", ".gx3"})
        if not files:
            messagebox.showinfo("提示", f"文件夹中未找到 .cube 或 .GX3 文件：\n{folder}")
            return
        self._import_paths(files)

    def _import_paths(self, paths: list[Path]) -> None:
        added = 0
        errors = []
        first_new = len(self.entries)
        for fpath in paths:
            if len(self.entries) >= core.GF10LUTS_MAX_ENTRIES:
                errors.append(f"已达上限 {core.GF10LUTS_MAX_ENTRIES} 套，跳过后续文件。")
                break
            try:
                low = fpath.name.lower()
                if low.endswith(".cube"):
                    e = core.LutEntry.from_cube_file(fpath, strength_pct=100)
                    self.entries.append(e)
                    added += 1
                elif low.endswith(".gx3"):
                    self.entries.append(core.LutEntry.from_gx3_file(fpath))
                    added += 1
                elif low.endswith(".packed.bin") or fpath.stat().st_size == core.GF10LUTS_TABLE_BYTES:
                    self.entries.append(core.LutEntry.from_packed_file(fpath))
                    added += 1
                elif low.endswith(".bin"):
                    _, unpacked = core.unpack_gf10luts(fpath.read_bytes())
                    for ue in unpacked:
                        if len(self.entries) < core.GF10LUTS_MAX_ENTRIES:
                            self.entries.append(ue)
                            added += 1
                else:
                    errors.append(f"{fpath.name}: 不支持的文件类型")
            except Exception as exc:
                errors.append(f"{fpath.name}: {exc}")

        if added:
            self._refresh_tree(select_idx=first_new)
            self.status_var.set(f"成功导入 {added} 套 LUT（当前共 {len(self.entries)} / {core.GF10LUTS_MAX_ENTRIES} 套）。")
        if errors:
            messagebox.showwarning("部分文件导入失败", "\n".join(errors[:12]))

    def on_open_pack(self) -> None:
        fpath = filedialog.askopenfilename(
            title="打开已有 GF10LUTS.BIN",
            filetypes=[("GF10 LUT 资源包", "*.bin *.BIN"), ("所有文件", "*.*")],
        )
        if not fpath:
            return
        try:
            p = Path(fpath)
            hdr, loaded = core.unpack_gf10luts(p.read_bytes())
            self.entries = loaded
            # Auto-load sibling ZPITT.CFG if present right next to GF10LUTS.BIN!
            sib_cfg = p.with_name("ZPITT.CFG")
            cfg_note = ""
            if sib_cfg.is_file():
                try:
                    self.zpitt_cfg = core.ZpittConfig.from_bytes(sib_cfg.read_bytes()).sanitize(len(loaded))
                    cfg_note = f" · 并同步载入同目录 ZPITT.CFG (★{self.zpitt_cfg.fav_count(len(loaded))})"
                except Exception:
                    pass
            self._refresh_tree(select_idx=0)
            self.status_var.set(
                f"已打开并校验通过 {p.name}: {hdr['count']} 套 LUT, CRC32={hdr['payload_crc32']}{cfg_note}"
            )
        except Exception as exc:
            messagebox.showerror("校验/打开失败", f"无法打开 {fpath}：\n{exc}")

    def on_load_baseline_25(self) -> None:
        self._load_baseline_25(silent=False)

    def on_load_baseline_7(self) -> None:
        self._load_baseline_25(silent=False)

    def _load_baseline_25(self, *, silent: bool = False) -> None:
        default_pack = WS_ROOT / "m0_output" / "GF10LUTS.BIN"
        if default_pack.is_file():
            try:
                _, loaded = core.unpack_gf10luts(default_pack.read_bytes())
                if loaded:
                    self.entries = loaded
                    self._refresh_tree(select_idx=0)
                    self.status_var.set(f"已加载 {len(loaded)} 套默认基线 LUT（{default_pack.name}）。")
                    return
            except Exception as e:
                if not silent:
                    messagebox.showerror("加载失败", f"读取基线 LUT 包失败：\n{e}")
                return
        if not silent:
            messagebox.showwarning("未找到基线 LUT 包", f"未找到：{default_pack}")

    def _load_baseline_7(self, *, silent: bool = False) -> None:
        self._load_baseline_25(silent=silent)

    def on_export_pack(self) -> None:
        if not self.entries:
            messagebox.showinfo("提示", "LUT 列表为空，请先导入 .cube 文件。")
            return
        default_dir = WS_ROOT / "m0_output"
        default_dir.mkdir(parents=True, exist_ok=True)
        out_path = filedialog.asksaveasfilename(
            title="导出 GF10LUTS.BIN（或点击「⚡ 一键同步 SD 卡」直接部署）",
            initialdir=str(default_dir),
            initialfile="GF10LUTS.BIN",
            defaultextension=".BIN",
            filetypes=[("GF10 LUT Pack", "*.BIN *.bin")],
        )
        if not out_path:
            return
        try:
            out_p = Path(out_path)
            blob = core.pack_gf10luts(self.entries)
            out_p.write_bytes(blob)
            hdr, verified = core.unpack_gf10luts(blob)
            m_path = out_p.with_name(out_p.stem + "_manifest.json")
            manifest = {
                "schema": "gf10-m0-lutpack-manifest-v1",
                "pack_file": out_p.name,
                "header": hdr,
                "entries": [
                    {
                        "index": i + 1,
                        "name": e.name,
                        "starred": self.zpitt_cfg.is_fav(i + 1),
                        "strength_pct": e.strength_pct,
                        "clip": e.clip,
                        "vlog_lift": e.vlog_lift,
                        "src_cube_size": e.src_cube_size,
                        "source_path": self.entries[i].source_path,
                        "signature_words": [f"0x{e.sig0:08x}", f"0x{e.sig1:08x}"],
                        "table_sha256": e.table_sha256,
                    }
                    for i, e in enumerate(verified)
                ],
            }
            m_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            self.status_var.set(
                f"导出成功并自检通过: {out_p.name} ({len(blob):,} B, {len(verified)} 套, CRC32={hdr['payload_crc32']})"
            )
            messagebox.showinfo(
                "导出成功（三重 CRC32 自检通过）",
                f"文件：{out_p}\n"
                f"条目：{len(verified)} 套 LUT（100% 原生表，强度可在 ZPITT 机内随时调）\n"
                f"大小：{len(blob):,} 字节 ({len(blob)/1024:.2f} KiB)\n"
                f"Payload CRC32：{hdr['payload_crc32']}\n"
                f"清单报告：{m_path.name}\n\n"
                f"提示：点击右上角「⚡ 一键同步 SD 卡」可自动识别读卡器并同时写入 ZPITT.CFG！",
            )
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))

    def on_unpack_pack(self) -> None:
        pack_path = filedialog.askopenfilename(
            title="选择要校验并解包的 GF10LUTS.BIN",
            filetypes=[("GF10 LUT Pack", "*.BIN *.bin"), ("所有文件", "*.*")],
        )
        if not pack_path:
            return
        try:
            hdr, entries = core.unpack_gf10luts(Path(pack_path).read_bytes())
        except Exception as exc:
            messagebox.showerror("CRC32 / 格式校验失败", f"文件损坏或格式不合法：\n{exc}")
            return

        if not messagebox.askyesno(
            "校验通过 — 是否解包？",
            f"文件通过全部格式与三重 CRC32 校验！\n\n"
            f"版本：{hdr['magic']} v{hdr['version']}\n"
            f"条目数：{hdr['count']}\n"
            f"总字节：{hdr['total_size']:,} B\n"
            f"Payload CRC32：{hdr['payload_crc32']}\n\n"
            f"是否将全部 {hdr['count']} 条解包为 .packed.bin 与 .GX3 文件？",
        ):
            return

        out_dir = filedialog.askdirectory(title="选择解包输出目录")
        if not out_dir:
            return
        out_p = Path(out_dir)
        for i, e in enumerate(entries, 1):
            safe = e.name.replace(" ", "_").replace("/", "_").replace("\\", "_")
            (out_p / f"{i:02d}_{safe}.packed.bin").write_bytes(e.packed_table)
            ycc = core.unpack_lut(e.packed_table)
            (out_p / f"{i:02d}_{safe}.GX3").write_bytes(core.wrap_gx3(ycc, title=e.name))
        self.status_var.set(f"已解包 {len(entries)} 套 LUT 至 {out_p}")
        messagebox.showinfo("解包完成", f"已将 {len(entries)} 套 LUT 解包为 .packed.bin 和 .GX3 到：\n{out_p}")

    def on_move_entry(self, delta: int) -> None:
        if self.selected_idx is None:
            return
        i = self.selected_idx
        j = i + delta
        if not (0 <= j < len(self.entries)):
            return
        self.entries[i], self.entries[j] = self.entries[j], self.entries[i]
        self.zpitt_cfg.remap_slots_swap(i, j)
        self._refresh_tree(select_idx=j)

    def on_duplicate_entry(self) -> None:
        if self.selected_idx is None:
            return
        if len(self.entries) >= core.GF10LUTS_MAX_ENTRIES:
            messagebox.showwarning("已达上限", f"最多支持 {core.GF10LUTS_MAX_ENTRIES} 套 LUT。")
            return
        src = self.entries[self.selected_idx]
        dup = core.LutEntry(
            name=core.sanitize_ascii_name(f"{src.name[:19]}_cpy"),
            packed_table=src.packed_table,
            sig0=src.sig0,
            sig1=src.sig1,
            clip=src.clip,
            vlog_lift=src.vlog_lift,
            high_bit_source=src.high_bit_source,
            strength_pct=100,
            src_cube_size=src.src_cube_size,
            source_path=src.source_path,
            cube_data=src.cube_data,
        )
        insert_at = self.selected_idx + 1
        self.entries.insert(insert_at, dup)
        self.zpitt_cfg.remap_slots_insert(insert_at, starred=False)
        self._refresh_tree(select_idx=insert_at)

    def on_delete_entry(self) -> None:
        if self.selected_idx is None:
            return
        idx = self.selected_idx
        del self.entries[idx]
        self.zpitt_cfg.remap_slots_delete(idx)
        new_idx = min(idx, len(self.entries) - 1) if self.entries else None
        self._refresh_tree(select_idx=new_idx)

    def on_clear_all(self) -> None:
        if not self.entries:
            return
        if messagebox.askyesno("确认清空", f"确定清空列表中的全部 {len(self.entries)} 套 LUT 吗？"):
            self.entries.clear()
            self.zpitt_cfg.clear_favs()
            self.zpitt_cfg.mix_idx = 0
            self.zpitt_cfg.mix_pct = 0
            self.left_fav_filter = False
            self._refresh_tree(select_idx=None)

    def _on_name_changed(self, *_args) -> None:
        if self._syncing_controls or self.selected_idx is None:
            return
        e = self.entries[self.selected_idx]
        raw = self.name_var.get()
        sanitized = core.sanitize_ascii_name(raw, fallback=f"LUT_{self.selected_idx + 1:02d}")
        e.name = sanitized
        self.name_len_var.set(f"{len(sanitized)} / {core.GF10LUTS_NAME_MAX_CHARS}")
        starred = self.zpitt_cfg.is_fav(self.selected_idx + 1)
        self.osd_preview_var.set(("★ " if starred else "") + sanitized)
        sz = f"{e.src_cube_size}³" if e.src_cube_size else "raw"
        mode = "clip" if e.clip else "delta"
        if e.vlog_lift:
            mode += "+V"
        if str(self.selected_idx) in self.tree.get_children():
            self.tree.item(str(self.selected_idx), values=(f"{self.selected_idx + 1:02d}", "★" if starred else "·", e.name, sz, mode))
        if self.center_view_mode == "wall":
            card_info = self._wall_card_widgets.get(self.selected_idx)
            if card_info:
                card_info["name_lbl"].configure(text=e.name)

    def _on_convert_option_changed(self) -> None:
        if self._syncing_controls or self.selected_idx is None:
            return
        e = self.entries[self.selected_idx]
        if e.cube_data is None:
            return
        e.strength_pct = 100
        e.clip = bool(self.clip_var.get())
        e.vlog_lift = bool(self.vlog_var.get())
        e.reconvert_from_cube()

        starred = self.zpitt_cfg.is_fav(self.selected_idx + 1)
        sz = f"{e.src_cube_size}³" if e.src_cube_size else "raw"
        mode = "clip" if e.clip else "delta"
        if e.vlog_lift:
            mode += "+V"
        if str(self.selected_idx) in self.tree.get_children():
            self.tree.item(str(self.selected_idx), values=(f"{self.selected_idx + 1:02d}", "★" if starred else "·", e.name, sz, mode))
        self._sync_inspector()
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall":
            self._schedule_wall_rebuild()

    def on_apply_params_to_all(self) -> None:
        if not self.entries:
            return
        clip = bool(self.clip_var.get())
        vlog = bool(self.vlog_var.get())
        count = 0
        for e in self.entries:
            if e.cube_data is not None:
                e.strength_pct = 100
                e.clip = clip
                e.vlog_lift = vlog
                e.reconvert_from_cube()
                count += 1
        self._refresh_tree(select_idx=self.selected_idx)
        self.status_var.set(f"已将 {'Clip' if clip else 'Delta'} 模式应用到 {count} 套含 .cube 源文件的 LUT。")

    # ------------------------------------------------------------------
    # Sample Image Loading & Hardware/Recipe Synthesis Helper
    # ------------------------------------------------------------------
    def _effective_packed_table(self, entry_idx: int, *, use_recipe: bool) -> tuple[bytes, bool]:
        """Return (2916B packed table, recipe_was_applied) for entry_idx."""
        e = self.entries[entry_idx]
        if not use_recipe or self.zpitt_cfg.is_neutral(len(self.entries)):
            return e.packed_table, False
        sec_packed = None
        if 1 <= self.zpitt_cfg.mix_idx <= len(self.entries) and self.zpitt_cfg.mix_pct > 0:
            sec_packed = self.entries[self.zpitt_cfg.mix_idx - 1].packed_table
        synth = core.synthesize_zpitt_lut(e.packed_table, self.zpitt_cfg, secondary_packed=sec_packed)
        return synth, True

    def _active_recipe_cache_key(self, *, use_recipe: bool) -> tuple:
        if not use_recipe or self.zpitt_cfg.is_neutral(len(self.entries)):
            return ("neutral",)
        sec_sha = ""
        if 1 <= self.zpitt_cfg.mix_idx <= len(self.entries) and self.zpitt_cfg.mix_pct > 0:
            sec_sha = self.entries[self.zpitt_cfg.mix_idx - 1].table_sha256
        return self.zpitt_cfg.recipe_key(sec_sha)

    def on_load_sample_image(self) -> None:
        fpath = filedialog.askopenfilename(
            title="选择本地样张照片（推荐 GF10 标准格调直出 JPG）",
            filetypes=[
                ("图片文件", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                ("所有文件", "*.*"),
            ],
        )
        if not fpath:
            return
        try:
            p = Path(fpath)
            rgb = core.load_image_rgb(p, max_dim=1400)
            self.full_sample_rgb = rgb
            self.preview_base_rgb = core.resize_rgb_bilinear(rgb, 840)
            self.thumb_base_rgb = core.resize_rgb_bilinear(rgb, 340)
            self._wall_thumb_cache.clear()
            self.sample_label_text = f"{p.name} ({rgb.shape[1]}×{rgb.shape[0]})"
            self.sample_info_var.set(self.sample_label_text)
            self._cache_key = None
            self._recompute_and_draw_preview()
            if self.center_view_mode == "wall":
                self._schedule_wall_rebuild()
            self.status_var.set(f"已加载样张：{p.name}")
        except Exception as exc:
            messagebox.showerror("样张加载失败", str(exc))

    def on_use_builtin_sample(self) -> None:
        self.full_sample_rgb = core.make_builtin_sample_image(760, 500)
        self.preview_base_rgb = self.full_sample_rgb.copy()
        self.thumb_base_rgb = core.resize_rgb_bilinear(self.full_sample_rgb, 340)
        self._wall_thumb_cache.clear()
        self.sample_label_text = "内置标准色卡 (760×500)"
        self.sample_info_var.set(self.sample_label_text)
        self._cache_key = None
        self._recompute_and_draw_preview()
        if self.center_view_mode == "wall":
            self._schedule_wall_rebuild()

    def on_save_preview(self) -> None:
        if self.center_view_mode == "wall":
            self.on_export_contact_sheet()
            return
        if self._last_composite_rgb is None:
            return
        e_name = self.entries[self.selected_idx].name.replace(" ", "_") if self.selected_idx is not None else "preview"
        out_path = filedialog.asksaveasfilename(
            title="保存预览效果图",
            initialfile=f"ZPITT_preview_{e_name}.png",
            defaultextension=".png",
            filetypes=[("PNG 无损图", "*.png"), ("JPEG 图片", "*.jpg"), ("BMP 位图", "*.bmp")],
        )
        if not out_path:
            return
        try:
            core.save_image_rgb(self._last_composite_rgb, Path(out_path))
            self.status_var.set(f"预览图已保存：{out_path}")
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc))

    # ------------------------------------------------------------------
    # Feature 2: LUT Thumbnail Wall / Grid Contact Sheet View
    # ------------------------------------------------------------------
    def _on_wall_canvas_configure(self, event) -> None:
        self.wall_canvas.itemconfigure(self._wall_win_id, width=event.width)

    def _cancel_wall_render(self) -> None:
        if self._wall_render_job is not None:
            try:
                self.after_cancel(self._wall_render_job)
            except Exception:
                pass
            self._wall_render_job = None
        self._wall_render_queue.clear()

    def _visible_wall_indices(self) -> list[int]:
        q = self.wall_search_var.get().strip().lower()
        fav_only = bool(self.wall_fav_only_var.get())
        out: list[int] = []
        for idx, e in enumerate(self.entries):
            if fav_only and not self.zpitt_cfg.is_fav(idx + 1):
                continue
            if q and q not in e.name.lower() and q not in f"{idx + 1:02d}":
                continue
            out.append(idx)
        return out

    def _schedule_wall_rebuild(self) -> None:
        if self.center_view_mode != "wall":
            return
        self._cancel_wall_render()
        self._build_wall_grid()

    def _build_wall_grid(self) -> None:
        for child in self.wall_inner.winfo_children():
            child.destroy()
        self._wall_card_widgets.clear()
        self._wall_photos_keepalive.clear()

        vis = self._visible_wall_indices()
        cols = self.wall_cols
        for c in range(cols):
            self.wall_inner.grid_columnconfigure(c, weight=1, uniform="wallcol")

        # Determine crisp thumbnail fit width based on actual center workspace width
        self.wall_canvas.update_idletasks()
        cw = self.wall_canvas.winfo_width()
        if cw < 200:
            cw = max(560, self.center_stack.winfo_width() - 40)
        card_img_w = max(140, min(320, (cw - 12 - cols * 22) // cols))
        thumb_src = core.resize_rgb_bilinear(self.thumb_base_rgb, card_img_w)

        use_recipe = bool(self.wall_apply_recipe_var.get())
        rkey = self._active_recipe_cache_key(use_recipe=use_recipe)

        # Card 0: Original OFF reference card
        items: list[tuple[int | None, str, str]] = [(None, "00", "原图 OFF (对照)")]
        for idx in vis:
            items.append((idx, f"#{idx + 1:02d}", self.entries[idx].name))

        self._wall_render_queue.clear()
        for grid_pos, (slot_idx0, badge, title) in enumerate(items):
            r, c = divmod(grid_pos, cols)
            is_sel = (slot_idx0 is not None and slot_idx0 == self.selected_idx)
            bd = ACCENT if is_sel else BORDER

            card = tk.Frame(self.wall_inner, bg=BG_CARD, highlightbackground=bd, highlightthickness=2 if is_sel else 1, cursor="hand2")
            card.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)

            # Image placeholder
            img_lbl = tk.Label(card, bg="#0B0D13", fg=FG_MUTED, text="渲染中...", font=FONT_SM, height=6, cursor="hand2")
            img_lbl.pack(fill="both", expand=True, padx=4, pady=(4, 2))

            # Card footer: [#01] Name   [★]
            foot = tk.Frame(card, bg=BG_CARD)
            foot.pack(fill="x", padx=6, pady=(2, 5))

            idx_fg = ACCENT if is_sel else FG_MUTED
            tk.Label(foot, text=badge, bg=BG_CARD_ALT, fg=idx_fg, font=FONT_MONO_SM, padx=4, pady=1).pack(side="left", padx=(0, 5))

            name_lbl = tk.Label(
                foot, text=title, bg=BG_CARD, fg=ACCENT if is_sel else FG_TEXT,
                font=FONT_BOLD if is_sel else FONT_SM, anchor="w",
            )
            name_lbl.pack(side="left", fill="x", expand=True)

            star_lbl = None
            if slot_idx0 is not None:
                starred = self.zpitt_cfg.is_fav(slot_idx0 + 1)
                star_lbl = tk.Label(
                    foot, text="★" if starred else "☆", bg=BG_CARD,
                    fg=ACCENT if starred else "#566075", font=("Segoe UI", 11, "bold"),
                    cursor="hand2", padx=3,
                )
                star_lbl.pack(side="right")
                star_lbl.bind("<Button-1>", lambda _e, i=slot_idx0: (self.toggle_star_at(i), "break")[1])

                def _bind_select(w, i=slot_idx0):
                    w.bind("<Button-1>", lambda _e: self._on_wall_card_click(i))
                    w.bind("<Double-Button-1>", lambda _e: self._on_wall_card_double_click(i))

                for w in (card, img_lbl, foot, name_lbl):
                    _bind_select(w)

                self._wall_card_widgets[slot_idx0] = {
                    "card": card,
                    "img_lbl": img_lbl,
                    "name_lbl": name_lbl,
                    "star_lbl": star_lbl,
                }

            self._wall_render_queue.append((slot_idx0, img_lbl, thumb_src, use_recipe, rkey))

        if not vis and self.entries:
            self.wall_status_var.set("当前筛选条件下无匹配 LUT — 请清除关键词或关闭「仅★收藏」。")
        else:
            self.wall_status_var.set(f"正在渲染缩略图墙 (0 / {len(self._wall_render_queue)})...")
        self._process_wall_render_batch()

    def _process_wall_render_batch(self) -> None:
        self._wall_render_job = None
        if self.center_view_mode != "wall" or not self._wall_render_queue:
            vis_n = len(self._visible_wall_indices())
            rec_tag = f" · 已套用配方 ({self.zpitt_cfg.recipe_summary(self.entries)})" if (self.wall_apply_recipe_var.get() and not self.zpitt_cfg.is_neutral(len(self.entries))) else ""
            self.wall_status_var.set(f"共展示 {vis_n} 套 LUT{rec_tag}  |  单击选片 · 双击进分屏对比 · 点 ★ 收藏")
            return

        # Render 4 thumbnails per tick to keep UI 100% responsive
        batch = 4
        for _ in range(batch):
            if not self._wall_render_queue:
                break
            slot_idx0, img_lbl, thumb_src, use_recipe, rkey = self._wall_render_queue.pop(0)
            if not img_lbl.winfo_exists():
                continue
            if slot_idx0 is None:
                ck = ("orig", id(self.thumb_base_rgb), thumb_src.shape[1])
                cached = self._wall_thumb_cache.get(ck)
                if cached is None:
                    photo = tk.PhotoImage(data=core.rgb_to_ppm_bytes(thumb_src), format="PPM")
                    cached = (thumb_src, photo)
                    self._wall_thumb_cache[ck] = cached
                photo = cached[1]
            else:
                if slot_idx0 >= len(self.entries):
                    continue
                e = self.entries[slot_idx0]
                ck = (id(self.thumb_base_rgb), thumb_src.shape[1], e.table_sha256, rkey)
                cached = self._wall_thumb_cache.get(ck)
                if cached is None:
                    tbl, _ = self._effective_packed_table(slot_idx0, use_recipe=use_recipe)
                    rendered = core.apply_hw_lut_to_rgb(thumb_src, tbl)
                    photo = tk.PhotoImage(data=core.rgb_to_ppm_bytes(rendered), format="PPM")
                    cached = (rendered, photo)
                    # Cap cache size cleanly
                    if len(self._wall_thumb_cache) > 200:
                        self._wall_thumb_cache.clear()
                    self._wall_thumb_cache[ck] = cached
                photo = cached[1]

            self._wall_photos_keepalive.append(photo)
            img_lbl.configure(image=photo, text="", height=0)

        if self._wall_render_queue:
            self._wall_render_job = self.after(1, self._process_wall_render_batch)
        else:
            vis_n = len(self._visible_wall_indices())
            rec_tag = f" · 配方生效" if (self.wall_apply_recipe_var.get() and not self.zpitt_cfg.is_neutral(len(self.entries))) else ""
            self.wall_status_var.set(f"缩略图墙就绪 ({vis_n} 套 LUT{rec_tag})  |  单击选片 · 双击进入分屏对比 · 点 ★ 加入收藏")

    def _highlight_wall_selection(self) -> None:
        for idx0, info in self._wall_card_widgets.items():
            if not info["card"].winfo_exists():
                continue
            is_sel = (idx0 == self.selected_idx)
            info["card"].configure(highlightbackground=ACCENT if is_sel else BORDER, highlightthickness=2 if is_sel else 1)
            info["name_lbl"].configure(fg=ACCENT if is_sel else FG_TEXT, font=FONT_BOLD if is_sel else FONT_SM)

    def _update_wall_card_star(self, idx0: int, starred: bool) -> None:
        info = self._wall_card_widgets.get(idx0)
        if info and info["star_lbl"] and info["star_lbl"].winfo_exists():
            info["star_lbl"].configure(text="★" if starred else "☆", fg=ACCENT if starred else "#566075")

    def _on_wall_card_click(self, idx0: int) -> None:
        if not (0 <= idx0 < len(self.entries)):
            return
        self.selected_idx = idx0
        if str(idx0) in self.tree.get_children():
            self.tree.selection_set(str(idx0))
            self.tree.see(str(idx0))
        self._sync_inspector()
        self._recompute_and_draw_preview()
        self._highlight_wall_selection()

    def _on_wall_card_double_click(self, idx0: int) -> None:
        self._on_wall_card_click(idx0)
        self.set_center_view("single")

    def on_export_contact_sheet(self) -> None:
        vis = self._visible_wall_indices()
        if not vis:
            messagebox.showinfo("提示", "当前缩略图墙没有可导出的 LUT。")
            return
        out_path = filedialog.asksaveasfilename(
            title="导出 LUT 缩略图墙对比拼图",
            initialfile="ZPITT_LUT_Wall_ContactSheet.png",
            defaultextension=".png",
            filetypes=[("PNG 无损图", "*.png"), ("JPEG 图片", "*.jpg")],
        )
        if not out_path:
            return
        try:
            tile_src = core.resize_rgb_bilinear(self.full_sample_rgb, 360)
            use_recipe = bool(self.wall_apply_recipe_var.get())
            tiles: list[tuple[str, np.ndarray, bool]] = [("00 原图 OFF", tile_src, False)]
            for idx in vis:
                tbl, _ = self._effective_packed_table(idx, use_recipe=use_recipe)
                img = core.apply_hw_lut_to_rgb(tile_src, tbl)
                tiles.append((f"#{idx + 1:02d} {self.entries[idx].name}", img, self.zpitt_cfg.is_fav(idx + 1)))
            sheet = core.render_lut_contact_sheet(tile_src, tiles, cols=self.wall_cols, tile_w=320)
            core.save_image_rgb(sheet, Path(out_path))
            self.status_var.set(f"对比拼图已导出 ({sheet.shape[1]}×{sheet.shape[0]}, {len(vis)} 套 LUT) → {out_path}")
            messagebox.showinfo("导出拼图完成", f"已保存 {len(vis)} 套 LUT 对比拼图至：\n{out_path}")
        except Exception as exc:
            messagebox.showerror("导出拼图失败", str(exc))

    # ------------------------------------------------------------------
    # Single Preview Canvas & Live RGB Histogram
    # ------------------------------------------------------------------
    def _current_mode_key(self) -> str:
        lbl = self.preview_mode_var.get()
        for k, v in PREVIEW_MODES:
            if v == lbl:
                return k
        return "split_orig_hw"

    def _draw_histogram(self) -> None:
        c = self.hist_canvas
        w = max(64, c.winfo_width())
        h = max(32, c.winfo_height())
        c.delete("all")

        for frac in (0.25, 0.5, 0.75):
            gx = int(w * frac)
            c.create_line(gx, 0, gx, h, fill="#191E2A", width=1)

        img = self._cached_hw_rgb if self._cached_hw_rgb is not None else self.preview_base_rgb
        if img is None or img.size == 0:
            return

        sub = img[::2, ::2]
        bins = 64
        r_h = np.bincount((sub[:, :, 0] >> 2).ravel(), minlength=bins).astype(np.float32)
        g_h = np.bincount((sub[:, :, 1] >> 2).ravel(), minlength=bins).astype(np.float32)
        b_h = np.bincount((sub[:, :, 2] >> 2).ravel(), minlength=bins).astype(np.float32)
        luma = (0.299 * sub[:, :, 0] + 0.587 * sub[:, :, 1] + 0.114 * sub[:, :, 2]).astype(np.uint8)
        y_h = np.bincount((luma >> 2).ravel(), minlength=bins).astype(np.float32)

        peak = float(max(r_h.max(), g_h.max(), b_h.max(), y_h.max(), 1.0))
        cap = min(peak, float(np.percentile(np.concatenate([r_h, g_h, b_h]), 98) * 1.45 + 1.0))

        def build_poly(hist: np.ndarray) -> list[float]:
            pts: list[float] = [0.0, float(h)]
            for i in range(bins):
                x = (i / float(bins - 1)) * (w - 1)
                v = min(1.0, float(hist[i]) / cap)
                y = (h - 2) - v * (h - 8)
                pts.extend([x, y])
            pts.extend([float(w - 1), float(h)])
            return pts

        def build_line(hist: np.ndarray) -> list[float]:
            pts: list[float] = []
            for i in range(bins):
                x = (i / float(bins - 1)) * (w - 1)
                v = min(1.0, float(hist[i]) / cap)
                y = (h - 2) - v * (h - 8)
                pts.extend([x, y])
            return pts

        c.create_polygon(build_poly(y_h), fill="#262C3B", outline="")
        c.create_line(build_line(b_h), fill="#4E9AF1", width=1.4, smooth=True)
        c.create_line(build_line(g_h), fill="#34D399", width=1.4, smooth=True)
        c.create_line(build_line(r_h), fill="#F87171", width=1.4, smooth=True)
        c.create_line(build_line(y_h), fill="#CBD5E1", width=1.0, smooth=True)

    def _recompute_and_draw_preview(self) -> None:
        if self.selected_idx is None or self.selected_idx >= len(self.entries):
            self._cache_key = None
            self._cached_hw_rgb = self.preview_base_rgb
            self._cached_cube_rgb = None
            self._cached_diff = None
            self.fidelity_lbl.configure(fg=FG_MUTED)
            self.fidelity_var.set("当前无选中 LUT — 显示原图。")
            self._draw_histogram()
            self._render_composite_only()
            return

        e = self.entries[self.selected_idx]
        use_recipe = bool(self.apply_recipe_preview_var.get())
        rkey = self._active_recipe_cache_key(use_recipe=use_recipe)
        key = (id(self.preview_base_rgb), e.table_sha256, e.cube_data is not None, rkey)

        if self._cache_key != key:
            t0 = time.perf_counter()
            eff_packed, recipe_on = self._effective_packed_table(self.selected_idx, use_recipe=use_recipe)
            hw_rgb = core.apply_hw_lut_to_rgb(self.preview_base_rgb, eff_packed)
            t1 = time.perf_counter()
            cube_rgb = None
            diff = None
            if e.cube_data is not None:
                cube_rgb = core.apply_cube_to_rgb(self.preview_base_rgb, e.cube_data, strength_pct=100)
                diff = core.compute_preview_diff(hw_rgb, cube_rgb)
            t2 = time.perf_counter()
            self._cache_key = key
            self._cached_hw_rgb = hw_rgb
            self._cached_cube_rgb = cube_rgb
            self._cached_diff = diff

            if recipe_on:
                self.fidelity_lbl.configure(fg=ACCENT)
                self.fidelity_var.set(
                    f"ZPITT 机内配方合成模拟（与 GF10 硬件位级一致）· {self.zpitt_cfg.recipe_summary(self.entries)}  ({(t1 - t0)*1000:.0f} ms)"
                )
            elif diff is not None:
                rmse = diff["mean_rgb_rmse"]
                self.fidelity_lbl.configure(fg=GREEN if rmse < 3.0 else ACCENT)
                self.fidelity_var.set(
                    f"9×9×9 vs {e.src_cube_size}³ 还原误差 (0..255)  ·  "
                    f"平均 RMSE: {rmse:.2f}  |  95%分位: {diff['p95_rgb_rmse']:.2f}  |  "
                    f"最大: {diff['max_rgb_rmse']:.2f}  ({(t2 - t0)*1000:.0f} ms)"
                )
            else:
                self.fidelity_lbl.configure(fg=BLUE_SOFT)
                self.fidelity_var.set(
                    f"GF10 9×9×9 硬件实拍模拟已渲染 ({(t1 - t0)*1000:.0f} ms) · 二进制表无原 .cube 对照"
                )

        self._draw_histogram()
        if self.center_view_mode == "single":
            self._render_composite_only()

    def _render_composite_only(self) -> None:
        cw = max(200, self.canvas.winfo_width())
        ch = max(160, self.canvas.winfo_height())

        base = self.preview_base_rgb
        hw = self._cached_hw_rgb if self._cached_hw_rgb is not None else base
        cube_img = self._cached_cube_rgb
        mode = self._current_mode_key()

        recipe_on = bool(self.apply_recipe_preview_var.get()) and not self.zpitt_cfg.is_neutral(len(self.entries))
        hw_tag = f"ZPITT + 配方 ({self.zpitt_cfg.strength_pct}%)" if recipe_on else "ZPITT · GF10 9×9×9"

        left_lbl = ""
        right_lbl = ""
        show_divider = False

        if mode == "split_orig_hw":
            h, w, _ = base.shape
            sx = max(0, min(w, int(round(w * self.split_ratio))))
            comp = hw.copy()
            comp[:, :sx] = base[:, :sx]
            left_lbl, right_lbl = "原图 OFF", hw_tag
            show_divider = True
        elif mode == "split_cube_hw":
            if cube_img is None:
                comp = hw.copy()
                left_lbl = f"无原 .cube — {hw_tag}"
            else:
                h, w, _ = base.shape
                sx = max(0, min(w, int(round(w * self.split_ratio))))
                comp = hw.copy()
                comp[:, :sx] = cube_img[:, :sx]
                left_lbl, right_lbl = "原始高精度 .cube", hw_tag
                show_divider = True
        elif mode == "side_orig_hw":
            comp = np.concatenate([base, hw], axis=1)
            left_lbl, right_lbl = "原图 OFF", hw_tag
        elif mode == "hw_only":
            comp = hw.copy()
            left_lbl = hw_tag
        elif mode == "cube_only":
            comp = cube_img.copy() if cube_img is not None else hw.copy()
            left_lbl = "原始高精度 .cube" if cube_img is not None else f"无原 .cube — {hw_tag}"
        elif mode == "diff_heat":
            if self._cached_diff is not None:
                comp = self._cached_diff["heatmap"].copy()
                left_lbl = "差异热力图 (6×放大，越暗越精准)"
            else:
                comp = np.zeros_like(base)
                left_lbl = "无原 .cube 可计算差异"
        else:
            comp = hw.copy()

        self._last_composite_rgb = comp

        ih, iw, _ = comp.shape
        scale = min((cw - 24) / float(iw), (ch - 24) / float(ih))
        disp_w = max(1, int(round(iw * scale)))
        disp_h = max(1, int(round(ih * scale)))
        if disp_w != iw or disp_h != ih:
            disp_img = core.resize_rgb_bilinear(comp, max(disp_w, disp_h))
            disp_h, disp_w, _ = disp_img.shape
        else:
            disp_img = comp

        ppm = core.rgb_to_ppm_bytes(disp_img)
        self._tk_photo = tk.PhotoImage(data=ppm, format="PPM")

        self.canvas.delete("all")
        x0 = (cw - disp_w) // 2
        y0 = (ch - disp_h) // 2
        self._img_box = (x0, y0, disp_w, disp_h)

        self.canvas.create_rectangle(x0 - 1, y0 - 1, x0 + disp_w + 1, y0 + disp_h + 1, outline=BORDER, width=1)
        self.canvas.create_image(x0, y0, image=self._tk_photo, anchor="nw")

        if show_divider:
            div_x = x0 + int(round(disp_w * self.split_ratio))
            self.canvas.create_line(div_x, y0, div_x, y0 + disp_h, fill=ACCENT, width=2)
            cy = y0 + disp_h // 2
            self.canvas.create_oval(div_x - 12, cy - 12, div_x + 12, cy + 12, fill="#12151E", outline=ACCENT, width=2)
            self.canvas.create_text(div_x, cy, text="⇄", fill=ACCENT, font=("Segoe UI", 9, "bold"))

        if left_lbl:
            self._draw_badge(x0 + 12, y0 + 12, left_lbl, anchor="nw", accent=False)
        if right_lbl:
            self._draw_badge(x0 + disp_w - 12, y0 + 12, right_lbl, anchor="ne", accent=True)

    def _draw_badge(self, x: int, y: int, text: str, *, anchor: str = "nw", accent: bool = False) -> None:
        fg = ACCENT if accent else FG_TEXT
        bd = ACCENT_DIM if accent else BORDER
        tid = self.canvas.create_text(x, y, text=text, fill=fg, font=FONT_BOLD, anchor=anchor)
        bbox = self.canvas.bbox(tid)
        if bbox:
            pad_x, pad_y = 8, 4
            rid = self.canvas.create_rectangle(
                bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y,
                fill="#11151E", outline=bd, width=1,
            )
            self.canvas.tag_lower(rid, tid)

    def _on_canvas_resize(self, _event=None) -> None:
        if self._cached_hw_rgb is not None and self.center_view_mode == "single":
            self._render_composite_only()

    def _update_split_from_x(self, x: int) -> None:
        x0, _y0, w, _h = self._img_box
        if w <= 1:
            return
        self.split_ratio = max(0.0, min(1.0, (x - x0) / float(w)))
        self._render_composite_only()

    def _on_canvas_press(self, event) -> None:
        if self._current_mode_key() in ("split_orig_hw", "split_cube_hw"):
            self._dragging_split = True
            self._update_split_from_x(event.x)

    def _on_canvas_drag(self, event) -> None:
        if self._dragging_split:
            self._update_split_from_x(event.x)

    def _on_canvas_release(self, _event=None) -> None:
        self._dragging_split = False


def main() -> int:
    _enable_windows_dpi_awareness()
    app = GF10LutStudio()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
