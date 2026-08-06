"""
gui_app.py
----------
Hexedrawer Fable 5 – modern CustomTkinter desktop UI.

Tabs: Main · Image Finder · Settings · Config · Language
Plus a persistent Progress / Console panel.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from typing import Any, Dict, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image, ImageTk

from automation_engine import AutomationEngine
from checkpoint_manager import CheckpointManager
from color_calibrator import ColorCalibrator
from config_manager import ConfigManager
from hotkey_manager import HotkeyManager
from image_processor import ImageProcessor
from color_picker_widget import ColorWheelPicker, PaletteSwatchBar, rgb_to_hex
from screen_overlays import (
    AreaSelectorOverlay,
    AutoCalibrateOverlay,
    CalibrationPreviewOverlay,
    CircleCalibratorOverlay,
    SliderCalibratorOverlay,
)
from traversal_generator import TraversalGenerator

logger = logging.getLogger(__name__)

# Catppuccin-ish palette used across widgets
C = {
    "bg": "#1E1E2E",
    "bg2": "#181825",
    "bg3": "#11111B",
    "surface": "#313244",
    "overlay": "#45475A",
    "text": "#CDD6F4",
    "sub": "#A6ADC8",
    "blue": "#89B4FA",
    "lavender": "#B4BEFE",
    "green": "#A6E3A1",
    "teal": "#94E2D5",
    "yellow": "#F9E2AF",
    "peach": "#FAB387",
    "red": "#F38BA8",
    "pink": "#F5C2E7",
    "ink": "#11111B",
}


class BeforeAfterSlider(ctk.CTkFrame):
    """
    Split-view comparison widget with a draggable vertical divider.
    Shows *original* on the left of the handle and *quantized* on the right.
    """

    def __init__(self, master: Any, **kwargs: Any) -> None:
        super().__init__(master, fg_color=C["bg3"], corner_radius=8, **kwargs)
        self.canvas = tk.Canvas(
            self, bg=C["bg3"], highlightthickness=0, cursor="sb_h_double_arrow"
        )
        self.canvas.pack(fill="both", expand=True, padx=4, pady=4)

        self._orig: Optional[Image.Image] = None
        self._quant: Optional[Image.Image] = None
        self._tk_orig: Optional[ImageTk.PhotoImage] = None
        self._tk_quant: Optional[ImageTk.PhotoImage] = None
        self._tk_left: Optional[ImageTk.PhotoImage] = None
        self._split = 0.5  # 0..1
        self._drag = False
        self._disp_size: Tuple[int, int] = (400, 300)

        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

    def set_images(
        self,
        original: Optional[Image.Image],
        quantized: Optional[Image.Image],
    ) -> None:
        self._orig = original.convert("RGB") if original else None
        self._quant = quantized.convert("RGB") if quantized else None
        self.after_idle(self._redraw)

    def _on_resize(self, _event: Any = None) -> None:
        self._redraw()

    def _on_press(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self._drag = True
        self._update_split(event.x)

    def _on_drag(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._drag:
            self._update_split(event.x)

    def _on_release(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        self._drag = False

    def _update_split(self, x: int) -> None:
        w = max(self.canvas.winfo_width(), 1)
        self._split = max(0.02, min(0.98, x / w))
        self._redraw()

    def _fit(self, img: Image.Image, box: Tuple[int, int]) -> Image.Image:
        copy = img.copy()
        copy.thumbnail(box, Image.Resampling.LANCZOS)
        return copy

    def _redraw(self) -> None:
        cw = max(self.canvas.winfo_width(), 40)
        ch = max(self.canvas.winfo_height(), 40)
        self.canvas.delete("all")

        if self._orig is None and self._quant is None:
            self.canvas.create_text(
                cw // 2,
                ch // 2,
                text="Load & quantize an image to compare",
                fill=C["sub"],
                font=("Segoe UI", 13),
            )
            return

        box = (cw, ch)
        src_a = self._orig or self._quant
        src_b = self._quant or self._orig
        assert src_a is not None and src_b is not None

        a = self._fit(src_a, box)
        b = self._fit(src_b, box)
        # Letterbox onto a shared canvas-sized RGB background
        canvas_img_a = Image.new("RGB", (cw, ch), (30, 30, 46))
        canvas_img_b = Image.new("RGB", (cw, ch), (30, 30, 46))
        ox = (cw - a.size[0]) // 2
        oy = (ch - a.size[1]) // 2
        canvas_img_a.paste(a, (ox, oy))
        oxb = (cw - b.size[0]) // 2
        oyb = (ch - b.size[1]) // 2
        canvas_img_b.paste(b, (oxb, oyb))

        split_x = int(self._split * cw)
        left = canvas_img_a.crop((0, 0, max(split_x, 1), ch))
        right = canvas_img_b.crop((min(split_x, cw - 1), 0, cw, ch))

        self._tk_left = ImageTk.PhotoImage(left)
        self._tk_quant = ImageTk.PhotoImage(right)
        self.canvas.create_image(0, 0, anchor="nw", image=self._tk_left)
        self.canvas.create_image(split_x, 0, anchor="nw", image=self._tk_quant)

        # Divider + handle
        self.canvas.create_line(split_x, 0, split_x, ch, fill="#FFFFFF", width=2)
        self.canvas.create_rectangle(
            split_x - 6,
            ch // 2 - 22,
            split_x + 6,
            ch // 2 + 22,
            fill=C["blue"],
            outline="white",
            width=1,
        )
        self.canvas.create_text(
            8, 12, anchor="nw", text="Original", fill=C["blue"], font=("Segoe UI", 10, "bold")
        )
        self.canvas.create_text(
            cw - 8,
            12,
            anchor="ne",
            text="Quantized",
            fill=C["peach"],
            font=("Segoe UI", 10, "bold"),
        )


class HexedrawerGUI(ctk.CTk):
    """Main application window for Hexedrawer Fable 5."""

    def __init__(self) -> None:
        super().__init__()

        self.title("Hexedrawer Fable 5 – Advanced Automation Engine")
        self.geometry("1200x900")
        self.minsize(1000, 740)

        # Core modules
        self.config_mgr = ConfigManager("config.json")
        self.processor = ImageProcessor(self.config_mgr)
        self.traversal_gen = TraversalGenerator(self.config_mgr)
        self.calibrator = ColorCalibrator(self.config_mgr)
        self.engine = AutomationEngine(self.config_mgr, self.calibrator)
        self.checkpoint_mgr = CheckpointManager()

        # Apply persisted theme early
        theme = self.config_mgr.get("theme", "Dark")
        ctk.set_appearance_mode(theme)
        ctk.set_default_color_theme("blue")

        # Engine callbacks
        self.engine.on_progress_update = self._on_progress_update
        self.engine.on_status_change = self._on_status_change
        self.engine.on_log = self.log
        self.engine.on_error = self._on_engine_error
        self.engine.on_finished = self._on_engine_finished

        # State
        self.selected_image_path: Optional[str] = None
        self.original_pil_img: Optional[Image.Image] = None
        self.quantized_pil_img: Optional[Image.Image] = None
        self.label_map = None
        self.rgb_palette = None
        self.action_sequence: List[Dict[str, Any]] = []
        self._preview_job: Optional[str] = None
        self._stats_job: Optional[str] = None

        self._build_gui()
        self._show_lint_warnings()
        self._check_resume_availability()

        # Hotkeys
        self.hotkey_mgr = HotkeyManager(
            {
                "F1": lambda: self.after(0, self.open_area_selector),
                "F2": lambda: self.after(0, self.toggle_start_pause),
                "F3": lambda: self.after(0, self.stop_automation),
                "F4": lambda: self.after(0, self.reset_automation),
                "F6": lambda: self.after(0, self.process_and_quantize),
            }
        )
        if not self.hotkey_mgr.register_hotkeys():
            self.log(
                "WARN: Global hotkeys unavailable – use on-screen buttons "
                "(root/admin may be required).",
                level="WARN",
            )

        self.log("Hexedrawer Fable 5 initialized. All systems ready.")
        self._start_stats_ticker()

    # ==================================================================
    # GUI construction
    # ==================================================================
    def _build_gui(self) -> None:
        # Top banner
        top = ctk.CTkFrame(self, fg_color=C["bg"], corner_radius=10)
        top.pack(fill="x", padx=10, pady=(10, 5))

        ctk.CTkLabel(
            top,
            text="⚡ HEXEDRAWER FABLE 5",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=C["blue"],
        ).pack(side="left", padx=15, pady=10)

        ctk.CTkLabel(
            top,
            text="Advanced Automation Engine",
            font=ctk.CTkFont(size=12),
            text_color=C["sub"],
        ).pack(side="left", padx=(0, 10))

        self.status_badge = ctk.CTkLabel(
            top,
            text="STATUS: READY",
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=C["surface"],
            text_color=C["green"],
            corner_radius=8,
            padx=12,
            pady=4,
        )
        self.status_badge.pack(side="right", padx=15, pady=10)

        # Tabs
        self.tabview = ctk.CTkTabview(self, corner_radius=10)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=5)

        self.tab_main = self.tabview.add("🎨 Main")
        self.tab_finder = self.tabview.add("🖼️ Image Finder")
        self.tab_picker = self.tabview.add("🎯 Color Picker")
        self.tab_settings = self.tabview.add("⚙️ Settings")
        self.tab_config = self.tabview.add("🛠️ Config")
        self.tab_lang = self.tabview.add("🌐 Language")

        self._build_tab_main()
        self._build_tab_finder()
        self._build_tab_picker()
        self._build_tab_settings()
        self._build_tab_config()
        self._build_tab_lang()
        self._build_bottom_panel()

    # ---- Main tab -----------------------------------------------------
    def _build_tab_main(self) -> None:
        frame = ctk.CTkFrame(self.tab_main, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        btn_grid = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        btn_grid.pack(fill="x", pady=10, padx=10)

        def _btn(parent: Any, text: str, cmd: Any, **kw: Any) -> ctk.CTkButton:
            return ctk.CTkButton(
                parent,
                text=text,
                font=ctk.CTkFont(size=13, weight="bold"),
                command=cmd,
                height=44,
                **kw,
            )

        b_select = _btn(
            btn_grid, "📁 Select Image", self.select_image,
            fg_color=C["surface"], hover_color=C["overlay"],
        )
        b_select.grid(row=0, column=0, padx=8, pady=8, sticky="ew")

        b_area = _btn(
            btn_grid, "📐 Area (F1)", self.open_area_selector,
            fg_color=C["blue"], hover_color=C["lavender"], text_color=C["ink"],
        )
        b_area.grid(row=0, column=1, padx=8, pady=8, sticky="ew")

        b_quant = _btn(
            btn_grid, "🔮 Quantize (F6)", self.process_and_quantize,
            fg_color=C["peach"], hover_color=C["yellow"], text_color=C["ink"],
        )
        b_quant.grid(row=0, column=2, padx=8, pady=8, sticky="ew")

        b_dry = _btn(
            btn_grid, "🧪 Dry Run", self.run_dry_run,
            fg_color="#CBA6F7", hover_color=C["lavender"], text_color=C["ink"],
        )
        b_dry.grid(row=0, column=3, padx=8, pady=8, sticky="ew")

        self.btn_start = _btn(
            btn_grid, "▶ Start/Pause (F2)", self.toggle_start_pause,
            fg_color=C["green"], hover_color=C["teal"], text_color=C["ink"],
        )
        self.btn_start.grid(row=1, column=0, padx=8, pady=8, sticky="ew")

        b_reset = _btn(
            btn_grid, "🔄 Reset (F4)", self.reset_automation,
            fg_color=C["yellow"], hover_color="#F5E0DC", text_color=C["ink"],
        )
        b_reset.grid(row=1, column=1, padx=8, pady=8, sticky="ew")

        b_stop = _btn(
            btn_grid, "⏹ Stop (F3)", self.stop_automation,
            fg_color=C["red"], hover_color="#EBA0AC", text_color=C["ink"],
        )
        b_stop.grid(row=1, column=2, padx=8, pady=8, sticky="ew")

        self.btn_resume_ckpt = _btn(
            btn_grid, "💾 Resume Checkpoint", self.resume_from_checkpoint,
            fg_color="#74C7EC", hover_color=C["blue"], text_color=C["ink"],
        )
        self.btn_resume_ckpt.grid(row=1, column=3, padx=8, pady=8, sticky="ew")
        self.btn_resume_ckpt.configure(state="disabled")

        btn_grid.grid_columnconfigure((0, 1, 2, 3), weight=1)

        # Info cards
        info = ctk.CTkFrame(frame, fg_color=C["bg"], corner_radius=10)
        info.pack(fill="both", expand=True, pady=10, padx=10)

        self.lbl_selected_file = ctk.CTkLabel(
            info, text="Selected Image: None", font=ctk.CTkFont(size=13), anchor="w"
        )
        self.lbl_selected_file.pack(fill="x", padx=15, pady=6)

        region = self.config_mgr.get("draw_region", [100, 100, 500, 500])
        self.lbl_region_info = ctk.CTkLabel(
            info,
            text=(
                f"Draw Region (F1): X={region[0]}, Y={region[1]}, "
                f"W={region[2]}, H={region[3]}"
            ),
            font=ctk.CTkFont(size=13),
            anchor="w",
        )
        self.lbl_region_info.pack(fill="x", padx=15, pady=6)

        self.lbl_action_info = ctk.CTkLabel(
            info,
            text="Quantized Data: Ready to quantize (Press F6)",
            font=ctk.CTkFont(size=13),
            anchor="w",
        )
        self.lbl_action_info.pack(fill="x", padx=15, pady=6)

        self.lbl_dry_run = ctk.CTkLabel(
            info,
            text="Dry Run: —",
            font=ctk.CTkFont(size=13),
            anchor="w",
            text_color=C["sub"],
        )
        self.lbl_dry_run.pack(fill="x", padx=15, pady=6)

        self.lbl_checkpoint = ctk.CTkLabel(
            info,
            text="Checkpoint: none",
            font=ctk.CTkFont(size=12),
            anchor="w",
            text_color=C["sub"],
        )
        self.lbl_checkpoint.pack(fill="x", padx=15, pady=6)

    # ---- Image Finder tab ---------------------------------------------
    def _build_tab_finder(self) -> None:
        frame = ctk.CTkFrame(self.tab_finder, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Toolbar
        bar = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=8)
        bar.pack(fill="x", padx=6, pady=(0, 8))

        self.chk_smart_crop = ctk.CTkCheckBox(
            bar, text="Smart Crop", command=self._save_config_from_ui
        )
        if self.config_mgr.get("smart_crop_enabled", True):
            self.chk_smart_crop.select()
        self.chk_smart_crop.pack(side="left", padx=12, pady=8)

        ctk.CTkButton(
            bar,
            text="✂️ Re-apply Smart Crop Preview",
            width=200,
            command=self._refresh_original_preview,
            fg_color=C["surface"],
        ).pack(side="left", padx=8, pady=8)

        ctk.CTkLabel(
            bar,
            text="Drag the divider to compare Original vs Quantized",
            text_color=C["sub"],
            font=ctk.CTkFont(size=12),
        ).pack(side="right", padx=12)

        # Split-view
        self.before_after = BeforeAfterSlider(frame)
        self.before_after.pack(fill="both", expand=True, padx=6, pady=6)

        # Side thumbnails row
        thumbs = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=8)
        thumbs.pack(fill="x", padx=6, pady=6)
        thumbs.grid_columnconfigure((0, 1), weight=1)

        box_o = ctk.CTkFrame(thumbs, fg_color=C["bg"], corner_radius=8)
        box_o.grid(row=0, column=0, padx=8, pady=8, sticky="nsew")
        ctk.CTkLabel(
            box_o, text="Source Thumbnail", font=ctk.CTkFont(size=12, weight="bold")
        ).pack(pady=4)
        self.lbl_preview_orig = ctk.CTkLabel(
            box_o, text="No Image", fg_color=C["surface"], corner_radius=6, height=120
        )
        self.lbl_preview_orig.pack(fill="both", expand=True, padx=8, pady=8)

        box_q = ctk.CTkFrame(thumbs, fg_color=C["bg"], corner_radius=8)
        box_q.grid(row=0, column=1, padx=8, pady=8, sticky="nsew")
        ctk.CTkLabel(
            box_q, text="Quantized Thumbnail", font=ctk.CTkFont(size=12, weight="bold")
        ).pack(pady=4)
        self.lbl_preview_quant = ctk.CTkLabel(
            box_q, text="Not Quantized", fg_color=C["surface"], corner_radius=6, height=120
        )
        self.lbl_preview_quant.pack(fill="both", expand=True, padx=8, pady=8)

    # ---- Color Picker tab ---------------------------------------------
    def _build_tab_picker(self) -> None:
        frame = ctk.CTkFrame(self.tab_picker, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=12, pady=12)

        # Header
        head = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        head.pack(fill="x", padx=4, pady=(0, 8))
        ctk.CTkLabel(
            head,
            text="🎯 Colour Wheel & Brightness Slider",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left", padx=14, pady=10)
        ctk.CTkLabel(
            head,
            text="Click the wheel for Hue/Saturation · drag the bar for Value/Brightness",
            text_color=C["sub"],
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=8)

        # Interactive wheel + slider
        self.color_wheel = ColorWheelPicker(
            frame,
            wheel_size=240,
            on_color_change=self._on_picker_color_changed,
        )
        self.color_wheel.pack(fill="x", padx=4, pady=6)

        # Action buttons under the wheel
        actions = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        actions.pack(fill="x", padx=4, pady=6)

        ctk.CTkButton(
            actions,
            text="🖱 Click Colour on Target App",
            command=self._test_click_mapped_color,
            fg_color=C["blue"],
            text_color=C["ink"],
            font=ctk.CTkFont(weight="bold"),
            height=36,
        ).pack(side="left", padx=10, pady=10)

        ctk.CTkButton(
            actions,
            text="👁 Show Mapped Point Overlay",
            command=self._show_mapped_point_overlay,
            fg_color=C["surface"],
            height=36,
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(
            actions,
            text="🎯 Calibrate Circle",
            command=self.open_circle_calibrator,
            fg_color=C["peach"],
            text_color=C["ink"],
            height=36,
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(
            actions,
            text="📏 Calibrate Slider",
            command=self.open_slider_calibrator,
            fg_color="#CBA6F7",
            text_color=C["ink"],
            height=36,
        ).pack(side="left", padx=6, pady=10)

        self.lbl_picker_hint = ctk.CTkLabel(
            actions,
            text="Tip: calibrate the target app’s wheel, then test-click colours here.",
            text_color=C["sub"],
            font=ctk.CTkFont(size=11),
        )
        self.lbl_picker_hint.pack(side="right", padx=12)

        # Quantized palette swatches
        pal_box = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        pal_box.pack(fill="both", expand=True, padx=4, pady=6)
        ctk.CTkLabel(
            pal_box,
            text="🎨 Quantized Palette (click a swatch to load it on the wheel)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.palette_bar = PaletteSwatchBar(
            pal_box, on_select=self._on_palette_swatch_selected
        )
        self.palette_bar.pack(fill="x", padx=8, pady=(0, 10))

        # Initial mapping text
        self._refresh_picker_mapping()

    def _on_picker_color_changed(self, rgb: Tuple[int, int, int], hsv: Tuple[float, float, float]) -> None:
        self._refresh_picker_mapping(rgb)

    def _refresh_picker_mapping(
        self, rgb: Optional[Tuple[int, int, int]] = None
    ) -> None:
        if not hasattr(self, "color_wheel"):
            return
        if rgb is None:
            rgb = self.color_wheel.get_rgb()
        try:
            wheel_pt, slider_pt = self.calibrator.get_color_picker_coords(rgb)
            text = (
                f"Mapped picker → wheel ({wheel_pt[0]:.0f}, {wheel_pt[1]:.0f})  ·  "
                f"slider ({slider_pt[0]:.0f}, {slider_pt[1]:.0f})"
            )
        except Exception as exc:  # noqa: BLE001
            text = f"Mapped picker: error ({exc})"
        self.color_wheel.set_mapping_text(text)

    def _on_palette_swatch_selected(
        self, idx: int, rgb: Tuple[int, int, int]
    ) -> None:
        self.color_wheel.set_rgb(rgb)
        self.log(
            f"Palette colour #{idx} loaded: RGB{rgb} {rgb_to_hex(rgb)}",
            level="OK",
        )
        self._refresh_picker_mapping(rgb)

    def _test_click_mapped_color(self) -> None:
        """Move mouse and click the calibrated wheel+slider for the current colour."""
        rgb = self.color_wheel.get_rgb()
        try:
            wheel_pt, slider_pt = self.calibrator.get_color_picker_coords(rgb)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Colour Test", f"Mapping failed: {exc}")
            return

        self.log(
            f"Test-clicking RGB{rgb} → wheel {wheel_pt} slider {slider_pt} in 1.2s…",
            level="WARN",
        )
        self.lbl_picker_hint.configure(
            text="Switch to your drawing app now — clicking in 1.2s…"
        )

        def _do_clicks() -> None:
            try:
                from pynput.mouse import Button, Controller

                mouse = Controller()
                mouse.position = (int(round(wheel_pt[0])), int(round(wheel_pt[1])))
                time.sleep(0.05)
                mouse.click(Button.left, 1)
                time.sleep(0.08)
                mouse.position = (int(round(slider_pt[0])), int(round(slider_pt[1])))
                time.sleep(0.05)
                mouse.click(Button.left, 1)
                self.after(
                    0,
                    lambda: self.log(
                        f"Test-clicked RGB{rgb} on target colour picker.", level="OK"
                    ),
                )
                self.after(
                    0,
                    lambda: self.lbl_picker_hint.configure(
                        text="Test click done. Check the target app’s selected colour."
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                self.after(
                    0,
                    lambda: self.log(f"Test click failed: {exc}", level="ERROR"),
                )
                self.after(
                    0,
                    lambda: messagebox.showerror(
                        "Colour Test",
                        f"Could not control the mouse:\n{exc}\n\n"
                        "Install pynput and ensure a desktop session is available.",
                    ),
                )

        threading.Thread(target=lambda: (time.sleep(1.2), _do_clicks()), daemon=True).start()

    def _show_mapped_point_overlay(self) -> None:
        """Fullscreen overlay marking where the current colour maps on screen."""
        rgb = self.color_wheel.get_rgb()
        try:
            wheel_pt, slider_pt = self.calibrator.get_color_picker_coords(rgb)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Overlay", f"Mapping failed: {exc}")
            return

        circle = self.config_mgr.get("circle_params_calib", [500, 500, 100, 0.0])
        slider = self.config_mgr.get("slider_params_calib", [400, 650, 600, 650])
        hx = rgb_to_hex(rgb)

        overlay = CalibrationPreviewOverlay(self, circle, slider, duration_ms=4000)
        # Extra markers for this colour's mapped points
        try:
            wx, wy = int(round(wheel_pt[0])), int(round(wheel_pt[1]))
            sx, sy = int(round(slider_pt[0])), int(round(slider_pt[1]))
            c = overlay.canvas
            c.create_oval(wx - 10, wy - 10, wx + 10, wy + 10, outline=hx, width=3)
            c.create_oval(wx - 3, wy - 3, wx + 3, wy + 3, fill="white", outline="")
            c.create_text(
                wx,
                wy - 18,
                text=f"Wheel {hx}",
                fill="white",
                font=("Consolas", 11, "bold"),
            )
            c.create_oval(sx - 10, sy - 10, sx + 10, sy + 10, outline=hx, width=3)
            c.create_oval(sx - 3, sy - 3, sx + 3, sy + 3, fill="white", outline="")
            c.create_text(
                sx,
                sy - 18,
                text=f"Slider V",
                fill="white",
                font=("Consolas", 11, "bold"),
            )
        except Exception:  # noqa: BLE001
            pass
        self.log(f"Showing mapped points for {hx} on screen overlay.")

    # ---- Settings tab -------------------------------------------------
    def _build_tab_settings(self) -> None:
        frame = ctk.CTkFrame(self.tab_settings, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=20)

        box = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        box.pack(fill="both", expand=True, padx=10, pady=10)

        # K Clusters
        row1 = ctk.CTkFrame(box, fg_color="transparent")
        row1.pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(
            row1, text="K Clusters (2–256):", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        self.ent_k = ctk.CTkEntry(row1, width=60, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_k.insert(0, str(self.config_mgr.get("k_clusters", 10)))
        self.ent_k.pack(side="right", padx=(10, 0))
        self.spin_k = ctk.CTkSlider(
            row1, from_=2, to=256, number_of_steps=254, command=self._on_k_slider_change
        )
        self.spin_k.set(self.config_mgr.get("k_clusters", 10))
        self.spin_k.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_k.bind("<Return>", lambda _e: self._on_k_entry_change())
        self.ent_k.bind("<FocusOut>", lambda _e: self._on_k_entry_change())

        # Draw Delay
        row2 = ctk.CTkFrame(box, fg_color="transparent")
        row2.pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(
            row2, text="Draw Delay (seconds):", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        self.ent_delay = ctk.CTkEntry(row2, width=80, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_delay.insert(0, f"{self.config_mgr.get('interval', 0.0055):.4f}")
        self.ent_delay.pack(side="right", padx=(10, 0))
        self.spin_delay = ctk.CTkSlider(
            row2, from_=0.0, to=0.05, number_of_steps=500, command=self._on_delay_slider_change
        )
        self.spin_delay.set(self.config_mgr.get("interval", 0.0055))
        self.spin_delay.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_delay.bind("<Return>", lambda _e: self._on_delay_entry_change())

        # Brush Size
        row3 = ctk.CTkFrame(box, fg_color="transparent")
        row3.pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(
            row3, text="Brush Size (px):", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        self.ent_brush = ctk.CTkEntry(row3, width=60, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_brush.insert(0, str(self.config_mgr.get("brush_size", 1)))
        self.ent_brush.pack(side="right", padx=(10, 0))
        self.spin_brush = ctk.CTkSlider(
            row3, from_=1, to=20, number_of_steps=19, command=self._on_brush_slider_change
        )
        self.spin_brush.set(self.config_mgr.get("brush_size", 1))
        self.spin_brush.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_brush.bind("<Return>", lambda _e: self._on_brush_entry_change())

        # Color Tolerance (NEW)
        row4 = ctk.CTkFrame(box, fg_color="transparent")
        row4.pack(fill="x", padx=20, pady=12)
        ctk.CTkLabel(
            row4,
            text="Color Tolerance (merge near clusters):",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")
        self.ent_tol = ctk.CTkEntry(row4, width=60, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_tol.insert(0, f"{float(self.config_mgr.get('color_tolerance', 0.0)):.1f}")
        self.ent_tol.pack(side="right", padx=(10, 0))
        self.spin_tol = ctk.CTkSlider(
            row4, from_=0.0, to=100.0, number_of_steps=200, command=self._on_tol_slider_change
        )
        self.spin_tol.set(float(self.config_mgr.get("color_tolerance", 0.0)))
        self.spin_tol.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_tol.bind("<Return>", lambda _e: self._on_tol_entry_change())

        # Theme toggle (NEW)
        row5 = ctk.CTkFrame(box, fg_color="transparent")
        row5.pack(fill="x", padx=20, pady=16)
        ctk.CTkLabel(
            row5, text="Theme:", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        self.combo_theme = ctk.CTkOptionMenu(
            row5,
            values=["Dark", "Light", "System"],
            command=self._on_theme_change,
            width=120,
        )
        self.combo_theme.set(self.config_mgr.get("theme", "Dark"))
        self.combo_theme.pack(side="left", padx=15)

        ctk.CTkLabel(
            row5, text="Brush Mode:", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left", padx=(30, 5))
        self.combo_brush_mode = ctk.CTkOptionMenu(
            row5,
            values=["click_once", "square_clicks", "scale_coords"],
            command=lambda _v: self._save_config_from_ui(),
            width=140,
        )
        self.combo_brush_mode.set(self.config_mgr.get("brush_mode", "click_once"))
        self.combo_brush_mode.pack(side="left", padx=8)

        # Low priority
        row6 = ctk.CTkFrame(box, fg_color="transparent")
        row6.pack(fill="x", padx=20, pady=8)
        self.chk_low_pri = ctk.CTkCheckBox(
            row6, text="Low-Priority Mode (extra delay under load)",
            command=self._save_config_from_ui,
        )
        if self.config_mgr.get("low_priority_mode", False):
            self.chk_low_pri.select()
        self.chk_low_pri.pack(side="left")

        tip = ctk.CTkLabel(
            box,
            text=(
                "Tip: adjusting K Clusters or Color Tolerance while an image is loaded "
                "will refresh the quantized preview after a short debounce."
            ),
            text_color=C["sub"],
            font=ctk.CTkFont(size=11),
            wraplength=800,
            justify="left",
        )
        tip.pack(anchor="w", padx=20, pady=(4, 16))

    # ---- Config tab ---------------------------------------------------
    def _build_tab_config(self) -> None:
        scroll = ctk.CTkScrollableFrame(self.tab_config, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=10, pady=10)

        # 1. Enhancement
        sec1 = ctk.CTkFrame(scroll, fg_color=C["bg2"], corner_radius=10)
        sec1.pack(fill="x", pady=8, padx=8)
        ctk.CTkLabel(
            sec1,
            text="🖼️ Enhancement & Preview",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=15, pady=10)

        self.chk_preview = ctk.CTkCheckBox(
            sec1, text="Enable Quantized Preview", command=self._save_config_from_ui
        )
        if self.config_mgr.get("quantized_preview", True):
            self.chk_preview.select()
        self.chk_preview.pack(anchor="w", padx=20, pady=4)

        self.chk_enhancer = ctk.CTkCheckBox(
            sec1, text="Enable Real-ESRGAN Image Enhancer", command=self._save_config_from_ui
        )
        if self.config_mgr.get("enhancer_enabled", False):
            self.chk_enhancer.select()
        self.chk_enhancer.pack(anchor="w", padx=20, pady=4)

        row_esr = ctk.CTkFrame(sec1, fg_color="transparent")
        row_esr.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(row_esr, text="Real-ESRGAN Path:").pack(side="left")
        self.ent_esrgan_path = ctk.CTkEntry(row_esr, width=300)
        self.ent_esrgan_path.insert(
            0, self.config_mgr.get("realesrgan_path", "./realesrgan-ncnn-vulkan")
        )
        self.ent_esrgan_path.pack(side="left", padx=8)
        ctk.CTkLabel(row_esr, text="Scale:").pack(side="left", padx=(10, 4))
        self.combo_esrgan_scale = ctk.CTkOptionMenu(
            row_esr, values=["2", "3", "4"], width=70,
            command=lambda _v: self._save_config_from_ui(),
        )
        self.combo_esrgan_scale.set(str(self.config_mgr.get("enhancer_custom_scale", 2)))
        self.combo_esrgan_scale.pack(side="left")

        # 2. Color / clustering
        sec2 = ctk.CTkFrame(scroll, fg_color=C["bg2"], corner_radius=10)
        sec2.pack(fill="x", pady=8, padx=8)
        ctk.CTkLabel(
            sec2,
            text="🎨 Color Space & Clustering Pipeline",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=15, pady=10)

        r_cs = ctk.CTkFrame(sec2, fg_color="transparent")
        r_cs.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_cs, text="Color Space:").pack(side="left")
        self.combo_colorspace = ctk.CTkOptionMenu(
            r_cs, values=["sRGB", "Oklab", "CIELAB"],
            command=lambda _v: self._save_config_from_ui(),
        )
        self.combo_colorspace.set(
            self.config_mgr.get("quantization_color_space", "sRGB")
        )
        self.combo_colorspace.pack(side="left", padx=12)

        ctk.CTkLabel(r_cs, text="Method:").pack(side="left", padx=(12, 4))
        self.combo_method = ctk.CTkOptionMenu(
            r_cs, values=["very_fast", "kmeans++", "classic"],
            command=lambda _v: self._save_config_from_ui(),
        )
        self.combo_method.set(self.config_mgr.get("quantization_method", "very_fast"))
        self.combo_method.pack(side="left", padx=8)

        ctk.CTkLabel(r_cs, text="K-Means Iters:").pack(side="left", padx=(12, 4))
        self.ent_kmeans_iters = ctk.CTkEntry(r_cs, width=70)
        self.ent_kmeans_iters.insert(
            0, str(self.config_mgr.get("kmeans_iterations", 100))
        )
        self.ent_kmeans_iters.pack(side="left")

        r_bil = ctk.CTkFrame(sec2, fg_color="transparent")
        r_bil.pack(fill="x", padx=20, pady=6)
        self.chk_bilateral = ctk.CTkCheckBox(
            r_bil, text="Stray-Pixel Removal (Bilateral Filter)",
            command=self._save_config_from_ui,
        )
        if self.config_mgr.get("stray_pixel_removal_enabled", False):
            self.chk_bilateral.select()
        self.chk_bilateral.pack(side="left")
        ctk.CTkLabel(r_bil, text="d:").pack(side="left", padx=(12, 2))
        self.ent_bil_d = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_d.insert(0, str(self.config_mgr.get("bilateral_filter_d", 9)))
        self.ent_bil_d.pack(side="left")
        ctk.CTkLabel(r_bil, text="σColor:").pack(side="left", padx=(8, 2))
        self.ent_bil_sc = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_sc.insert(
            0, str(self.config_mgr.get("bilateral_filter_sigma_color", 75))
        )
        self.ent_bil_sc.pack(side="left")
        ctk.CTkLabel(r_bil, text="σSpace:").pack(side="left", padx=(8, 2))
        self.ent_bil_ss = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_ss.insert(
            0, str(self.config_mgr.get("bilateral_filter_sigma_space", 75))
        )
        self.ent_bil_ss.pack(side="left")

        # 3. Traversal
        sec3 = ctk.CTkFrame(scroll, fg_color=C["bg2"], corner_radius=10)
        sec3.pack(fill="x", pady=8, padx=8)
        ctk.CTkLabel(
            sec3,
            text="🧭 Drawing Order & DFS Neighbor Traversal",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=15, pady=10)

        r_dt = ctk.CTkFrame(sec3, fg_color="transparent")
        r_dt.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_dt, text="Layer Sort:").pack(side="left")
        self.combo_sort = ctk.CTkOptionMenu(
            r_dt,
            values=[
                "largest_to_smallest",
                "smallest_to_largest",
                "bright_to_dark",
                "dark_to_bright",
            ],
            command=lambda _v: self._save_config_from_ui(),
            width=180,
        )
        self.combo_sort.set(
            self.config_mgr.get("layer_sort_strategy", "largest_to_smallest")
        )
        self.combo_sort.pack(side="left", padx=10)

        ctk.CTkLabel(r_dt, text="DFS Module:").pack(side="left", padx=(16, 4))
        self.combo_dfs = ctk.CTkOptionMenu(
            r_dt, values=["old", "new"],
            command=lambda _v: self._save_config_from_ui(), width=80,
        )
        self.combo_dfs.set(self.config_mgr.get("dfs_module_choice", "new"))
        self.combo_dfs.pack(side="left")

        ctk.CTkLabel(r_dt, text="Draw Order:").pack(side="left", padx=(16, 4))
        self.combo_draw_order = ctk.CTkOptionMenu(
            r_dt,
            values=["top_to_bottom", "bottom_to_top", "left_to_right", "right_to_left"],
            command=lambda _v: self._save_config_from_ui(),
            width=140,
        )
        self.combo_draw_order.set(self.config_mgr.get("draw_order", "top_to_bottom"))
        self.combo_draw_order.pack(side="left")

        r_neighbor = ctk.CTkFrame(sec3, fg_color="transparent")
        r_neighbor.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_neighbor, text="Directionality:").pack(side="left")
        self.combo_dirs = ctk.CTkOptionMenu(
            r_neighbor, values=["8-Directional", "4-Directional"],
            command=lambda _v: self._save_config_from_ui(),
        )
        self.combo_dirs.set(
            self.config_mgr.get("neighbor_directionality", "8-Directional")
        )
        self.combo_dirs.pack(side="left", padx=10)
        ctk.CTkLabel(r_neighbor, text="Neighbor Order:").pack(side="left", padx=(16, 4))
        self.ent_neighbor_order = ctk.CTkEntry(r_neighbor, width=120)
        self.ent_neighbor_order.insert(
            0, str(self.config_mgr.get("custom_neighbor_order", "12345678"))
        )
        self.ent_neighbor_order.pack(side="left")

        r_sm = ctk.CTkFrame(sec3, fg_color="transparent")
        r_sm.pack(fill="x", padx=20, pady=6)
        self.chk_smart_merge = ctk.CTkCheckBox(
            r_sm, text="Smart Merge Small Clusters", command=self._save_config_from_ui
        )
        if self.config_mgr.get("smart_merge_enabled", False):
            self.chk_smart_merge.select()
        self.chk_smart_merge.pack(side="left")
        ctk.CTkLabel(r_sm, text="Min Region Size:").pack(side="left", padx=(12, 4))
        self.ent_min_pixels = ctk.CTkEntry(r_sm, width=60)
        self.ent_min_pixels.insert(
            0,
            str(
                self.config_mgr.get(
                    "min_region_size",
                    self.config_mgr.get("smart_merge_min_pixels", 5),
                )
            ),
        )
        self.ent_min_pixels.pack(side="left")

        r_ckpt = ctk.CTkFrame(sec3, fg_color="transparent")
        r_ckpt.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(r_ckpt, text="Checkpoint Interval (pixels):").pack(side="left")
        self.ent_ckpt_interval = ctk.CTkEntry(r_ckpt, width=80)
        self.ent_ckpt_interval.insert(
            0, str(self.config_mgr.get("checkpoint_interval", 500))
        )
        self.ent_ckpt_interval.pack(side="left", padx=10)

        # 4. Calibration + presets
        sec4 = ctk.CTkFrame(scroll, fg_color=C["bg2"], corner_radius=10)
        sec4.pack(fill="x", pady=8, padx=8)
        ctk.CTkLabel(
            sec4,
            text="🎯 Color Picker Calibration & Presets",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=15, pady=10)

        r_cal = ctk.CTkFrame(sec4, fg_color="transparent")
        r_cal.pack(fill="x", padx=20, pady=4)
        ctk.CTkButton(
            r_cal, text="🎯 Calibrate Circle", command=self.open_circle_calibrator,
            fg_color=C["blue"], text_color=C["ink"], font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            r_cal, text="📏 Calibrate Slider", command=self.open_slider_calibrator,
            fg_color=C["peach"], text_color=C["ink"], font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            r_cal, text="🤖 Auto-Calibrate (RGB)", command=self.open_auto_calibrator,
            fg_color="#CBA6F7", text_color=C["ink"], font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            r_cal, text="👁 Preview Overlay", command=self.show_calibration_preview,
            fg_color=C["surface"], font=ctk.CTkFont(weight="bold"),
        ).pack(side="left", padx=6)

        r_rot = ctk.CTkFrame(sec4, fg_color="transparent")
        r_rot.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(r_rot, text="Palette Rotation:").pack(side="left")
        self.combo_rotation = ctk.CTkOptionMenu(
            r_rot, values=["ccw", "cw"], width=80,
            command=lambda _v: self._save_config_from_ui(),
        )
        self.combo_rotation.set(
            self.config_mgr.get("palette_rotation_direction_calib", "ccw")
        )
        self.combo_rotation.pack(side="left", padx=10)

        self.lbl_calib_status = ctk.CTkLabel(
            sec4,
            text=(
                f"Circle: {self.config_mgr.get('circle_params_calib')} | "
                f"Slider: {self.config_mgr.get('slider_params_calib')}"
            ),
            font=ctk.CTkFont(size=11),
            text_color=C["sub"],
        )
        self.lbl_calib_status.pack(anchor="w", padx=20, pady=4)

        # Presets row
        r_pre = ctk.CTkFrame(sec4, fg_color="transparent")
        r_pre.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(r_pre, text="Calibration Preset:").pack(side="left")
        names = self.config_mgr.list_preset_names() or ["(none)"]
        self.combo_preset = ctk.CTkOptionMenu(r_pre, values=names, width=160)
        self.combo_preset.set(names[0])
        self.combo_preset.pack(side="left", padx=8)
        ctk.CTkButton(
            r_pre, text="Load", width=70, command=self._load_preset,
            fg_color=C["green"], text_color=C["ink"],
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            r_pre, text="Save As…", width=90, command=self._save_preset,
            fg_color=C["blue"], text_color=C["ink"],
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            r_pre, text="Delete", width=70, command=self._delete_preset,
            fg_color=C["red"], text_color=C["ink"],
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            scroll,
            text="💾 Save Configuration",
            command=self._save_config_from_ui,
            fg_color=C["green"],
            text_color=C["ink"],
            font=ctk.CTkFont(size=14, weight="bold"),
            height=40,
        ).pack(fill="x", padx=16, pady=14)

    # ---- Language tab -------------------------------------------------
    def _build_tab_lang(self) -> None:
        frame = ctk.CTkFrame(self.tab_lang, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=20)
        box = ctk.CTkFrame(frame, fg_color=C["bg2"], corner_radius=10)
        box.pack(fill="x", padx=10, pady=10)
        ctk.CTkLabel(
            box,
            text="🌐 Application Interface Language",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=15, pady=15)
        r = ctk.CTkFrame(box, fg_color="transparent")
        r.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(r, text="Language:").pack(side="left")
        self.combo_lang = ctk.CTkOptionMenu(
            r,
            values=["English", "Español", "Français", "Deutsch", "中文", "日本語"],
            command=lambda v: self.config_mgr.set("language", v),
        )
        self.combo_lang.set(self.config_mgr.get("language", "English"))
        self.combo_lang.pack(side="left", padx=15)
        ctk.CTkLabel(
            box,
            text="Full i18n strings are a placeholder in Fable 5 – selection is persisted.",
            text_color=C["sub"],
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=20, pady=(0, 16))

    # ---- Bottom progress + console ------------------------------------
    def _build_bottom_panel(self) -> None:
        bottom = ctk.CTkFrame(self, fg_color=C["bg2"], corner_radius=10)
        bottom.pack(fill="x", padx=10, pady=(5, 10))

        prog_row = ctk.CTkFrame(bottom, fg_color="transparent")
        prog_row.pack(fill="x", padx=15, pady=(10, 4))

        self.progress_bar = ctk.CTkProgressBar(prog_row, height=14, corner_radius=7)
        self.progress_bar.set(0.0)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 12))

        self.lbl_progress = ctk.CTkLabel(
            prog_row,
            text="Pixels Drawn: 0 / 0 (0%)",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=C["blue"],
        )
        self.lbl_progress.pack(side="right")

        stats_row = ctk.CTkFrame(bottom, fg_color="transparent")
        stats_row.pack(fill="x", padx=15, pady=(0, 4))
        self.lbl_time_elapsed = ctk.CTkLabel(
            stats_row, text="Elapsed: 0s", font=ctk.CTkFont(size=12), text_color=C["sub"]
        )
        self.lbl_time_elapsed.pack(side="left")
        self.lbl_time_eta = ctk.CTkLabel(
            stats_row, text="ETA: —", font=ctk.CTkFont(size=12), text_color=C["sub"]
        )
        self.lbl_time_eta.pack(side="left", padx=20)

        console_frame = ctk.CTkFrame(bottom, fg_color=C["bg3"], corner_radius=8)
        console_frame.pack(fill="x", padx=15, pady=(4, 10))

        self.txt_console = tk.Text(
            console_frame,
            height=6,
            bg=C["bg3"],
            fg=C["text"],
            insertbackground="white",
            font=("Consolas", 10),
            relief="flat",
            highlightthickness=0,
        )
        self.txt_console.pack(fill="both", expand=True, padx=5, pady=5)
        self.txt_console.tag_config("INFO", foreground=C["text"])
        self.txt_console.tag_config("WARN", foreground=C["yellow"])
        self.txt_console.tag_config("ERROR", foreground=C["red"])
        self.txt_console.tag_config("OK", foreground=C["green"])

    # ==================================================================
    # Actions
    # ==================================================================
    def select_image(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Image for Hexedrawer Fable 5",
            filetypes=[
                ("Image Files", "*.png *.jpg *.jpeg *.bmp *.tga *.webp *.tif *.tiff"),
                ("All Files", "*.*"),
            ],
        )
        if not path:
            return
        self.selected_image_path = path
        self.lbl_selected_file.configure(text=f"Selected Image: {path}")
        self.log(f"Selected image: {path}")
        self._refresh_original_preview()

    def _refresh_original_preview(self) -> None:
        if not self.selected_image_path:
            return
        try:
            self._save_config_from_ui()
            img = self.processor.load_preview(self.selected_image_path)
            self.original_pil_img = img
            thumb = img.copy()
            thumb.thumbnail((280, 200), Image.Resampling.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=thumb.size)
            self.lbl_preview_orig.configure(image=ctk_img, text="")
            self.before_after.set_images(self.original_pil_img, self.quantized_pil_img)
        except Exception as exc:  # noqa: BLE001
            self.log(f"Error rendering image preview: {exc}", level="ERROR")

    def open_area_selector(self) -> None:
        self.log("Opening Area Selector (F1)…")
        AreaSelectorOverlay(self, self._on_area_selected)

    def _on_area_selected(self, region: list) -> None:
        self.config_mgr.set("draw_region", region)
        self.lbl_region_info.configure(
            text=(
                f"Draw Region (F1): X={region[0]}, Y={region[1]}, "
                f"W={region[2]}, H={region[3]}"
            )
        )
        self.log(f"Updated Draw Region: {region}", level="OK")

    def open_circle_calibrator(self) -> None:
        self.log("Circle calibrator: click center, then 0° hue perimeter.")
        CircleCalibratorOverlay(self, self._on_circle_calibrated)

    def _on_circle_calibrated(self, center_pt: Tuple[int, int], peri: Tuple[int, int]) -> None:
        params = self.calibrator.calibrate_circle(center_pt, peri)
        self._refresh_calib_label()
        self.log(f"Color circle calibrated: {params}", level="OK")
        self.show_calibration_preview()

    def open_slider_calibrator(self) -> None:
        self.log("Slider calibrator: click 0% then 100% endpoints.")
        SliderCalibratorOverlay(self, self._on_slider_calibrated)

    def _on_slider_calibrated(self, start_pt: Tuple[int, int], end_pt: Tuple[int, int]) -> None:
        params = self.calibrator.calibrate_slider(start_pt, end_pt)
        self._refresh_calib_label()
        self.log(f"Brightness slider calibrated: {params}", level="OK")
        self.show_calibration_preview()

    def open_auto_calibrator(self) -> None:
        self.log("Auto-calibrate: click pure RED, GREEN, then BLUE on the wheel.")
        AutoCalibrateOverlay(self, self._on_auto_calibrated)

    def _on_auto_calibrated(self, samples: list) -> None:
        params = self.calibrator.auto_calibrate_from_rgb_clicks(samples)
        if params is None:
            self.log("Auto-calibration failed – check your sample clicks.", level="ERROR")
            messagebox.showerror("Auto-Calibrate", "Calibration failed. Try again.")
            return
        self._refresh_calib_label()
        self.log(f"Auto-calibrated circle: {params}", level="OK")
        self.show_calibration_preview()

    def show_calibration_preview(self) -> None:
        circle = self.config_mgr.get("circle_params_calib", [500, 500, 100, 0.0])
        slider = self.config_mgr.get("slider_params_calib", [400, 650, 600, 650])
        CalibrationPreviewOverlay(self, circle, slider, duration_ms=2800)

    def _refresh_calib_label(self) -> None:
        self.lbl_calib_status.configure(
            text=(
                f"Circle: {self.config_mgr.get('circle_params_calib')} | "
                f"Slider: {self.config_mgr.get('slider_params_calib')}"
            )
        )
        # Keep the Color Picker mapping readout in sync after recalibration
        if hasattr(self, "color_wheel"):
            self._refresh_picker_mapping()

    # ---- Presets ------------------------------------------------------
    def _refresh_preset_combo(self) -> None:
        names = self.config_mgr.list_preset_names() or ["(none)"]
        self.combo_preset.configure(values=names)
        self.combo_preset.set(names[0])

    def _save_preset(self) -> None:
        name = simpledialog.askstring(
            "Save Preset", "Preset name (e.g. Aseprite, Minecraft):", parent=self
        )
        if not name:
            return
        self._save_config_from_ui()
        self.config_mgr.save_preset(name.strip())
        self._refresh_preset_combo()
        self.combo_preset.set(name.strip())
        self.log(f"Saved calibration preset '{name.strip()}'", level="OK")

    def _load_preset(self) -> None:
        name = self.combo_preset.get()
        if not name or name == "(none)":
            return
        if self.config_mgr.load_preset(name):
            self._reload_ui_from_config()
            self.log(f"Loaded calibration preset '{name}'", level="OK")
        else:
            self.log(f"Preset '{name}' not found", level="WARN")

    def _delete_preset(self) -> None:
        name = self.combo_preset.get()
        if not name or name == "(none)":
            return
        if self.config_mgr.delete_preset(name):
            self._refresh_preset_combo()
            self.log(f"Deleted preset '{name}'")
        else:
            self.log(f"Could not delete preset '{name}'", level="WARN")

    def _reload_ui_from_config(self) -> None:
        """Push config values back into widgets after loading a preset."""
        cfg = self.config_mgr
        self.spin_k.set(cfg.get("k_clusters", 10))
        self.ent_k.delete(0, tk.END)
        self.ent_k.insert(0, str(cfg.get("k_clusters", 10)))
        self.spin_delay.set(cfg.get("interval", 0.0055))
        self.ent_delay.delete(0, tk.END)
        self.ent_delay.insert(0, f"{cfg.get('interval', 0.0055):.4f}")
        self.spin_brush.set(cfg.get("brush_size", 1))
        self.ent_brush.delete(0, tk.END)
        self.ent_brush.insert(0, str(cfg.get("brush_size", 1)))
        self.combo_brush_mode.set(cfg.get("brush_mode", "click_once"))
        self.combo_rotation.set(cfg.get("palette_rotation_direction_calib", "ccw"))
        region = cfg.get("draw_region", [100, 100, 500, 500])
        self.lbl_region_info.configure(
            text=(
                f"Draw Region (F1): X={region[0]}, Y={region[1]}, "
                f"W={region[2]}, H={region[3]}"
            )
        )
        self._refresh_calib_label()

    # ---- Quantize / Dry run -------------------------------------------
    def process_and_quantize(self) -> None:
        if not self.selected_image_path:
            messagebox.showwarning("No Image", "Please select an image first!")
            return
        self.log("Processing and quantizing image…")
        self._save_config_from_ui()
        self._set_status_badge("Quantizing…", C["yellow"])

        def _worker() -> None:
            try:
                draw_region = self.config_mgr.get("draw_region", [100, 100, 500, 500])
                quant_img, label_map, palette = self.processor.process_image(
                    self.selected_image_path, draw_region=draw_region
                )
                actions = self.traversal_gen.generate_action_sequence(
                    label_map, palette, draw_region
                )
                self.after(
                    0,
                    lambda: self._on_quantize_finished(
                        quant_img, label_map, palette, actions
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Quantization failed: %s", exc, exc_info=True)
                self.after(0, lambda: self.log(f"Quantization Error: {exc}", level="ERROR"))
                self.after(0, lambda: self._set_status_badge("ERROR", C["red"]))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_quantize_finished(
        self, quant_img: Image.Image, label_map: Any, palette: Any, actions: list
    ) -> None:
        self.quantized_pil_img = quant_img
        self.label_map = label_map
        self.rgb_palette = palette
        self.action_sequence = actions
        self.engine.set_actions(actions, image_path=self.selected_image_path)

        if self.config_mgr.get("quantized_preview", True):
            preview = quant_img.copy()
            preview.thumbnail((280, 200), Image.Resampling.LANCZOS)
            ctk_img = ctk.CTkImage(
                light_image=preview, dark_image=preview, size=preview.size
            )
            self.lbl_preview_quant.configure(image=ctk_img, text="")

        self.before_after.set_images(self.original_pil_img, self.quantized_pil_img)

        # Refresh colour-picker palette swatches
        if hasattr(self, "palette_bar"):
            try:
                self.palette_bar.set_palette(palette)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Palette bar update failed: %s", exc)

        self.lbl_action_info.configure(
            text=(
                f"Quantized Data: {len(palette)} Colors | "
                f"{len(actions)} Total Pixels | Actions Generated"
            )
        )
        self._set_status_badge("READY", C["green"])
        self.log(
            f"Quantization finished – {len(palette)} colours, {len(actions)} actions.",
            level="OK",
        )
        # Auto dry-run summary
        stats = self.traversal_gen.dry_run(actions)
        self.lbl_dry_run.configure(
            text=(
                f"Dry Run: {stats['total_pixels']} px · "
                f"{stats['unique_colors']} colours · "
                f"{stats['total_clicks']} clicks · "
                f"~{stats['estimated_time_str']}"
            )
        )

    def run_dry_run(self) -> None:
        if not self.action_sequence:
            # Try to quantize first if image is loaded
            if self.selected_image_path:
                self.log("No actions yet – quantizing first for dry run…")
                self.process_and_quantize()
                return
            messagebox.showwarning("Dry Run", "Select and quantize an image first.")
            return
        self._save_config_from_ui()
        stats = self.traversal_gen.dry_run(self.action_sequence)
        self.lbl_dry_run.configure(
            text=(
                f"Dry Run: {stats['total_pixels']} px · "
                f"{stats['color_changes']} colour changes · "
                f"{stats['total_clicks']} clicks · "
                f"~{stats['estimated_time_str']}"
            )
        )
        self.log(
            f"Dry run complete: {stats['total_pixels']} pixels, "
            f"{stats['total_clicks']} clicks, ~{stats['estimated_time_str']}",
            level="OK",
        )
        messagebox.showinfo(
            "Dry Run Results",
            (
                f"Pixels: {stats['total_pixels']}\n"
                f"Unique colours: {stats['unique_colors']}\n"
                f"Colour changes: {stats['color_changes']}\n"
                f"Draw clicks: {stats['draw_clicks']}\n"
                f"Colour-picker clicks: {stats['color_clicks']}\n"
                f"Total clicks: {stats['total_clicks']}\n"
                f"Estimated time: {stats['estimated_time_str']}\n"
                f"Brush mode: {stats['brush_mode']} (size {stats['brush_size']})"
            ),
        )

    # ---- Transport ----------------------------------------------------
    def toggle_start_pause(self) -> None:
        if not self.action_sequence:
            messagebox.showwarning(
                "No Actions", "Press Quantize (F6) before starting automation."
            )
            return
        is_paused = self.engine.toggle_pause()
        if is_paused:
            self.btn_start.configure(text="▶ Resume (F2)", fg_color=C["green"])
        else:
            self.btn_start.configure(text="⏸ Pause (F2)", fg_color=C["peach"])

    def stop_automation(self) -> None:
        self.engine.stop()
        self.btn_start.configure(text="▶ Start (F2)", fg_color=C["green"])
        self._check_resume_availability()

    def reset_automation(self) -> None:
        self.engine.reset()
        self.btn_start.configure(text="▶ Start (F2)", fg_color=C["green"])
        self._check_resume_availability()

    def resume_from_checkpoint(self) -> None:
        if not self.action_sequence:
            state = self.checkpoint_mgr.load()
            img = (state or {}).get("image_path")
            if img and os.path.exists(img):
                self.selected_image_path = img
                self.lbl_selected_file.configure(text=f"Selected Image: {img}")
                self._refresh_original_preview()
                self.log("Re-quantizing image to resume checkpoint…")
                # Quantize then resume
                self._save_config_from_ui()

                def _worker() -> None:
                    try:
                        draw_region = self.config_mgr.get(
                            "draw_region", [100, 100, 500, 500]
                        )
                        if state and state.get("draw_region"):
                            draw_region = state["draw_region"]
                        quant_img, label_map, palette = self.processor.process_image(
                            img, draw_region=draw_region
                        )
                        actions = self.traversal_gen.generate_action_sequence(
                            label_map, palette, draw_region
                        )
                        idx = int((state or {}).get("current_pixel_index", 0))

                        def _apply() -> None:
                            self._on_quantize_finished(
                                quant_img, label_map, palette, actions
                            )
                            self.engine.set_actions(
                                actions, image_path=img, resume_index=idx
                            )
                            self.log(
                                f"Checkpoint restored at pixel {idx}/{len(actions)}",
                                level="OK",
                            )
                            self.toggle_start_pause()

                        self.after(0, _apply)
                    except Exception as exc:  # noqa: BLE001
                        self.after(
                            0,
                            lambda: self.log(
                                f"Resume failed: {exc}", level="ERROR"
                            ),
                        )

                threading.Thread(target=_worker, daemon=True).start()
                return
            messagebox.showwarning(
                "Resume",
                "No action sequence loaded and checkpoint image is unavailable.",
            )
            return

        state = self.engine.resume_from_checkpoint()
        if state is None:
            messagebox.showinfo("Resume", "No incomplete checkpoint found.")
            return
        self.toggle_start_pause()

    def _check_resume_availability(self) -> None:
        if self.checkpoint_mgr.has_checkpoint():
            summary = self.checkpoint_mgr.summary()
            self.lbl_checkpoint.configure(text=summary)
            self.btn_resume_ckpt.configure(state="normal")
            self.log(f"Incomplete session detected – {summary}", level="WARN")
        else:
            self.lbl_checkpoint.configure(text="Checkpoint: none")
            self.btn_resume_ckpt.configure(state="disabled")

    # ---- Progress / status --------------------------------------------
    def _on_progress_update(self, current: int, total: int, elapsed: float = 0.0) -> None:
        pct = (current / total) if total > 0 else 0.0
        eta = self.engine.eta_seconds()
        self.after(0, lambda: self._update_progress_ui(current, total, pct, elapsed, eta))

    def _update_progress_ui(
        self,
        current: int,
        total: int,
        pct: float,
        elapsed: float,
        eta: Optional[float],
    ) -> None:
        self.progress_bar.set(pct)
        self.lbl_progress.configure(
            text=f"Pixels Drawn: {current} / {total} ({pct * 100:.1f}%)"
        )
        self.lbl_time_elapsed.configure(text=f"Elapsed: {self._fmt_time(elapsed)}")
        if eta is None:
            self.lbl_time_eta.configure(text="ETA: —")
        else:
            self.lbl_time_eta.configure(text=f"ETA: {self._fmt_time(eta)}")

    def _start_stats_ticker(self) -> None:
        def _tick() -> None:
            if self.engine.is_running and not self.engine.is_paused:
                elapsed = self.engine.elapsed_seconds()
                eta = self.engine.eta_seconds()
                self.lbl_time_elapsed.configure(
                    text=f"Elapsed: {self._fmt_time(elapsed)}"
                )
                if eta is not None:
                    self.lbl_time_eta.configure(text=f"ETA: {self._fmt_time(eta)}")
            self._stats_job = self.after(500, _tick)

        self._stats_job = self.after(500, _tick)

    def _on_status_change(self, status_str: str) -> None:
        colors = {
            "READY": C["green"],
            "Drawing...": C["yellow"],
            "Paused": C["peach"],
            "Stopped": C["red"],
            "Finished": C["green"],
            "Error": C["red"],
            "Reset": C["blue"],
        }
        c = colors.get(status_str, C["blue"])
        self.after(0, lambda: self._set_status_badge(status_str.upper(), c))
        if status_str in ("Stopped", "Paused", "Finished", "Error"):
            self.after(0, self._check_resume_availability)

    def _set_status_badge(self, text: str, color: str) -> None:
        self.status_badge.configure(text=f"STATUS: {text}", text_color=color)

    def _on_engine_error(self, message: str) -> None:
        self.after(
            0,
            lambda: messagebox.showerror(
                "Automation Error",
                f"Drawing paused due to an error:\n\n{message}\n\n"
                "A checkpoint was saved – you can resume after fixing the issue.",
            ),
        )
        self.after(
            0,
            lambda: self.btn_start.configure(text="▶ Resume (F2)", fg_color=C["green"]),
        )

    def _on_engine_finished(self) -> None:
        self.after(
            0,
            lambda: self.btn_start.configure(text="▶ Start (F2)", fg_color=C["green"]),
        )
        self.after(0, self._check_resume_availability)

    # ---- Settings sliders ---------------------------------------------
    def _on_k_slider_change(self, val: float) -> None:
        val_int = int(val)
        self.ent_k.delete(0, tk.END)
        self.ent_k.insert(0, str(val_int))
        self.config_mgr.config["k_clusters"] = val_int
        self._schedule_live_preview()

    def _on_k_entry_change(self) -> None:
        try:
            val_int = max(2, min(256, int(self.ent_k.get())))
            self.spin_k.set(val_int)
            self.config_mgr.config["k_clusters"] = val_int
            self._schedule_live_preview()
        except ValueError:
            pass

    def _on_delay_slider_change(self, val: float) -> None:
        self.ent_delay.delete(0, tk.END)
        self.ent_delay.insert(0, f"{val:.4f}")
        self.config_mgr.config["interval"] = float(val)

    def _on_delay_entry_change(self) -> None:
        try:
            val = max(0.0, min(1.0, float(self.ent_delay.get())))
            self.spin_delay.set(min(val, 0.05))
            self.config_mgr.config["interval"] = val
        except ValueError:
            pass

    def _on_brush_slider_change(self, val: float) -> None:
        val_int = int(val)
        self.ent_brush.delete(0, tk.END)
        self.ent_brush.insert(0, str(val_int))
        self.config_mgr.config["brush_size"] = val_int

    def _on_brush_entry_change(self) -> None:
        try:
            val_int = max(1, min(64, int(self.ent_brush.get())))
            self.spin_brush.set(min(val_int, 20))
            self.config_mgr.config["brush_size"] = val_int
        except ValueError:
            pass

    def _on_tol_slider_change(self, val: float) -> None:
        self.ent_tol.delete(0, tk.END)
        self.ent_tol.insert(0, f"{val:.1f}")
        self.config_mgr.config["color_tolerance"] = float(val)
        self._schedule_live_preview()

    def _on_tol_entry_change(self) -> None:
        try:
            val = max(0.0, min(100.0, float(self.ent_tol.get())))
            self.spin_tol.set(val)
            self.config_mgr.config["color_tolerance"] = val
            self._schedule_live_preview()
        except ValueError:
            pass

    def _on_theme_change(self, mode: str) -> None:
        ctk.set_appearance_mode(mode)
        self.config_mgr.set("theme", mode)
        self.log(f"Theme set to {mode}")

    def _schedule_live_preview(self) -> None:
        """Debounced re-quantize when K or tolerance changes."""
        if self._preview_job is not None:
            try:
                self.after_cancel(self._preview_job)
            except Exception:  # noqa: BLE001
                pass
        if not self.selected_image_path:
            return
        self._preview_job = self.after(650, self._live_preview_quantize)

    def _live_preview_quantize(self) -> None:
        """Lightweight re-quantize for preview only (skips full action gen if huge)."""
        if not self.selected_image_path:
            return
        path = self.selected_image_path

        def _worker() -> None:
            try:
                # Snapshot config without forcing disk write on every slider tick
                draw_region = self.config_mgr.get("draw_region", [100, 100, 500, 500])
                quant_img, label_map, palette = self.processor.process_image(
                    path, draw_region=draw_region
                )
                # Only rebuild actions if under a safe size for interactivity
                h, w = label_map.shape
                actions = []
                if h * w <= 250_000:
                    actions = self.traversal_gen.generate_action_sequence(
                        label_map, palette, draw_region
                    )

                def _apply() -> None:
                    self.quantized_pil_img = quant_img
                    self.label_map = label_map
                    self.rgb_palette = palette
                    if actions:
                        self.action_sequence = actions
                        self.engine.set_actions(actions, image_path=path)
                        self.lbl_action_info.configure(
                            text=(
                                f"Quantized Data: {len(palette)} Colors | "
                                f"{len(actions)} Total Pixels | Live preview"
                            )
                        )
                    else:
                        self.lbl_action_info.configure(
                            text=(
                                f"Quantized Data: {len(palette)} Colors | "
                                f"{h * w} px (press F6 to build actions)"
                            )
                        )
                    if self.config_mgr.get("quantized_preview", True):
                        preview = quant_img.copy()
                        preview.thumbnail((280, 200), Image.Resampling.LANCZOS)
                        ctk_img = ctk.CTkImage(
                            light_image=preview, dark_image=preview, size=preview.size
                        )
                        self.lbl_preview_quant.configure(image=ctk_img, text="")
                    self.before_after.set_images(
                        self.original_pil_img, self.quantized_pil_img
                    )
                    if hasattr(self, "palette_bar"):
                        try:
                            self.palette_bar.set_palette(palette)
                        except Exception:  # noqa: BLE001
                            pass

                self.after(0, _apply)
            except Exception as exc:  # noqa: BLE001
                logger.debug("Live preview failed: %s", exc)

        threading.Thread(target=_worker, daemon=True).start()

    # ---- Config save --------------------------------------------------
    def _save_config_from_ui(self) -> None:
        def _int(widget: ctk.CTkEntry, default: int) -> int:
            try:
                return int(widget.get())
            except ValueError:
                return default

        def _float(widget: ctk.CTkEntry, default: float) -> float:
            try:
                return float(widget.get())
            except ValueError:
                return default

        try:
            k_clusters = max(2, min(256, _int(self.ent_k, 10)))
            interval = max(0.0, _float(self.ent_delay, 0.0055))
            brush = max(1, min(64, _int(self.ent_brush, 1)))
            tol = max(0.0, min(100.0, _float(self.ent_tol, 0.0)))
            kmeans_iters = _int(self.ent_kmeans_iters, 100)
            bil_d = _int(self.ent_bil_d, 9)
            bil_sc = _float(self.ent_bil_sc, 75.0)
            bil_ss = _float(self.ent_bil_ss, 75.0)
            min_pix = max(1, _int(self.ent_min_pixels, 5))
            ckpt = max(10, _int(self.ent_ckpt_interval, 500))
            esr_scale = int(self.combo_esrgan_scale.get())
        except Exception:  # noqa: BLE001
            k_clusters, interval, brush, tol = 10, 0.0055, 1, 0.0
            kmeans_iters, bil_d, bil_sc, bil_ss = 100, 9, 75.0, 75.0
            min_pix, ckpt, esr_scale = 5, 500, 2

        self.config_mgr.update(
            {
                "k_clusters": k_clusters,
                "interval": interval,
                "brush_size": brush,
                "brush_mode": self.combo_brush_mode.get(),
                "color_tolerance": tol,
                "theme": self.combo_theme.get(),
                "quantized_preview": bool(self.chk_preview.get()),
                "enhancer_enabled": bool(self.chk_enhancer.get()),
                "realesrgan_path": self.ent_esrgan_path.get(),
                "enhancer_custom_scale": esr_scale,
                "quantization_color_space": self.combo_colorspace.get(),
                "quantization_method": self.combo_method.get(),
                "kmeans_iterations": kmeans_iters,
                "stray_pixel_removal_enabled": bool(self.chk_bilateral.get()),
                "bilateral_filter_d": bil_d,
                "bilateral_filter_sigma_color": bil_sc,
                "bilateral_filter_sigma_space": bil_ss,
                "smart_crop_enabled": bool(self.chk_smart_crop.get()),
                "layer_sort_strategy": self.combo_sort.get(),
                "dfs_module_choice": self.combo_dfs.get(),
                "draw_order": self.combo_draw_order.get(),
                "neighbor_directionality": self.combo_dirs.get(),
                "custom_neighbor_order": self.ent_neighbor_order.get(),
                "smart_merge_enabled": bool(self.chk_smart_merge.get()),
                "smart_merge_min_pixels": min_pix,
                "min_region_size": min_pix,
                "checkpoint_interval": ckpt,
                "low_priority_mode": bool(self.chk_low_pri.get()),
                "palette_rotation_direction_calib": self.combo_rotation.get(),
                "language": self.combo_lang.get(),
            }
        )

    def _show_lint_warnings(self) -> None:
        warnings = self.config_mgr.lint_warnings or self.config_mgr.validate()
        if not warnings:
            return
        for w in warnings:
            self.log(f"Config linter: {w}", level="WARN")
        # Non-blocking summary
        self.after(
            400,
            lambda: messagebox.showwarning(
                "Config Validation",
                "Some configuration values look unusual:\n\n• "
                + "\n• ".join(warnings[:8])
                + ("\n…" if len(warnings) > 8 else ""),
            ),
        )

    # ---- Logging ------------------------------------------------------
    def log(self, msg: str, level: str = "INFO") -> None:
        self.after(0, lambda: self._append_log(msg, level))

    def _append_log(self, msg: str, level: str = "INFO") -> None:
        tag = level if level in ("INFO", "WARN", "ERROR", "OK") else "INFO"
        ts = time.strftime("%H:%M:%S")
        self.txt_console.insert(tk.END, f"[{ts}] ", "INFO")
        self.txt_console.insert(tk.END, f"{level:5} ", tag)
        self.txt_console.insert(tk.END, f"{msg}\n", tag)
        self.txt_console.see(tk.END)
        # Mirror to Python logger
        if level == "ERROR":
            logger.error(msg)
        elif level == "WARN":
            logger.warning(msg)
        else:
            logger.info(msg)

    @staticmethod
    def _fmt_time(seconds: float) -> str:
        if seconds < 0 or seconds != seconds:  # NaN
            return "—"
        secs = int(round(seconds))
        h, rem = divmod(secs, 3600)
        m, s = divmod(rem, 60)
        if h:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m}:{s:02d}"

    def on_closing(self) -> None:
        try:
            self._save_config_from_ui()
        except Exception:  # noqa: BLE001
            pass
        if self.engine.is_running:
            self.engine.stop()
        self.hotkey_mgr.unregister_hotkeys()
        if self._stats_job is not None:
            try:
                self.after_cancel(self._stats_job)
            except Exception:  # noqa: BLE001
                pass
        self.destroy()
