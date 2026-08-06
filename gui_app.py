import os
import sys
import logging
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageTk
import customtkinter as ctk

from config_manager import ConfigManager
from image_processor import ImageProcessor
from traversal_generator import TraversalGenerator
from color_calibrator import ColorCalibrator
from screen_overlays import AreaSelectorOverlay, CircleCalibratorOverlay, SliderCalibratorOverlay
from automation_engine import AutomationEngine
from hotkey_manager import HotkeyManager

logger = logging.getLogger(__name__)

# Configure CustomTkinter theme
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

class HexedrawerGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Hexedrawer V1.3+ Clone - Advanced Image Auto-Painter")
        self.geometry("1150x850")
        self.minsize(980, 720)

        # Core Modules
        self.config_mgr = ConfigManager("config.json")
        self.processor = ImageProcessor(self.config_mgr)
        self.traversal_gen = TraversalGenerator(self.config_mgr)
        self.calibrator = ColorCalibrator(self.config_mgr)
        self.engine = AutomationEngine(self.config_mgr, self.calibrator)

        # Engine Callbacks
        self.engine.on_progress_update = self._on_progress_update
        self.engine.on_status_change = self._on_status_change
        self.engine.on_log = self.log

        # State Variables
        self.selected_image_path = None
        self.original_pil_img = None
        self.quantized_pil_img = None
        self.label_map = None
        self.rgb_palette = None
        self.action_sequence = []

        # Setup GUI Elements
        self._build_gui()

        # Register Hotkeys
        self.hotkey_mgr = HotkeyManager({
            "F1": lambda: self.after(0, self.open_area_selector),
            "F2": lambda: self.after(0, self.toggle_start_pause),
            "F3": lambda: self.after(0, self.stop_automation),
            "F4": lambda: self.after(0, self.reset_automation),
            "F6": lambda: self.after(0, self.process_and_quantize)
        })
        self.hotkey_mgr.register_hotkeys()

        self.log("Hexedrawer V1.3+ initialized. All systems ready.")

    def _build_gui(self):
        # Top Banner
        top_frame = ctk.CTkFrame(self, fg_color="#1E1E2E", corner_radius=10)
        top_frame.pack(fill="x", padx=10, pady=(10, 5))

        title_lbl = ctk.CTkLabel(
            top_frame,
            text="⚡ HEXEDRAWER V1.3+ AUTOMATION SUITE",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color="#89B4FA"
        )
        title_lbl.pack(side="left", padx=15, pady=10)

        self.status_badge = ctk.CTkLabel(
            top_frame,
            text="STATUS: READY",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color="#313244",
            text_color="#A6E3A1",
            corner_radius=8,
            padx=12,
            pady=4
        )
        self.status_badge.pack(side="right", padx=15, pady=10)

        # Tabview
        self.tabview = ctk.CTkTabview(self, corner_radius=10)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=5)

        self.tab_main = self.tabview.add("🎨 Main")
        self.tab_finder = self.tabview.add("🖼️ Image Finder")
        self.tab_settings = self.tabview.add("⚙️ Settings")
        self.tab_config = self.tabview.add("🛠️ Config")
        self.tab_lang = self.tabview.add("🌐 Language")

        self._build_tab_main()
        self._build_tab_finder()
        self._build_tab_settings()
        self._build_tab_config()
        self._build_tab_lang()

        # Bottom Panel: Progress & Console
        self._build_bottom_panel()

    # ------------------ TAB BUILDERS ------------------

    def _build_tab_main(self):
        frame = ctk.CTkFrame(self.tab_main, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        # Control Buttons Grid
        btn_grid = ctk.CTkFrame(frame, fg_color="#181825", corner_radius=10)
        btn_grid.pack(fill="x", pady=10, padx=10)

        # Row 1: Image & Area & Quantize
        btn_select = ctk.CTkButton(
            btn_grid, text="📁 Select Image", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.select_image, fg_color="#313244", hover_color="#45475A", height=45
        )
        btn_select.grid(row=0, column=0, padx=10, pady=10, sticky="ew")

        btn_area = ctk.CTkButton(
            btn_grid, text="📐 Area (F1)", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.open_area_selector, fg_color="#89B4FA", hover_color="#B4BEFE", text_color="#11111B", height=45
        )
        btn_area.grid(row=0, column=1, padx=10, pady=10, sticky="ew")

        btn_quant = ctk.CTkButton(
            btn_grid, text="🔮 Quantize (F6)", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.process_and_quantize, fg_color="#FAB387", hover_color="#F9E2AF", text_color="#11111B", height=45
        )
        btn_quant.grid(row=0, column=2, padx=10, pady=10, sticky="ew")

        # Row 2: Start/Pause, Reset, Stop
        self.btn_start = ctk.CTkButton(
            btn_grid, text="▶ Start/Pause (F2)", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.toggle_start_pause, fg_color="#A6E3A1", hover_color="#94E2D5", text_color="#11111B", height=45
        )
        self.btn_start.grid(row=1, column=0, padx=10, pady=10, sticky="ew")

        btn_reset = ctk.CTkButton(
            btn_grid, text="🔄 Reset (F4)", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.reset_automation, fg_color="#F9E2AF", hover_color="#F5E0DC", text_color="#11111B", height=45
        )
        btn_reset.grid(row=1, column=1, padx=10, pady=10, sticky="ew")

        btn_stop = ctk.CTkButton(
            btn_grid, text="⏹ Stop/Exit (F3)", font=ctk.CTkFont(size=14, weight="bold"),
            command=self.stop_automation, fg_color="#F38BA8", hover_color="#EBA0AC", text_color="#11111B", height=45
        )
        btn_stop.grid(row=1, column=2, padx=10, pady=10, sticky="ew")

        btn_grid.grid_columnconfigure((0, 1, 2), weight=1)

        # Summary Info Cards
        info_frame = ctk.CTkFrame(frame, fg_color="#1E1E2E", corner_radius=10)
        info_frame.pack(fill="both", expand=True, pady=10, padx=10)

        self.lbl_selected_file = ctk.CTkLabel(
            info_frame, text="Selected Image: None", font=ctk.CTkFont(size=13), anchor="w"
        )
        self.lbl_selected_file.pack(fill="x", padx=15, pady=8)

        region = self.config_mgr.get("draw_region", [100, 100, 500, 500])
        self.lbl_region_info = ctk.CTkLabel(
            info_frame, text=f"Draw Region (F1): X={region[0]}, Y={region[1]}, W={region[2]}, H={region[3]}",
            font=ctk.CTkFont(size=13), anchor="w"
        )
        self.lbl_region_info.pack(fill="x", padx=15, pady=8)

        self.lbl_action_info = ctk.CTkLabel(
            info_frame, text="Quantized Data: Ready to quantize image (Press F6)",
            font=ctk.CTkFont(size=13), anchor="w"
        )
        self.lbl_action_info.pack(fill="x", padx=15, pady=8)

    def _build_tab_finder(self):
        frame = ctk.CTkFrame(self.tab_finder, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        prev_container = ctk.CTkFrame(frame, fg_color="#181825", corner_radius=10)
        prev_container.pack(fill="both", expand=True, padx=10, pady=10)
        prev_container.grid_columnconfigure((0, 1), weight=1)
        prev_container.grid_rowconfigure(0, weight=1)

        box_orig = ctk.CTkFrame(prev_container, fg_color="#1E1E2E", corner_radius=10)
        box_orig.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")

        lbl_t1 = ctk.CTkLabel(box_orig, text="Original Image Preview", font=ctk.CTkFont(size=14, weight="bold"))
        lbl_t1.pack(pady=5)

        self.lbl_preview_orig = ctk.CTkLabel(box_orig, text="No Image Loaded", fg_color="#313244", corner_radius=8)
        self.lbl_preview_orig.pack(fill="both", expand=True, padx=10, pady=10)

        box_quant = ctk.CTkFrame(prev_container, fg_color="#1E1E2E", corner_radius=10)
        box_quant.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")

        lbl_t2 = ctk.CTkLabel(box_quant, text="Quantized Palette Preview", font=ctk.CTkFont(size=14, weight="bold"))
        lbl_t2.pack(pady=5)

        self.lbl_preview_quant = ctk.CTkLabel(box_quant, text="Not Quantized Yet", fg_color="#313244", corner_radius=8)
        self.lbl_preview_quant.pack(fill="both", expand=True, padx=10, pady=10)

    def _build_tab_settings(self):
        frame = ctk.CTkFrame(self.tab_settings, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=20)

        box = ctk.CTkFrame(frame, fg_color="#181825", corner_radius=10)
        box.pack(fill="both", expand=True, padx=10, pady=10)

        # K Clusters Spinbox / Slider
        row1 = ctk.CTkFrame(box, fg_color="transparent")
        row1.pack(fill="x", padx=20, pady=15)
        ctk.CTkLabel(row1, text="K Clusters (2 to 256):", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        self.ent_k = ctk.CTkEntry(row1, width=60, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_k.insert(0, str(self.config_mgr.get("k_clusters", 10)))
        self.ent_k.pack(side="right", padx=(10, 0))

        self.spin_k = ctk.CTkSlider(
            row1, from_=2, to=256, number_of_steps=254, command=self._on_k_slider_change
        )
        self.spin_k.set(self.config_mgr.get("k_clusters", 10))
        self.spin_k.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_k.bind("<Return>", lambda e: self._on_k_entry_change())

        # Draw Delay Spinbox / Slider
        row2 = ctk.CTkFrame(box, fg_color="transparent")
        row2.pack(fill="x", padx=20, pady=15)
        ctk.CTkLabel(row2, text="Draw Delay (seconds):", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        self.ent_delay = ctk.CTkEntry(row2, width=80, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_delay.insert(0, f"{self.config_mgr.get('interval', 0.0055):.4f}")
        self.ent_delay.pack(side="right", padx=(10, 0))

        self.spin_delay = ctk.CTkSlider(
            row2, from_=0.000, to=0.050, number_of_steps=500, command=self._on_delay_slider_change
        )
        self.spin_delay.set(self.config_mgr.get("interval", 0.0055))
        self.spin_delay.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_delay.bind("<Return>", lambda e: self._on_delay_entry_change())

        # Brush Size Spinbox / Slider
        row3 = ctk.CTkFrame(box, fg_color="transparent")
        row3.pack(fill="x", padx=20, pady=15)
        ctk.CTkLabel(row3, text="Brush Size (1 to 20 px):", font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        self.ent_brush = ctk.CTkEntry(row3, width=60, font=ctk.CTkFont(size=14, weight="bold"))
        self.ent_brush.insert(0, str(self.config_mgr.get("brush_size", 1)))
        self.ent_brush.pack(side="right", padx=(10, 0))

        self.spin_brush = ctk.CTkSlider(
            row3, from_=1, to=20, number_of_steps=19, command=self._on_brush_slider_change
        )
        self.spin_brush.set(self.config_mgr.get("brush_size", 1))
        self.spin_brush.pack(side="right", fill="x", expand=True, padx=15)
        self.ent_brush.bind("<Return>", lambda e: self._on_brush_entry_change())

    def _build_tab_config(self):
        scroll = ctk.CTkScrollableFrame(self.tab_config, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=10, pady=10)

        # 1. Preview & Enhancer Section
        sec1 = ctk.CTkFrame(scroll, fg_color="#181825", corner_radius=10)
        sec1.pack(fill="x", pady=10, padx=10)

        ctk.CTkLabel(sec1, text="🖼️ Enhancement & Preview Settings", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=10)

        self.chk_preview = ctk.CTkCheckBox(
            sec1, text="Enable Quantized Preview", command=self._save_config_from_ui
        )
        if self.config_mgr.get("quantized_preview", True):
            self.chk_preview.select()
        self.chk_preview.pack(anchor="w", padx=20, pady=5)

        self.chk_enhancer = ctk.CTkCheckBox(
            sec1, text="Enable Real-ESRGAN Image Enhancer", command=self._save_config_from_ui
        )
        if self.config_mgr.get("enhancer_enabled", False):
            self.chk_enhancer.select()
        self.chk_enhancer.pack(anchor="w", padx=20, pady=5)

        row_esr = ctk.CTkFrame(sec1, fg_color="transparent")
        row_esr.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(row_esr, text="Real-ESRGAN Path:").pack(side="left")
        self.ent_esrgan_path = ctk.CTkEntry(row_esr, width=280)
        self.ent_esrgan_path.insert(0, self.config_mgr.get("realesrgan_path", "./realesrgan-ncnn-vulkan.exe"))
        self.ent_esrgan_path.pack(side="left", padx=10)

        ctk.CTkLabel(row_esr, text="Scale:").pack(side="left", padx=(10, 5))
        self.combo_esrgan_scale = ctk.CTkOptionMenu(
            row_esr, values=["2", "3", "4"], width=70, command=lambda v: self._save_config_from_ui()
        )
        self.combo_esrgan_scale.set(str(self.config_mgr.get("enhancer_custom_scale", 2)))
        self.combo_esrgan_scale.pack(side="left")

        # 2. Color Space & Quantization Section
        sec2 = ctk.CTkFrame(scroll, fg_color="#181825", corner_radius=10)
        sec2.pack(fill="x", pady=10, padx=10)

        ctk.CTkLabel(sec2, text="🎨 Color Space & Clustering Pipeline", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=10)

        r_cs = ctk.CTkFrame(sec2, fg_color="transparent")
        r_cs.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_cs, text="Quantization Color Space:").pack(side="left")
        self.combo_colorspace = ctk.CTkOptionMenu(
            r_cs, values=["sRGB", "Oklab", "CIELAB"], command=lambda v: self._save_config_from_ui()
        )
        self.combo_colorspace.set(self.config_mgr.get("quantization_color_space", "sRGB"))
        self.combo_colorspace.pack(side="left", padx=15)

        ctk.CTkLabel(r_cs, text="Method:").pack(side="left", padx=(15, 5))
        self.combo_method = ctk.CTkOptionMenu(
            r_cs, values=["very_fast", "kmeans++", "classic"], command=lambda v: self._save_config_from_ui()
        )
        self.combo_method.set(self.config_mgr.get("quantization_method", "very_fast"))
        self.combo_method.pack(side="left", padx=10)

        ctk.CTkLabel(r_cs, text="K-Means Iters:").pack(side="left", padx=(15, 5))
        self.ent_kmeans_iters = ctk.CTkEntry(r_cs, width=70)
        self.ent_kmeans_iters.insert(0, str(self.config_mgr.get("kmeans_iterations", 100)))
        self.ent_kmeans_iters.pack(side="left")

        # Bilateral filter row
        r_bil = ctk.CTkFrame(sec2, fg_color="transparent")
        r_bil.pack(fill="x", padx=20, pady=5)

        self.chk_bilateral = ctk.CTkCheckBox(
            r_bil, text="Stray-Pixel Removal (Bilateral Filter)", command=self._save_config_from_ui
        )
        if self.config_mgr.get("stray_pixel_removal_enabled", False):
            self.chk_bilateral.select()
        self.chk_bilateral.pack(side="left")

        ctk.CTkLabel(r_bil, text="d:").pack(side="left", padx=(15, 2))
        self.ent_bil_d = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_d.insert(0, str(self.config_mgr.get("bilateral_filter_d", 9)))
        self.ent_bil_d.pack(side="left")

        ctk.CTkLabel(r_bil, text="sigmaColor:").pack(side="left", padx=(10, 2))
        self.ent_bil_sc = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_sc.insert(0, str(self.config_mgr.get("bilateral_filter_sigma_color", 75)))
        self.ent_bil_sc.pack(side="left")

        ctk.CTkLabel(r_bil, text="sigmaSpace:").pack(side="left", padx=(10, 2))
        self.ent_bil_ss = ctk.CTkEntry(r_bil, width=50)
        self.ent_bil_ss.insert(0, str(self.config_mgr.get("bilateral_filter_sigma_space", 75)))
        self.ent_bil_ss.pack(side="left")

        # 3. Drawing Order & Traversal Section
        sec3 = ctk.CTkFrame(scroll, fg_color="#181825", corner_radius=10)
        sec3.pack(fill="x", pady=10, padx=10)

        ctk.CTkLabel(sec3, text="🧭 Drawing Order & DFS Neighbor Traversal", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=10)

        r_dt = ctk.CTkFrame(sec3, fg_color="transparent")
        r_dt.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_dt, text="Layer Sort Strategy:").pack(side="left")
        self.combo_sort = ctk.CTkOptionMenu(
            r_dt, values=["largest_to_smallest", "smallest_to_largest", "bright_to_dark", "dark_to_bright"],
            command=lambda v: self._save_config_from_ui()
        )
        self.combo_sort.set(self.config_mgr.get("layer_sort_strategy", "largest_to_smallest"))
        self.combo_sort.pack(side="left", padx=15)

        ctk.CTkLabel(r_dt, text="DFS Module:").pack(side="left", padx=(20, 5))
        self.combo_dfs = ctk.CTkOptionMenu(
            r_dt, values=["old", "new"], command=lambda v: self._save_config_from_ui()
        )
        self.combo_dfs.set(self.config_mgr.get("dfs_module_choice", "old"))
        self.combo_dfs.pack(side="left")

        r_neighbor = ctk.CTkFrame(sec3, fg_color="transparent")
        r_neighbor.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(r_neighbor, text="Directionality:").pack(side="left")
        self.combo_dirs = ctk.CTkOptionMenu(
            r_neighbor, values=["8-Directional", "4-Directional"], command=lambda v: self._save_config_from_ui()
        )
        self.combo_dirs.set(self.config_mgr.get("neighbor_directionality", "8-Directional"))
        self.combo_dirs.pack(side="left", padx=15)

        ctk.CTkLabel(r_neighbor, text="Neighbor Order:").pack(side="left", padx=(20, 5))
        self.ent_neighbor_order = ctk.CTkEntry(r_neighbor, width=120)
        self.ent_neighbor_order.insert(0, str(self.config_mgr.get("custom_neighbor_order", "12345678")))
        self.ent_neighbor_order.pack(side="left")

        # Smart merge row
        r_sm = ctk.CTkFrame(sec3, fg_color="transparent")
        r_sm.pack(fill="x", padx=20, pady=5)
        self.chk_smart_merge = ctk.CTkCheckBox(
            r_sm, text="Smart Merge Small Clusters", command=self._save_config_from_ui
        )
        if self.config_mgr.get("smart_merge_enabled", False):
            self.chk_smart_merge.select()
        self.chk_smart_merge.pack(side="left")

        ctk.CTkLabel(r_sm, text="Min Pixels:").pack(side="left", padx=(15, 5))
        self.ent_min_pixels = ctk.CTkEntry(r_sm, width=60)
        self.ent_min_pixels.insert(0, str(self.config_mgr.get("smart_merge_min_pixels", 5)))
        self.ent_min_pixels.pack(side="left")

        # 4. Calibration Section
        sec4 = ctk.CTkFrame(scroll, fg_color="#181825", corner_radius=10)
        sec4.pack(fill="x", pady=10, padx=10)

        ctk.CTkLabel(sec4, text="🎯 Color Picker Calibration Tools", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=10)

        r_cal_btns = ctk.CTkFrame(sec4, fg_color="transparent")
        r_cal_btns.pack(fill="x", padx=20, pady=5)

        btn_cal_wheel = ctk.CTkButton(
            r_cal_btns, text="🎯 Calibrate Color Circle", command=self.open_circle_calibrator,
            fg_color="#89B4FA", text_color="#11111B", font=ctk.CTkFont(weight="bold")
        )
        btn_cal_wheel.pack(side="left", padx=10)

        btn_cal_slider = ctk.CTkButton(
            r_cal_btns, text="📏 Calibrate Brightness Slider", command=self.open_slider_calibrator,
            fg_color="#FAB387", text_color="#11111B", font=ctk.CTkFont(weight="bold")
        )
        btn_cal_slider.pack(side="left", padx=10)

        ctk.CTkLabel(r_cal_btns, text="Palette Rotation:").pack(side="left", padx=(20, 5))
        self.combo_rotation = ctk.CTkOptionMenu(
            r_cal_btns, values=["ccw", "cw"], width=80, command=lambda v: self._save_config_from_ui()
        )
        self.combo_rotation.set(self.config_mgr.get("palette_rotation_direction_calib", "ccw"))
        self.combo_rotation.pack(side="left")

        self.lbl_calib_status = ctk.CTkLabel(
            sec4, text=f"Circle: {self.config_mgr.get('circle_params_calib')} | Slider: {self.config_mgr.get('slider_params_calib')}",
            font=ctk.CTkFont(size=12), text_color="#A6ADC8"
        )
        self.lbl_calib_status.pack(anchor="w", padx=20, pady=5)

        # Save Button
        btn_save_cfg = ctk.CTkButton(
            scroll, text="💾 Save Configuration", command=self._save_config_from_ui,
            fg_color="#A6E3A1", text_color="#11111B", font=ctk.CTkFont(size=14, weight="bold"), height=40
        )
        btn_save_cfg.pack(fill="x", padx=20, pady=15)

    def _build_tab_lang(self):
        frame = ctk.CTkFrame(self.tab_lang, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=20, pady=20)

        box = ctk.CTkFrame(frame, fg_color="#181825", corner_radius=10)
        box.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(box, text="🌐 Application Interface Language", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=15, pady=15)

        r = ctk.CTkFrame(box, fg_color="transparent")
        r.pack(fill="x", padx=20, pady=10)
        ctk.CTkLabel(r, text="Language:").pack(side="left")
        self.combo_lang = ctk.CTkOptionMenu(
            r, values=["English", "Español", "Français", "Deutsch", "中文"],
            command=lambda v: self.config_mgr.set("language", v)
        )
        self.combo_lang.set(self.config_mgr.get("language", "English"))
        self.combo_lang.pack(side="left", padx=15)

    def _build_bottom_panel(self):
        bottom = ctk.CTkFrame(self, fg_color="#181825", corner_radius=10)
        bottom.pack(fill="x", padx=10, pady=(5, 10))

        # Progress Bar & Counter Row
        prog_row = ctk.CTkFrame(bottom, fg_color="transparent")
        prog_row.pack(fill="x", padx=15, pady=(10, 5))

        self.progress_bar = ctk.CTkProgressBar(prog_row, height=14, corner_radius=7)
        self.progress_bar.set(0.0)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 15))

        self.lbl_progress = ctk.CTkLabel(
            prog_row, text="Pixels Drawn: 0 / 0 (0%)", font=ctk.CTkFont(size=13, weight="bold"), text_color="#89B4FA"
        )
        self.lbl_progress.pack(side="right")

        # Scrollable Console Log
        console_frame = ctk.CTkFrame(bottom, fg_color="#11111B", corner_radius=8)
        console_frame.pack(fill="x", padx=15, pady=(5, 10))

        self.txt_console = tk.Text(
            console_frame, height=5, bg="#11111B", fg="#CDD6F4", insertbackground="white",
            font=("Consolas", 10), relief="flat", highlightthickness=0
        )
        self.txt_console.pack(fill="both", expand=True, padx=5, pady=5)

    # ------------------ EVENT HANDLERS & ACTIONS ------------------

    def select_image(self):
        path = filedialog.askopenfilename(
            title="Select Image for Hexedrawer",
            filetypes=[("Image Files", "*.png;*.jpg;*.jpeg;*.bmp;*.webp"), ("All Files", "*.*")]
        )
        if path:
            self.selected_image_path = path
            self.lbl_selected_file.configure(text=f"Selected Image: {path}")
            self.log(f"Selected image: {path}")

            try:
                img = Image.open(path)
                self.original_pil_img = img
                img.thumbnail((400, 400))
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
                self.lbl_preview_orig.configure(image=ctk_img, text="")
            except Exception as e:
                self.log(f"Error rendering image preview: {e}")

    def open_area_selector(self):
        self.log("Opening Area Selector Overlay (F1)... Click & Drag to select Draw Region.")
        AreaSelectorOverlay(self, self._on_area_selected)

    def _on_area_selected(self, region):
        self.config_mgr.set("draw_region", region)
        self.lbl_region_info.configure(
            text=f"Draw Region (F1): X={region[0]}, Y={region[1]}, W={region[2]}, H={region[3]}"
        )
        self.log(f"Updated Draw Region: {region}")

    def open_circle_calibrator(self):
        self.log("Opening Color Circle Calibrator... Step 1: Click Center.")
        CircleCalibratorOverlay(self, self._on_circle_calibrated)

    def _on_circle_calibrated(self, center_pt, perimeter_pt):
        circle_params = self.calibrator.calibrate_circle(center_pt, perimeter_pt)
        self.lbl_calib_status.configure(
            text=f"Circle: {circle_params} | Slider: {self.config_mgr.get('slider_params_calib')}"
        )
        self.log(f"Color Circle Calibrated: {circle_params}")

    def open_slider_calibrator(self):
        self.log("Opening Brightness Slider Calibrator... Step 1: Click 0% Endpoint.")
        SliderCalibratorOverlay(self, self._on_slider_calibrated)

    def _on_slider_calibrated(self, start_pt, end_pt):
        slider_params = self.calibrator.calibrate_slider(start_pt, end_pt)
        self.lbl_calib_status.configure(
            text=f"Circle: {self.config_mgr.get('circle_params_calib')} | Slider: {slider_params}"
        )
        self.log(f"Brightness Slider Calibrated: {slider_params}")

    def process_and_quantize(self):
        if not self.selected_image_path:
            messagebox.showwarning("No Image", "Please select an image first!")
            return

        self.log("Processing and quantizing image...")
        self._save_config_from_ui()

        def _worker():
            try:
                draw_region = self.config_mgr.get("draw_region", [100, 100, 500, 500])
                quant_img, label_map, palette = self.processor.process_image(
                    self.selected_image_path, draw_region=draw_region
                )

                actions = self.traversal_gen.generate_action_sequence(
                    label_map, palette, draw_region
                )

                self.after(0, lambda: self._on_quantize_finished(quant_img, label_map, palette, actions))
            except Exception as e:
                logger.error(f"Quantization failed: {e}", exc_info=True)
                self.after(0, lambda: self.log(f"Quantization Error: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_quantize_finished(self, quant_img, label_map, palette, actions):
        self.quantized_pil_img = quant_img
        self.label_map = label_map
        self.rgb_palette = palette
        self.action_sequence = actions

        self.engine.set_actions(actions)

        if self.config_mgr.get("quantized_preview", True):
            preview_img = quant_img.copy()
            preview_img.thumbnail((400, 400))
            ctk_img = ctk.CTkImage(light_image=preview_img, dark_image=preview_img, size=preview_img.size)
            self.lbl_preview_quant.configure(image=ctk_img, text="")

        self.lbl_action_info.configure(
            text=f"Quantized Data: {len(palette)} Colors | {len(actions)} Total Pixels | Actions Generated"
        )
        self.log(f"Quantization finished! {len(palette)} colors, {len(actions)} actions prepared.")

    def toggle_start_pause(self):
        if not self.action_sequence:
            messagebox.showwarning("No Actions", "Please press Quantize (F6) before starting automation.")
            return

        is_paused = self.engine.toggle_pause()
        if is_paused:
            self.btn_start.configure(text="▶ Resume (F2)", fg_color="#A6E3A1")
        else:
            self.btn_start.configure(text="⏸ Pause (F2)", fg_color="#FAB387")

    def stop_automation(self):
        self.engine.stop()
        self.btn_start.configure(text="▶ Start (F2)", fg_color="#A6E3A1")

    def reset_automation(self):
        self.engine.reset()
        self.btn_start.configure(text="▶ Start (F2)", fg_color="#A6E3A1")

    def _on_progress_update(self, current, total):
        pct = (current / total) if total > 0 else 0.0
        self.after(0, lambda: self._update_progress_ui(current, total, pct))

    def _update_progress_ui(self, current, total, pct):
        self.progress_bar.set(pct)
        self.lbl_progress.configure(text=f"Pixels Drawn: {current} / {total} ({pct * 100:.1f}%)")

    def _on_status_change(self, status_str):
        colors = {
            "READY": "#A6E3A1",
            "Drawing...": "#F9E2AF",
            "Paused": "#FAB387",
            "Stopped": "#F38BA8",
            "Finished": "#A6E3A1",
            "Error": "#F38BA8"
        }
        c = colors.get(status_str, "#89B4FA")
        self.after(0, lambda: self.status_badge.configure(text=f"STATUS: {status_str.upper()}", text_color=c))

    def _on_k_slider_change(self, val):
        val_int = int(val)
        self.ent_k.delete(0, tk.END)
        self.ent_k.insert(0, str(val_int))
        self.config_mgr.set("k_clusters", val_int)

    def _on_k_entry_change(self):
        try:
            val_int = int(self.ent_k.get())
            val_int = max(2, min(256, val_int))
            self.spin_k.set(val_int)
            self.config_mgr.set("k_clusters", val_int)
        except ValueError:
            pass

    def _on_delay_slider_change(self, val):
        self.ent_delay.delete(0, tk.END)
        self.ent_delay.insert(0, f"{val:.4f}")
        self.config_mgr.set("interval", val)

    def _on_delay_entry_change(self):
        try:
            val_flt = float(self.ent_delay.get())
            val_flt = max(0.0, min(0.05, val_flt))
            self.spin_delay.set(val_flt)
            self.config_mgr.set("interval", val_flt)
        except ValueError:
            pass

    def _on_brush_slider_change(self, val):
        val_int = int(val)
        self.ent_brush.delete(0, tk.END)
        self.ent_brush.insert(0, str(val_int))
        self.config_mgr.set("brush_size", val_int)

    def _on_brush_entry_change(self):
        try:
            val_int = int(self.ent_brush.get())
            val_int = max(1, min(20, val_int))
            self.spin_brush.set(val_int)
            self.config_mgr.set("brush_size", val_int)
        except ValueError:
            pass

    def _save_config_from_ui(self):
        try:
            kmeans_iters = int(self.ent_kmeans_iters.get())
            bil_d = int(self.ent_bil_d.get())
            bil_sc = float(self.ent_bil_sc.get())
            bil_ss = float(self.ent_bil_ss.get())
            min_pix = int(self.ent_min_pixels.get())
            esr_scale = int(self.combo_esrgan_scale.get())
        except ValueError:
            kmeans_iters, bil_d, bil_sc, bil_ss, min_pix, esr_scale = 100, 9, 75.0, 75.0, 5, 2

        self.config_mgr.update({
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
            "layer_sort_strategy": self.combo_sort.get(),
            "dfs_module_choice": self.combo_dfs.get(),
            "neighbor_directionality": self.combo_dirs.get(),
            "custom_neighbor_order": self.ent_neighbor_order.get(),
            "smart_merge_enabled": bool(self.chk_smart_merge.get()),
            "smart_merge_min_pixels": min_pix,
            "palette_rotation_direction_calib": self.combo_rotation.get()
        })
        self.log("Configuration updated and saved to config.json.")

    def log(self, msg):
        self.after(0, lambda: self._append_log(msg))

    def _append_log(self, msg):
        self.txt_console.insert(tk.END, f"> {msg}\n")
        self.txt_console.see(tk.END)

    def on_closing(self):
        self.engine.stop()
        self.hotkey_mgr.unregister_hotkeys()
        self.destroy()
