"""
color_picker_widget.py
----------------------
Interactive HSV colour wheel + brightness slider for Hexedrawer Fable 5.

Used for:
  * Picking / previewing colours inside the app
  * Showing quantized palette swatches
  * Verifying wheel→RGB mapping math against calibration
"""

from __future__ import annotations

import colorsys
import math
from typing import Any, Callable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

RGB = Tuple[int, int, int]
HSV = Tuple[float, float, float]  # H 0..360, S 0..1, V 0..1

# UI colours (match gui_app palette)
_BG = "#181825"
_BG2 = "#1E1E2E"
_SURFACE = "#313244"
_TEXT = "#CDD6F4"
_SUB = "#A6ADC8"
_BLUE = "#89B4FA"
_INK = "#11111B"

# GUI toolkits are optional at import-time so pure helpers (and unit tests)
# work in headless environments without tkinter.
try:
    import tkinter as tk
    import customtkinter as ctk
    from PIL import ImageTk

    _HAS_GUI = True
except ImportError:  # pragma: no cover - headless CI / servers
    tk = None  # type: ignore
    ctk = None  # type: ignore
    ImageTk = None  # type: ignore
    _HAS_GUI = False


def hsv_to_rgb(h: float, s: float, v: float) -> RGB:
    """H in degrees 0..360, S/V in 0..1 → RGB 0..255."""
    r, g, b = colorsys.hsv_to_rgb(
        (h % 360.0) / 360.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v))
    )
    return int(round(r * 255)), int(round(g * 255)), int(round(b * 255))


def rgb_to_hsv(r: float, g: float, b: float) -> HSV:
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return h * 360.0, s, v


def rgb_to_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _render_wheel(size: int, value: float = 1.0) -> Image.Image:
    """
    Render an HSV colour wheel as a square RGBA image.
    Hue = angle (0° at +X / 3 o'clock, CCW), Saturation = radius, Value fixed.
    """
    size = max(32, int(size))
    cx = cy = (size - 1) / 2.0
    radius = (size - 1) / 2.0

    yy, xx = np.mgrid[0:size, 0:size]
    dx = xx - cx
    dy = cy - yy  # invert Y so +angle is CCW in screen space
    dist = np.sqrt(dx * dx + dy * dy)
    sat = np.clip(dist / radius, 0.0, 1.0)
    # atan2(dy, dx): 0 at +X, CCW positive → matches our mapping
    hue = (np.degrees(np.arctan2(dy, dx)) + 360.0) % 360.0

    # Vectorised HSV→RGB
    h = hue / 360.0
    s = sat
    v = float(np.clip(value, 0.0, 1.0))

    i = np.floor(h * 6.0).astype(np.int32) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)

    r = np.zeros_like(h)
    g = np.zeros_like(h)
    b = np.zeros_like(h)

    masks = [i == k for k in range(6)]
    # (r,g,b) per sector
    sectors = [
        (v, t, p),
        (q, v, p),
        (p, v, t),
        (p, q, v),
        (t, p, v),
        (v, p, q),
    ]
    for mask, (rr, gg, bb) in zip(masks, sectors):
        r[mask] = rr[mask] if isinstance(rr, np.ndarray) else rr
        g[mask] = gg[mask] if isinstance(gg, np.ndarray) else gg
        b[mask] = bb[mask] if isinstance(bb, np.ndarray) else bb

    # Outside circle → transparent
    alpha = (dist <= radius + 0.5).astype(np.float64)
    # Soft edge
    edge = np.clip(radius + 0.5 - dist, 0.0, 1.0)
    alpha = np.minimum(alpha, edge)

    arr = np.stack(
        [
            np.clip(r * 255, 0, 255),
            np.clip(g * 255, 0, 255),
            np.clip(b * 255, 0, 255),
            np.clip(alpha * 255, 0, 255),
        ],
        axis=-1,
    ).astype(np.uint8)

    return Image.fromarray(arr, mode="RGBA")


def _render_value_bar(width: int, height: int, h: float, s: float) -> Image.Image:
    """Vertical bar: V=1 at top → V=0 at bottom, fixed H/S."""
    width = max(8, int(width))
    height = max(16, int(height))
    img = Image.new("RGB", (width, height))
    px = img.load()
    for y in range(height):
        v = 1.0 - (y / max(height - 1, 1))
        r, g, b = hsv_to_rgb(h, s, v)
        for x in range(width):
            px[x, y] = (r, g, b)
    return img


if _HAS_GUI:
    _WheelBase = ctk.CTkFrame  # type: ignore[misc]
    _SwatchBase = ctk.CTkFrame  # type: ignore[misc]
else:  # pragma: no cover
    _WheelBase = object  # type: ignore
    _SwatchBase = object  # type: ignore


class ColorWheelPicker(_WheelBase):  # type: ignore[misc,valid-type]
    """
    Interactive colour wheel + vertical brightness slider + RGB readout.

    Callbacks
    ---------
    on_color_change(rgb: (r,g,b), hsv: (h,s,v))
    """

    def __init__(
        self,
        master: Any,
        *,
        wheel_size: int = 220,
        on_color_change: Optional[Callable[[RGB, HSV], None]] = None,
        **kwargs: Any,
    ) -> None:
        if not _HAS_GUI:
            raise RuntimeError(
                "ColorWheelPicker requires tkinter + customtkinter "
                "(install a desktop Python with Tcl/Tk support)."
            )
        super().__init__(master, fg_color=_BG, corner_radius=10, **kwargs)
        self.on_color_change = on_color_change
        self.wheel_size = wheel_size
        self._h = 0.0
        self._s = 1.0
        self._v = 1.0
        self._tk_wheel: Optional[ImageTk.PhotoImage] = None
        self._tk_bar: Optional[ImageTk.PhotoImage] = None
        self._wheel_img: Optional[Image.Image] = None
        self._dragging_wheel = False
        self._dragging_bar = False

        # Layout: wheel | value bar | info
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=10, pady=10)

        # Wheel canvas
        self.wheel_canvas = tk.Canvas(
            body,
            width=wheel_size,
            height=wheel_size,
            bg=_BG,
            highlightthickness=0,
            cursor="crosshair",
        )
        self.wheel_canvas.grid(row=0, column=0, rowspan=2, padx=(0, 10), sticky="n")

        # Value bar canvas
        bar_w, bar_h = 28, wheel_size
        self.bar_canvas = tk.Canvas(
            body,
            width=bar_w,
            height=bar_h,
            bg=_BG,
            highlightthickness=0,
            cursor="sb_v_double_arrow",
        )
        self.bar_canvas.grid(row=0, column=1, rowspan=2, padx=(0, 12), sticky="n")
        self._bar_w = bar_w
        self._bar_h = bar_h

        # Swatch + numeric fields
        info = ctk.CTkFrame(body, fg_color=_BG2, corner_radius=8)
        info.grid(row=0, column=2, sticky="nsew", padx=(0, 4))
        body.grid_columnconfigure(2, weight=1)

        ctk.CTkLabel(
            info, text="Selected Colour", font=ctk.CTkFont(size=13, weight="bold")
        ).pack(anchor="w", padx=12, pady=(10, 4))

        self.swatch = ctk.CTkLabel(
            info, text="", width=120, height=56, corner_radius=8, fg_color="#FF0000"
        )
        self.swatch.pack(padx=12, pady=6, anchor="w")

        self.lbl_hex = ctk.CTkLabel(
            info, text="#FF0000", font=ctk.CTkFont(size=16, weight="bold"), text_color=_BLUE
        )
        self.lbl_hex.pack(anchor="w", padx=12, pady=2)

        self.lbl_rgb = ctk.CTkLabel(
            info, text="RGB  255, 0, 0", font=ctk.CTkFont(size=12), text_color=_SUB
        )
        self.lbl_rgb.pack(anchor="w", padx=12, pady=2)

        self.lbl_hsv = ctk.CTkLabel(
            info, text="HSV  0°, 100%, 100%", font=ctk.CTkFont(size=12), text_color=_SUB
        )
        self.lbl_hsv.pack(anchor="w", padx=12, pady=2)

        # Manual RGB entry
        entry_row = ctk.CTkFrame(info, fg_color="transparent")
        entry_row.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(entry_row, text="R").pack(side="left")
        self.ent_r = ctk.CTkEntry(entry_row, width=48)
        self.ent_r.pack(side="left", padx=4)
        ctk.CTkLabel(entry_row, text="G").pack(side="left")
        self.ent_g = ctk.CTkEntry(entry_row, width=48)
        self.ent_g.pack(side="left", padx=4)
        ctk.CTkLabel(entry_row, text="B").pack(side="left")
        self.ent_b = ctk.CTkEntry(entry_row, width=48)
        self.ent_b.pack(side="left", padx=4)
        ctk.CTkButton(
            entry_row, text="Set", width=50, command=self._apply_rgb_entries,
            fg_color=_SURFACE, height=28,
        ).pack(side="left", padx=6)

        for ent in (self.ent_r, self.ent_g, self.ent_b):
            ent.bind("<Return>", lambda _e: self._apply_rgb_entries())

        # Mapping readout (filled by parent when calibrator available)
        self.lbl_map = ctk.CTkLabel(
            info,
            text="Mapped picker: —",
            font=ctk.CTkFont(size=11),
            text_color=_SUB,
            anchor="w",
            justify="left",
        )
        self.lbl_map.pack(anchor="w", padx=12, pady=(6, 12), fill="x")

        # Bindings
        self.wheel_canvas.bind("<ButtonPress-1>", self._on_wheel_press)
        self.wheel_canvas.bind("<B1-Motion>", self._on_wheel_drag)
        self.wheel_canvas.bind("<ButtonRelease-1>", self._on_wheel_release)
        self.bar_canvas.bind("<ButtonPress-1>", self._on_bar_press)
        self.bar_canvas.bind("<B1-Motion>", self._on_bar_drag)
        self.bar_canvas.bind("<ButtonRelease-1>", self._on_bar_release)

        self._rebuild_wheel()
        self._rebuild_bar()
        self._update_readout(notify=False)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def get_rgb(self) -> RGB:
        return hsv_to_rgb(self._h, self._s, self._v)

    def get_hsv(self) -> HSV:
        return self._h, self._s, self._v

    def set_rgb(self, rgb: Sequence[float], *, notify: bool = True) -> None:
        h, s, v = rgb_to_hsv(float(rgb[0]), float(rgb[1]), float(rgb[2]))
        self._h, self._s, self._v = h, s, v
        self._rebuild_bar()
        self._draw_markers()
        self._update_readout(notify=notify)

    def set_hsv(self, h: float, s: float, v: float, *, notify: bool = True) -> None:
        self._h = h % 360.0
        self._s = max(0.0, min(1.0, s))
        self._v = max(0.0, min(1.0, v))
        self._rebuild_bar()
        self._draw_markers()
        self._update_readout(notify=notify)

    def set_mapping_text(self, text: str) -> None:
        self.lbl_map.configure(text=text)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _rebuild_wheel(self) -> None:
        # Wheel rendered at full value so hues stay vivid; V controlled by bar
        self._wheel_img = _render_wheel(self.wheel_size, value=1.0)
        self._tk_wheel = ImageTk.PhotoImage(self._wheel_img)
        self.wheel_canvas.delete("all")
        self.wheel_canvas.create_image(
            self.wheel_size // 2,
            self.wheel_size // 2,
            image=self._tk_wheel,
            tags=("wheel",),
        )
        # Outer ring
        pad = 1
        self.wheel_canvas.create_oval(
            pad,
            pad,
            self.wheel_size - pad,
            self.wheel_size - pad,
            outline="#585B70",
            width=2,
            tags=("ring",),
        )
        self._draw_markers()

    def _rebuild_bar(self) -> None:
        bar_img = _render_value_bar(self._bar_w, self._bar_h, self._h, self._s)
        # Border
        draw = ImageDraw.Draw(bar_img)
        draw.rectangle(
            [0, 0, self._bar_w - 1, self._bar_h - 1], outline=(88, 91, 112)
        )
        self._tk_bar = ImageTk.PhotoImage(bar_img)
        self.bar_canvas.delete("all")
        self.bar_canvas.create_image(0, 0, anchor="nw", image=self._tk_bar, tags=("bar",))
        self._draw_bar_marker()

    def _draw_markers(self) -> None:
        self.wheel_canvas.delete("marker")
        cx = cy = self.wheel_size / 2.0
        radius = (self.wheel_size - 1) / 2.0
        rad = math.radians(self._h)
        # CCW from +X, screen Y down → x = cos, y = -sin
        px = cx + self._s * radius * math.cos(rad)
        py = cy - self._s * radius * math.sin(rad)
        r = 7
        self.wheel_canvas.create_oval(
            px - r,
            py - r,
            px + r,
            py + r,
            outline="white",
            width=2,
            tags=("marker",),
        )
        self.wheel_canvas.create_oval(
            px - 3,
            py - 3,
            px + 3,
            py + 3,
            fill="black",
            outline="",
            tags=("marker",),
        )
        self._draw_bar_marker()

    def _draw_bar_marker(self) -> None:
        self.bar_canvas.delete("marker")
        y = (1.0 - self._v) * (self._bar_h - 1)
        self.bar_canvas.create_line(
            0, y, self._bar_w, y, fill="white", width=2, tags=("marker",)
        )
        self.bar_canvas.create_polygon(
            self._bar_w - 1,
            y,
            self._bar_w + 6,
            y - 5,
            self._bar_w + 6,
            y + 5,
            fill="white",
            outline="",
            tags=("marker",),
        )

    def _update_readout(self, *, notify: bool = True) -> None:
        rgb = self.get_rgb()
        hx = rgb_to_hex(rgb)
        self.swatch.configure(fg_color=hx)
        self.lbl_hex.configure(text=hx)
        self.lbl_rgb.configure(text=f"RGB  {rgb[0]}, {rgb[1]}, {rgb[2]}")
        self.lbl_hsv.configure(
            text=f"HSV  {self._h:.0f}°, {self._s * 100:.0f}%, {self._v * 100:.0f}%"
        )
        # Sync entries without fighting the user mid-type if focused — simple overwrite
        for ent, val in (
            (self.ent_r, rgb[0]),
            (self.ent_g, rgb[1]),
            (self.ent_b, rgb[2]),
        ):
            ent.delete(0, tk.END)
            ent.insert(0, str(val))

        if notify and self.on_color_change:
            try:
                self.on_color_change(rgb, (self._h, self._s, self._v))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------
    def _wheel_xy_to_hs(self, x: float, y: float) -> Tuple[float, float]:
        cx = cy = self.wheel_size / 2.0
        radius = (self.wheel_size - 1) / 2.0
        dx = x - cx
        dy = cy - y
        dist = math.hypot(dx, dy)
        s = min(1.0, dist / radius) if radius > 0 else 0.0
        h = (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0
        return h, s

    def _on_wheel_press(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self._dragging_wheel = True
        self._h, self._s = self._wheel_xy_to_hs(event.x, event.y)
        self._rebuild_bar()
        self._draw_markers()
        self._update_readout()

    def _on_wheel_drag(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if not self._dragging_wheel:
            return
        self._h, self._s = self._wheel_xy_to_hs(event.x, event.y)
        self._rebuild_bar()
        self._draw_markers()
        self._update_readout()

    def _on_wheel_release(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        self._dragging_wheel = False

    def _on_bar_press(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self._dragging_bar = True
        self._v = max(0.0, min(1.0, 1.0 - event.y / max(self._bar_h - 1, 1)))
        self._draw_markers()
        self._update_readout()

    def _on_bar_drag(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if not self._dragging_bar:
            return
        self._v = max(0.0, min(1.0, 1.0 - event.y / max(self._bar_h - 1, 1)))
        self._draw_markers()
        self._update_readout()

    def _on_bar_release(self, _event: tk.Event) -> None:  # type: ignore[type-arg]
        self._dragging_bar = False

    def _apply_rgb_entries(self) -> None:
        try:
            r = max(0, min(255, int(self.ent_r.get())))
            g = max(0, min(255, int(self.ent_g.get())))
            b = max(0, min(255, int(self.ent_b.get())))
        except ValueError:
            return
        self.set_rgb((r, g, b), notify=True)


class PaletteSwatchBar(_SwatchBase):  # type: ignore[misc,valid-type]
    """Horizontal row of clickable palette colour swatches."""

    def __init__(
        self,
        master: Any,
        *,
        on_select: Optional[Callable[[int, RGB], None]] = None,
        **kwargs: Any,
    ) -> None:
        if not _HAS_GUI:
            raise RuntimeError(
                "PaletteSwatchBar requires tkinter + customtkinter."
            )
        super().__init__(master, fg_color=_BG, corner_radius=8, **kwargs)
        self.on_select = on_select
        self._buttons: List[ctk.CTkButton] = []
        self._inner = ctk.CTkScrollableFrame(
            self, fg_color="transparent", orientation="horizontal", height=56
        )
        self._inner.pack(fill="x", expand=True, padx=6, pady=6)
        self._empty = ctk.CTkLabel(
            self._inner,
            text="Quantize an image to load palette swatches",
            text_color=_SUB,
        )
        self._empty.pack(side="left", padx=8)

    def set_palette(self, palette: Optional[np.ndarray]) -> None:
        for btn in self._buttons:
            btn.destroy()
        self._buttons.clear()
        if self._empty is not None:
            try:
                self._empty.destroy()
            except Exception:  # noqa: BLE001
                pass
            self._empty = None

        if palette is None or len(palette) == 0:
            self._empty = ctk.CTkLabel(
                self._inner,
                text="Quantize an image to load palette swatches",
                text_color=_SUB,
            )
            self._empty.pack(side="left", padx=8)
            return

        for idx, col in enumerate(palette):
            rgb: RGB = (int(col[0]), int(col[1]), int(col[2]))
            hx = rgb_to_hex(rgb)
            # Choose readable text colour
            lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
            tc = _INK if lum > 140 else "#FFFFFF"
            btn = ctk.CTkButton(
                self._inner,
                text=str(idx),
                width=44,
                height=44,
                fg_color=hx,
                hover_color=hx,
                text_color=tc,
                font=ctk.CTkFont(size=11, weight="bold"),
                command=lambda i=idx, c=rgb: self._click(i, c),
            )
            btn.pack(side="left", padx=3, pady=4)
            self._buttons.append(btn)

    def _click(self, idx: int, rgb: RGB) -> None:
        if self.on_select:
            self.on_select(idx, rgb)
