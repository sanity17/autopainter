# Calibration Guide – Hexedrawer Fable 5

Accurate colour picking is what makes pixel-perfect reproduction possible. Fable 5 maps each palette RGB through **HSV** onto your target app’s **colour wheel** (hue + saturation) and **brightness slider** (value).

This guide walks through manual calibration, auto-calibration, visual verification, and presets.

---

## 1. What you are calibrating

Most drawing tools expose something like:

```
┌─────────────────────────────┐
│         Colour Wheel        │  ← circle: centre, radius, rotation
│            ●                │
│                             │
│  ─●─────────────────────    │  ← slider: 0% → 100% brightness
└─────────────────────────────┘
```

Config stores:

| Key | Meaning |
|-----|---------|
| `circle_params_calib` | `[cx, cy, radius, rotation_offset_radians]` |
| `slider_params_calib` | `[x_start, y_start, x_end, y_end]` |
| `palette_rotation_direction_calib` | `"ccw"` or `"cw"` – direction of increasing hue |

### Mapping math (reference)

```
H, S, V  = rgb_to_hsv(R, G, B)          # H in degrees, S/V in 0..1
angle    = ±radians(H) + rotation_offset   # sign from cw/ccw
dist     = radius * S
wheel_x  = cx + dist * cos(angle)
wheel_y  = cy - dist * sin(angle)          # screen Y is downward
slider_x = x0 + V * (x1 - x0)
slider_y = y0 + V * (y1 - y0)
```

---

## 2. Prepare the target application

1. Open your drawing program (Aseprite, Photoshop, etc.).
2. Open the **colour picker** so the wheel and brightness slider are visible and will not move.
3. Set the tool brush size in the *target* app to match Fable 5’s brush setting (usually 1 px for pixel art).
4. Make sure UI scaling / DPI is stable (do not drag the picker between calibration and drawing).

---

## 3. Manual calibration

### 3.1 Colour circle

1. In Hexedrawer go to **Config → 🎯 Calibrate Circle**.
2. A semi-transparent overlay covers the screen.
3. **Step 1** – click the **exact centre** of the colour wheel.
4. **Step 2** – click the **pure red (0° hue)** point on the rim  
   (the fully saturated red at maximum chroma on the wheel edge).
5. Fable 5 computes `radius` and `rotation_offset` from those two points.
6. A preview overlay briefly draws the fitted circle and 0° ray – confirm it lines up.

Tips:

- Zoom the OS display if the wheel is tiny.
- Click the geometric centre, not the current colour indicator.
- If red is not at “3 o’clock”, that is fine – the rotation offset absorbs it.

### 3.2 Brightness slider

1. **Config → 📏 Calibrate Slider**.
2. **Step 1** – click the **0% brightness** end (black / minimum value).
3. **Step 2** – click the **100% brightness** end (full value).
4. Works for horizontal *or* vertical sliders (both ends are full XY).

### 3.3 Rotation direction

If colours come out shifted the wrong way around the wheel:

- Toggle **Palette Rotation** between `ccw` and `cw` in the Config tab.
- Re-test with the preview / a dry colour pick.

---

## 4. Auto-calibration (RGB samples)

Faster when you can reliably click pure primaries:

1. **Config → 🤖 Auto-Calibrate (RGB)**.
2. Click these three positions **on the wheel rim** (fully saturated):
   - Pure **Red** `(255, 0, 0)`
   - Pure **Green** `(0, 255, 0)`
   - Pure **Blue** `(0, 0, 255)`
3. Fable 5 fits a circle through the three points (centre + radius) and solves a circular mean for the rotation offset.
4. Review the green dashed preview circle, then check **👁 Preview Overlay**.

Requirements for a good fit:

- All three clicks must be on the **same wheel**, fully saturated (near the rim).
- Do not click near the centre (saturation ≈ 0 makes hue undefined).

---

## 5. Visual overlay verification

**Config → 👁 Preview Overlay** draws:

- The calibrated wheel (cyan circle + centre dot)
- The 0° hue reference ray (yellow)
- The brightness slider segment (pink) with 0% / 100% markers

Use this after every calibration change. Dismiss with a click or wait ~3 seconds.

---

## 6. Calibration presets

Save per-application profiles so you can switch without re-clicking:

| Action | How |
|--------|-----|
| **Save** | Config → Preset **Save As…** → name it (`Aseprite`, `Minecraft`, …) |
| **Load** | Select name → **Load** |
| **Delete** | Select name → **Delete** |

Presets snapshot:

- Circle + slider params  
- Rotation direction  
- Draw delay, brush size/mode  
- Draw region  

Example presets ship in `config.json` under `calibration_presets` (values are placeholders – replace with your screen coordinates).

---

## 7. Draw region (F1)

Calibration picks **colours**; the draw region defines **where pixels land**.

1. Press **Area (F1)** or the Main tab button.
2. Drag a rectangle over the target canvas (the area that should receive the image).
3. The image is scaled to exactly that width × height before quantization.

Re-select the region if you resize the target window.

---

## 8. Validation checklist

After calibrating, run a quick sanity check:

1. Create a tiny test image (e.g. 8×8) with pure red, green, blue, white, black blocks.
2. Quantize with `k_clusters ≥ 5` in sRGB.
3. Dry Run → confirm click counts look right.
4. Start automation on a scratch canvas.
5. Confirm:
   - Red block uses the red sector of the wheel  
   - Brightness slider hits black / white correctly  
   - Pixels land inside the F1 rectangle  

If hues are rotated, adjust `palette_rotation_direction_calib` or re-run circle calibration with a more precise red rim click.

If saturation is wrong (colours too grey / too vivid), the **radius** is off – re-click the perimeter on the true rim.

If everything is brightness-shifted, re-calibrate the slider endpoints.

---

## 9. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| All colours wrong hue | Bad rotation / direction | Toggle cw/ccw; re-calibrate circle |
| Colours washed out | Radius too small | Perimeter click must be on the rim |
| Colours oversaturated / outside wheel | Radius too large | Same as above |
| Always dark or always bright | Slider ends swapped or wrong | Re-calibrate slider 0%→100% |
| Clicks miss the picker | Window moved after calibration | Recalibrate; don’t move UI |
| Hotkeys do nothing | Permissions | Run buttons in UI; or start with admin/root for `keyboard` |
| Resume starts wrong place | Image / region changed | Reset (F4) and re-quantize |

---

## 10. Minecraft / special targets

Some targets (e.g. Minecraft maps, web pixel canvases) use a **palette grid** instead of a continuous wheel. Fable 5’s wheel math assumes a circular HSV picker.

For grid palettes you can still:

1. Approximate the grid as a wheel if the UI exposes one, **or**
2. Fork the mapping in `color_calibrator.py` to snap RGB to nearest palette swatch coordinates.

Ship a **Minecraft** preset with the correct draw region size (often 128×128) and a slower `interval` (maps can rate-limit inputs).

---

## 11. Related files

- `color_calibrator.py` – mapping + auto-fit implementation  
- `screen_overlays.py` – click-capture UI  
- `config.json` → `circle_params_calib`, `slider_params_calib`, `calibration_presets`  
- `tests/test_color_mapping.py` – unit tests for the math  

Happy painting.
