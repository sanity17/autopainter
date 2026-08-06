# Hexedrawer Fable 5

**Advanced Automation Engine** – a production-grade Python desktop app that reproduces images pixel-by-pixel inside external drawing programs (Aseprite, Photoshop, Minecraft map editors, and similar tools with a colour wheel + canvas).

Fable 5 builds on the classic Hexedrawer pipeline with:

- AI-friendly image processing (K-Means in sRGB / Oklab / CIELAB, optional Real-ESRGAN)
- Intelligent DFS / nearest-neighbor pathing
- Crash-recovery checkpointing
- Professional calibration workflows (manual + auto RGB + presets)
- Dry-run timing estimates
- Modern CustomTkinter UI (dark/light themes, before/after slider)

---

## Features

| Area | Capabilities |
|------|----------------|
| **Main** | Select image, area selection (F1), quantize (F6), start/pause (F2), stop (F3), reset (F4), **Dry Run**, **Resume Checkpoint** |
| **Image Finder** | Thumbnails, **split-view before/after slider**, **smart crop** |
| **Settings** | K clusters, draw delay, brush size, **colour tolerance**, **theme toggle**, brush mode, low-priority mode |
| **Config** | Bilateral filter, colour spaces, DFS options, smart merge, checkpoint interval, **calibration presets**, auto-calibrate |
| **Engine** | `pynput` mouse control, threaded draw loop, pause via `threading.Event`, session checkpoints every N pixels |

---

## Requirements

- **Python 3.10+** (3.11 recommended)
- A desktop environment with a display (Tk / CustomTkinter)
- Linux, Windows, or macOS
- Optional: [Real-ESRGAN ncnn Vulkan](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan) binary for upscaling

### Python packages

```bash
pip install -r requirements.txt
```

Core dependencies:

- `customtkinter` – modern GUI
- `Pillow` – image I/O (PNG, JPG, BMP, TGA, WebP, …)
- `numpy`, `scipy`, `scikit-learn`, `scikit-image`, `opencv-python-headless`
- `pynput` – high-speed mouse control
- `keyboard` – global hotkeys (may need root/admin)

---

## Quick start

```bash
# 1. Clone / enter the project
cd autopainter

# 2. Create a virtualenv (recommended)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run
python main.py
```

### Typical workflow

1. **Calibrate** the target app’s colour wheel and brightness slider  
   (Config tab → *Calibrate Circle* / *Calibrate Slider*, or *Auto-Calibrate (RGB)*).  
   See [CALIBRATION_GUIDE.md](CALIBRATION_GUIDE.md).
2. **Select Image** and press **Area (F1)** to drag the draw rectangle over the canvas.
3. Tune **K Clusters**, colour space, and tolerance under Settings / Config.
4. Press **Quantize (F6)** – review the before/after slider in Image Finder.
5. Optionally run **Dry Run** to estimate clicks and duration (no mouse movement).
6. Focus the target drawing app, then **Start (F2)**. Pause/resume with F2; stop with F3.

---

## Real-ESRGAN setup (optional)

1. Download a release binary for your OS from  
   [Real-ESRGAN-ncnn-vulkan releases](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases).
2. Place the executable somewhere reachable and note its path.
3. In **Config → Enhancement**:
   - Enable *Real-ESRGAN Image Enhancer*
   - Set **Real-ESRGAN Path** to the binary
   - Choose scale `2`, `3`, or `4`
4. If the binary is missing or fails, Fable 5 logs an error and continues with the original image.

Example (Linux):

```bash
chmod +x ./realesrgan-ncnn-vulkan
# Config path: ./realesrgan-ncnn-vulkan
```

---

## Configuration (`config.json`)

All settings persist automatically. Important **Fable 5** keys:

| Key | Description |
|-----|-------------|
| `color_tolerance` | Merge clusters closer than this threshold (0–100) |
| `theme` | `"Dark"`, `"Light"`, or `"System"` |
| `checkpoint_interval` | Pixels between `session_state.json` writes |
| `calibration_presets` | Named profiles (Aseprite, Minecraft, …) |
| `smart_crop_enabled` | Strip uniform / alpha borders before processing |
| `min_region_size` | Smart-merge component size threshold |
| `brush_mode` | `click_once` · `square_clicks` · `scale_coords` |
| `low_priority_mode` | Add extra delay when the system is under load |
| `dfs_module_choice` | `"old"` stack DFS · `"new"` NN bridge between islands |

On load, a **config linter** warns if values are out of bounds.

---

## Checkpoint / crash recovery

While drawing, progress is written to `session_state.json` every `checkpoint_interval` pixels (and on pause/stop/error).

On the next launch, if an incomplete session is detected:

- The **Resume Checkpoint** button activates
- Status shows pixel index, timestamp, and image path
- Resume re-quantizes if needed and continues from the saved index

---

## Hotkeys

| Key | Action |
|-----|--------|
| **F1** | Area selection overlay |
| **F2** | Start / Pause / Resume |
| **F3** | Stop |
| **F4** | Reset progress + clear checkpoint |
| **F6** | Quantize |

> On Linux, `keyboard` often needs root for global hooks. The on-screen buttons always work.

---

## Tests

```bash
python -m unittest discover -s tests -v
```

Coverage includes:

- Colour-wheel / slider mapping and auto-calibration math  
- DFS path generation, sorting, dry-run stats  
- Smart crop, quantization smoke tests, colour-tolerance merge  
- Checkpoint save/load/clear  

---

## Project layout

```
autopainter/
├── main.py                  # Entry point
├── gui_app.py               # CustomTkinter UI (all tabs)
├── config_manager.py        # JSON config, linter, presets
├── image_processor.py       # Crop, ESRGAN, filter, quantize
├── traversal_generator.py   # DFS / NN pathing + dry run
├── automation_engine.py     # Threaded pynput draw loop
├── color_calibrator.py      # HSV ↔ wheel/slider mapping
├── checkpoint_manager.py    # session_state.json I/O
├── screen_overlays.py       # Area + calibration overlays
├── hotkey_manager.py        # Global F1–F6 hooks
├── config.json              # Default + example presets
├── requirements.txt
├── CALIBRATION_GUIDE.md
├── README.md
└── tests/
    ├── test_color_mapping.py
    ├── test_traversal.py
    ├── test_image_processor.py
    └── test_checkpoint.py
```

---

## Notes & safety

- The automation **moves and clicks your real mouse**. Ensure the draw region and colour picker calibration match the target app before starting.
- Use **Dry Run** first on large images.
- Prefer **Pause (F2)** over force-killing the process so a checkpoint is written.
- This tool is intended for personal / creative workflows (pixel art, map art). Respect the terms of any online game or service you use it with.

---

## License

Project content follows the repository’s existing license. Third-party libraries retain their own licenses.
