"""
screen_overlays.py
------------------
Semi-transparent fullscreen overlays for area selection and colour-picker
calibration (manual + auto RGB, with live geometry preview).
"""

from __future__ import annotations

import logging
import math
import tkinter as tk
from typing import Callable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

Point = Tuple[int, int]
RGB = Tuple[int, int, int]


class TransparentOverlayWindow(tk.Toplevel):
    """Base fullscreen dimmed overlay."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str = "Overlay",
        instruction_text: str = "Click and drag",
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.40)
        self.overrideredirect(True)
        self.config(cursor="crosshair", bg="gray10")

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        self.geometry(f"{screen_w}x{screen_h}+0+0")
        self._screen_w = screen_w
        self._screen_h = screen_h

        self.canvas = tk.Canvas(
            self, cursor="crosshair", bg="gray10", highlightthickness=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self._instruction_id = self.canvas.create_text(
            screen_w // 2,
            40,
            text=instruction_text,
            fill="cyan",
            font=("Segoe UI", 16, "bold"),
            tags=("instruction",),
        )
        self.canvas.create_text(
            screen_w // 2,
            70,
            text="Press ESC to cancel",
            fill="#AAAAAA",
            font=("Segoe UI", 11),
        )

        self.bind("<Escape>", lambda _e: self.destroy())
        self.focus_force()

    def set_instruction(self, text: str) -> None:
        self.canvas.itemconfig(self._instruction_id, text=text)


# ---------------------------------------------------------------------------
# Area selection
# ---------------------------------------------------------------------------
class AreaSelectorOverlay(TransparentOverlayWindow):
    def __init__(self, parent: tk.Misc, callback: Callable[[list], None]) -> None:
        super().__init__(
            parent,
            title="Area Selection",
            instruction_text="Click and drag to select Draw Region",
        )
        self.callback = callback
        self.start_x: Optional[int] = None
        self.start_y: Optional[int] = None
        self.rect_id: Optional[int] = None
        self.text_id: Optional[int] = None

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

    def on_press(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self.start_x = int(event.x)
        self.start_y = int(event.y)
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        if self.text_id:
            self.canvas.delete(self.text_id)
        self.rect_id = self.canvas.create_rectangle(
            self.start_x,
            self.start_y,
            self.start_x,
            self.start_y,
            outline="red",
            width=3,
            dash=(4, 4),
        )
        self.text_id = self.canvas.create_text(
            self.start_x,
            self.start_y - 15,
            text="0 x 0",
            fill="yellow",
            font=("Consolas", 12, "bold"),
        )

    def on_drag(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self.start_x is None or self.start_y is None or not self.rect_id:
            return
        cur_x, cur_y = int(event.x), int(event.y)
        self.canvas.coords(self.rect_id, self.start_x, self.start_y, cur_x, cur_y)
        w = abs(cur_x - self.start_x)
        h = abs(cur_y - self.start_y)
        min_x = min(self.start_x, cur_x)
        min_y = min(self.start_y, cur_y)
        if self.text_id:
            self.canvas.coords(self.text_id, min_x + w // 2, min_y - 15)
            self.canvas.itemconfig(self.text_id, text=f"{w} x {h}")

    def on_release(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self.start_x is None or self.start_y is None:
            self.destroy()
            return
        end_x, end_y = int(event.x), int(event.y)
        x1 = min(self.start_x, end_x)
        y1 = min(self.start_y, end_y)
        w = abs(end_x - self.start_x)
        h = abs(end_y - self.start_y)
        self.destroy()
        if w > 5 and h > 5:
            region = [x1, y1, w, h]
            logger.info("Selected draw region: %s", region)
            if self.callback:
                self.callback(region)


# ---------------------------------------------------------------------------
# Manual circle calibration
# ---------------------------------------------------------------------------
class CircleCalibratorOverlay(TransparentOverlayWindow):
    def __init__(
        self,
        parent: tk.Misc,
        callback: Callable[[Point, Point], None],
    ) -> None:
        super().__init__(
            parent,
            title="Calibrate Color Circle",
            instruction_text="STEP 1: Click the CENTER of the Color Wheel",
        )
        self.callback = callback
        self.step = 1
        self.center_pt: Optional[Point] = None
        self.perimeter_pt: Optional[Point] = None
        self.canvas.bind("<ButtonPress-1>", self.on_click)

    def on_click(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        pt: Point = (int(event.x), int(event.y))
        if self.step == 1:
            self.center_pt = pt
            self.canvas.create_oval(
                pt[0] - 5,
                pt[1] - 5,
                pt[0] + 5,
                pt[1] + 5,
                fill="lime",
                outline="white",
                width=2,
            )
            self.canvas.create_text(
                pt[0],
                pt[1] - 15,
                text="Center",
                fill="lime",
                font=("Consolas", 12, "bold"),
            )
            self.step = 2
            self.set_instruction("STEP 2: Click the 0° Hue perimeter point (pure Red)")
        elif self.step == 2 and self.center_pt is not None:
            self.perimeter_pt = pt
            cx, cy = self.center_pt
            r = math.hypot(pt[0] - cx, pt[1] - cy)
            # Preview circle
            self.canvas.create_oval(
                cx - r, cy - r, cx + r, cy + r, outline="#00FFAA", width=2
            )
            self.canvas.create_oval(
                pt[0] - 5,
                pt[1] - 5,
                pt[0] + 5,
                pt[1] + 5,
                fill="red",
                outline="white",
                width=2,
            )
            self.canvas.create_line(cx, cy, pt[0], pt[1], fill="yellow", width=2)
            self.after(350, self._finish)

    def _finish(self) -> None:
        center = self.center_pt
        peri = self.perimeter_pt
        self.destroy()
        if center and peri and self.callback:
            self.callback(center, peri)


# ---------------------------------------------------------------------------
# Manual slider calibration
# ---------------------------------------------------------------------------
class SliderCalibratorOverlay(TransparentOverlayWindow):
    def __init__(
        self,
        parent: tk.Misc,
        callback: Callable[[Point, Point], None],
    ) -> None:
        super().__init__(
            parent,
            title="Calibrate Brightness Slider",
            instruction_text="STEP 1: Click the 0% Brightness endpoint",
        )
        self.callback = callback
        self.step = 1
        self.start_pt: Optional[Point] = None
        self.end_pt: Optional[Point] = None
        self.canvas.bind("<ButtonPress-1>", self.on_click)

    def on_click(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        pt: Point = (int(event.x), int(event.y))
        if self.step == 1:
            self.start_pt = pt
            self.canvas.create_oval(
                pt[0] - 5,
                pt[1] - 5,
                pt[0] + 5,
                pt[1] + 5,
                fill="blue",
                outline="white",
                width=2,
            )
            self.canvas.create_text(
                pt[0],
                pt[1] - 15,
                text="0%",
                fill="cyan",
                font=("Consolas", 12, "bold"),
            )
            self.step = 2
            self.set_instruction("STEP 2: Click the 100% Brightness endpoint")
        elif self.step == 2 and self.start_pt is not None:
            self.end_pt = pt
            self.canvas.create_oval(
                pt[0] - 5,
                pt[1] - 5,
                pt[0] + 5,
                pt[1] + 5,
                fill="magenta",
                outline="white",
                width=2,
            )
            self.canvas.create_line(
                self.start_pt[0],
                self.start_pt[1],
                pt[0],
                pt[1],
                fill="yellow",
                width=3,
            )
            self.after(350, self._finish)

    def _finish(self) -> None:
        start = self.start_pt
        end = self.end_pt
        self.destroy()
        if start and end and self.callback:
            self.callback(start, end)


# ---------------------------------------------------------------------------
# Auto-calibration: click R, G, B on the wheel
# ---------------------------------------------------------------------------
class AutoCalibrateOverlay(TransparentOverlayWindow):
    """Prompt the user to click three known colours on the colour wheel."""

    # (label, rgb, marker colour)
    SAMPLES: List[Tuple[str, RGB, str]] = [
        ("RED (pure)", (255, 0, 0), "#FF2222"),
        ("GREEN (pure)", (0, 255, 0), "#22FF22"),
        ("BLUE (pure)", (0, 0, 255), "#2288FF"),
    ]

    def __init__(
        self,
        parent: tk.Misc,
        callback: Callable[[List[Tuple[RGB, Point]]], None],
    ) -> None:
        super().__init__(
            parent,
            title="Auto-Calibrate Color Wheel",
            instruction_text="Click the pure RED position on the Color Wheel",
        )
        self.callback = callback
        self.step = 0
        self.results: List[Tuple[RGB, Point]] = []
        self.canvas.bind("<ButtonPress-1>", self.on_click)
        self._update_prompt()

    def _update_prompt(self) -> None:
        if self.step < len(self.SAMPLES):
            label, _rgb, _col = self.SAMPLES[self.step]
            self.set_instruction(
                f"STEP {self.step + 1}/{len(self.SAMPLES)}: Click pure {label} on the wheel"
            )

    def on_click(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self.step >= len(self.SAMPLES):
            return
        pt: Point = (int(event.x), int(event.y))
        label, rgb, col = self.SAMPLES[self.step]
        self.results.append((rgb, pt))
        self.canvas.create_oval(
            pt[0] - 7,
            pt[1] - 7,
            pt[0] + 7,
            pt[1] + 7,
            fill=col,
            outline="white",
            width=2,
        )
        self.canvas.create_text(
            pt[0],
            pt[1] - 16,
            text=label.split()[0],
            fill=col,
            font=("Consolas", 11, "bold"),
        )
        self.step += 1
        if self.step >= len(self.SAMPLES):
            # Draw provisional circle through the 3 points
            self._draw_fit_preview()
            self.after(500, self._finish)
        else:
            self._update_prompt()

    def _draw_fit_preview(self) -> None:
        if len(self.results) < 3:
            return
        pts = [p for _rgb, p in self.results]
        # Circumcentre of triangle
        (x1, y1), (x2, y2), (x3, y3) = pts[0], pts[1], pts[2]
        d = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
        if abs(d) < 1e-6:
            return
        ux = (
            (x1 * x1 + y1 * y1) * (y2 - y3)
            + (x2 * x2 + y2 * y2) * (y3 - y1)
            + (x3 * x3 + y3 * y3) * (y1 - y2)
        ) / d
        uy = (
            (x1 * x1 + y1 * y1) * (x3 - x2)
            + (x2 * x2 + y2 * y2) * (x1 - x3)
            + (x3 * x3 + y3 * y3) * (x2 - x1)
        ) / d
        r = math.hypot(x1 - ux, y1 - uy)
        self.canvas.create_oval(
            ux - r, uy - r, ux + r, uy + r, outline="#00FFCC", width=2, dash=(6, 3)
        )
        self.canvas.create_oval(
            ux - 4, uy - 4, ux + 4, uy + 4, fill="#00FFCC", outline="white"
        )

    def _finish(self) -> None:
        results = list(self.results)
        self.destroy()
        if self.callback and len(results) >= 3:
            self.callback(results)


# ---------------------------------------------------------------------------
# Visual overlay of current calibration geometry
# ---------------------------------------------------------------------------
class CalibrationPreviewOverlay(TransparentOverlayWindow):
    """Draw the currently configured wheel + slider on screen for verification."""

    def __init__(
        self,
        parent: tk.Misc,
        circle_params: Sequence[float],
        slider_params: Sequence[float],
        duration_ms: int = 2500,
    ) -> None:
        super().__init__(
            parent,
            title="Calibration Preview",
            instruction_text="Current calibration overlay – click or wait to dismiss",
        )
        self.attributes("-alpha", 0.55)
        cx, cy, radius = (
            float(circle_params[0]),
            float(circle_params[1]),
            float(circle_params[2]),
        )
        rot = float(circle_params[3]) if len(circle_params) > 3 else 0.0

        # Wheel
        self.canvas.create_oval(
            cx - radius,
            cy - radius,
            cx + radius,
            cy + radius,
            outline="#00FFAA",
            width=3,
        )
        self.canvas.create_oval(
            cx - 4, cy - 4, cx + 4, cy + 4, fill="#00FFAA", outline="white"
        )
        # 0° reference ray
        ref_x = cx + radius * math.cos(rot)
        ref_y = cy - radius * math.sin(rot)
        self.canvas.create_line(cx, cy, ref_x, ref_y, fill="yellow", width=2, arrow=tk.LAST)
        self.canvas.create_text(
            ref_x, ref_y - 14, text="0° hue", fill="yellow", font=("Consolas", 11, "bold")
        )
        self.canvas.create_text(
            cx,
            cy + radius + 18,
            text=f"r={radius:.1f}  rot={rot:.3f} rad",
            fill="#AAFFDD",
            font=("Consolas", 11),
        )

        # Slider
        x0 = float(slider_params[0])
        y0 = float(slider_params[1])
        if len(slider_params) >= 4:
            x1, y1 = float(slider_params[2]), float(slider_params[3])
        elif len(slider_params) == 3:
            x1, y1 = float(slider_params[2]), y0
        else:
            x1, y1 = x0 + 200, y0
        self.canvas.create_line(x0, y0, x1, y1, fill="#FF66CC", width=4)
        self.canvas.create_oval(x0 - 5, y0 - 5, x0 + 5, y0 + 5, fill="blue", outline="white")
        self.canvas.create_oval(x1 - 5, y1 - 5, x1 + 5, y1 + 5, fill="magenta", outline="white")
        self.canvas.create_text(
            x0, y0 - 14, text="0%", fill="cyan", font=("Consolas", 11, "bold")
        )
        self.canvas.create_text(
            x1, y1 - 14, text="100%", fill="magenta", font=("Consolas", 11, "bold")
        )

        self.canvas.bind("<ButtonPress-1>", lambda _e: self.destroy())
        self.after(duration_ms, self.destroy)
