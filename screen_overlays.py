import tkinter as tk
import logging

logger = logging.getLogger(__name__)

class TransparentOverlayWindow(tk.Toplevel):
    def __init__(self, parent, title="Overlay", instruction_text="Click and drag"):
        super().__init__(parent)
        self.title(title)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.35)
        self.overrideredirect(True)
        self.config(cursor="crosshair", bg="gray10")

        # Fullscreen geometry
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        self.geometry(f"{screen_w}x{screen_h}+0+0")

        self.canvas = tk.Canvas(self, cursor="crosshair", bg="gray10", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.canvas.create_text(
            screen_w // 2, 40,
            text=instruction_text,
            fill="cyan",
            font=("Segoe UI", 16, "bold")
        )

        self.bind("<Escape>", lambda e: self.destroy())

class AreaSelectorOverlay(TransparentOverlayWindow):
    def __init__(self, parent, callback):
        super().__init__(
            parent,
            title="Area Selection",
            instruction_text="Click and drag to select Draw Region (Press ESC to cancel)"
        )
        self.callback = callback
        self.start_x = None
        self.start_y = None
        self.rect_id = None
        self.text_id = None

        self.canvas.bind("<ButtonPress-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)

    def on_press(self, event):
        self.start_x = event.x
        self.start_y = event.y
        if self.rect_id:
            self.canvas.delete(self.rect_id)
        if self.text_id:
            self.canvas.delete(self.text_id)

        self.rect_id = self.canvas.create_rectangle(
            self.start_x, self.start_y, self.start_x, self.start_y,
            outline="red", width=3, dash=(4, 4)
        )
        self.text_id = self.canvas.create_text(
            self.start_x, self.start_y - 15, text="0 x 0", fill="yellow", font=("Consolas", 12, "bold")
        )

    def on_drag(self, event):
        if not self.start_x or not self.start_y:
            return
        cur_x, cur_y = event.x, event.y
        self.canvas.coords(self.rect_id, self.start_x, self.start_y, cur_x, cur_y)
        w = abs(cur_x - self.start_x)
        h = abs(cur_y - self.start_y)
        min_x = min(self.start_x, cur_x)
        min_y = min(self.start_y, cur_y)
        self.canvas.coords(self.text_id, min_x + w // 2, min_y - 15)
        self.canvas.itemconfig(self.text_id, text=f"{w} x {h}")

    def on_release(self, event):
        end_x, end_y = event.x, event.y
        x1 = min(self.start_x, end_x)
        y1 = min(self.start_y, end_y)
        w = abs(end_x - self.start_x)
        h = abs(end_y - self.start_y)

        self.destroy()
        if w > 5 and h > 5:
            region = [x1, y1, w, h]
            logger.info(f"Selected draw region: {region}")
            if self.callback:
                self.callback(region)


class CircleCalibratorOverlay(TransparentOverlayWindow):
    def __init__(self, parent, callback):
        super().__init__(
            parent,
            title="Calibrate Color Circle",
            instruction_text="STEP 1: Click on the CENTER of the Color Wheel"
        )
        self.callback = callback
        self.step = 1
        self.center_pt = None
        self.perimeter_pt = None

        self.canvas.bind("<ButtonPress-1>", self.on_click)

    def on_click(self, event):
        pt = (event.x, event.y)
        if self.step == 1:
            self.center_pt = pt
            self.canvas.create_oval(pt[0]-5, pt[1]-5, pt[0]+5, pt[1]+5, fill="lime", outline="white", width=2)
            self.canvas.create_text(pt[0], pt[1]-15, text="Center", fill="lime", font=("Consolas", 12, "bold"))
            self.step = 2
            self.canvas.itemconfig(1, text="STEP 2: Click on 0° Hue Perimeter Point (Red)")
        elif self.step == 2:
            self.perimeter_pt = pt
            self.canvas.create_oval(pt[0]-5, pt[1]-5, pt[0]+5, pt[1]+5, fill="red", outline="white", width=2)
            self.canvas.create_line(self.center_pt[0], self.center_pt[1], pt[0], pt[1], fill="yellow", width=2)
            self.destroy()
            if self.callback:
                self.callback(self.center_pt, self.perimeter_pt)


class SliderCalibratorOverlay(TransparentOverlayWindow):
    def __init__(self, parent, callback):
        super().__init__(
            parent,
            title="Calibrate Brightness Slider",
            instruction_text="STEP 1: Click on 0% Brightness Endpoint"
        )
        self.callback = callback
        self.step = 1
        self.start_pt = None
        self.end_pt = None

        self.canvas.bind("<ButtonPress-1>", self.on_click)

    def on_click(self, event):
        pt = (event.x, event.y)
        if self.step == 1:
            self.start_pt = pt
            self.canvas.create_oval(pt[0]-5, pt[1]-5, pt[0]+5, pt[1]+5, fill="blue", outline="white", width=2)
            self.canvas.create_text(pt[0], pt[1]-15, text="0%", fill="cyan", font=("Consolas", 12, "bold"))
            self.step = 2
            self.canvas.itemconfig(1, text="STEP 2: Click on 100% Brightness Endpoint")
        elif self.step == 2:
            self.end_pt = pt
            self.canvas.create_oval(pt[0]-5, pt[1]-5, pt[0]+5, pt[1]+5, fill="magenta", outline="white", width=2)
            self.canvas.create_line(self.start_pt[0], self.start_pt[1], pt[0], pt[1], fill="yellow", width=2)
            self.destroy()
            if self.callback:
                self.callback(self.start_pt, self.end_pt)
