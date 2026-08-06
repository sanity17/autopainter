# Project Brief: Build a Complete Hexedrawer Clone (Python Desktop Application)

## Overview
You are to create a full-featured desktop application in Python that replicates the functionality of **Hexedrawer V1.3+** – a tool that automates the pixel‑by‑pixel reproduction of an image inside a target drawing program (e.g., pixel art editors, Minecraft maps, etc.).

The application must have:
- A **modern GUI** with tabs: **Main**, **Image Finder**, **Settings**, **Config**, **Language**, and a **Progress** / **Console** panel.
- **Image processing pipeline**: load an image, enhance with Real‑ESRGAN (optional), quantize to a reduced palette using K‑Means variants in different color spaces, and apply stray‑pixel removal.
- **Drawing order generation**: sort colors by area/brightness, traverse pixels per color using DFS (4‑ or 8‑directional) with a custom neighbor order, and produce a sequence of mouse actions.
- **Automation engine**: simulate mouse movements and clicks to select the correct color from a calibrated color wheel/brightness slider and draw pixels at the correct screen coordinates.
- **Calibration tools**: click to define the color‑wheel center/radius/rotation, and the brightness slider endpoints.
- **Hotkey support**: F1 (area selection), F2 (start/pause), F3 (stop/exit), F4 (reset), F6 (quantize).
- **Real‑time progress** and a **console log**.

All settings must be stored in a JSON configuration file, matching the structure provided in the original config.

---

## Functional Requirements

### 1. GUI Tabs & Controls
- **Main**:  
  - `Select Image` button – open file dialog.  
  - `Area (F1)` – launch a screen‑region selector (like a semi‑transparent overlay) to define the draw rectangle on the target monitor.  
  - `Quantize (F6)` – process the image with current settings and display a preview.  
  - `Start/Pause (F2)` – begin or pause the drawing automation.  
  - `Reset (F4)` – reset progress and prepared data.  
  - `Stop/Exit (F3)` – abort automation and close the program (or stop and clear state).  

- **Image Finder**:  
  - Show the selected image path and a thumbnail.  
  - Provide a preview of the quantized image after pressing Quantize.  

- **Settings**:  
  - `K Clusters` – integer spinbox (default 10, min 2, max 256).  
  - `Draw Delay (seconds)` – float spinbox (default 0.0055, step 0.001).  
  - `Brush Size (pixels)` – integer spinbox (default 1, min 1, max 20).  

- **Config** (more advanced settings):  
  - `Quantized Preview` – checkbox to show/hide the preview.  
  - All parameters from the original JSON config (see **Configuration** section below) must be editable here, organised logically.  

- **Language** – placeholder for future i18n (can be a simple dropdown with "English" for now).  

- **Progress** – progress bar (0‑100%) and text showing "Pixels Drawn: X / Y".  

- **Console** – scrollable text area displaying log messages and info.  

### 2. Image Processing Pipeline

#### 2.1 Input
- Load any common image format (PNG, JPG, BMP, etc.) using Pillow.
- The draw region (from `draw_region`) defines the screen rectangle where the image will be painted. The image must be **scaled to exactly fit** that region (width and height). Use `Image.resize` with `LANCZOS` for quality.

#### 2.2 Enhancement (optional)
- If `enhancer_enabled` is true, upscale the image **before** quantization using the external Real‑ESRGAN executable located at `realesrgan_path`.
- Use `subprocess.run` with arguments:  
  `-i {input_image_path} -o {output_image_path} -s {enhancer_custom_scale}`  
  (default scale 2).  
- Wait for completion, then load the upscaled image.  
- If the executable is not found or fails, log an error and fall back to the original image.

#### 2.3 Color Space Conversion
- The user can choose between `sRGB`, `Oklab`, or `CIELAB` (`quantization_color_space`).
- For **Oklab**: use the `colour` library (`colour.Oklab`) or implement the conversion formulas (you may rely on `colour‑science` package).
- For **CIELAB**: use `skimage.color.rgb2lab`.
- For **sRGB**: use the raw RGB values (0‑255).

#### 2.4 Quantization (Clustering)
- Reshape the image into a 2D array (N_pixels × 3 channels in the chosen color space).
- Apply the selected method (`quantization_method`):
  - `"very_fast"` → `MiniBatchKMeans` (from sklearn) with batch_size=1000, max_iter=`kmeans_iterations`.
  - `"kmeans++"` → `KMeans` with init='k‑means++', max_iter.
  - `"classic"` → `KMeans` with init='random'.
- The number of clusters is `k_clusters`.
- After fitting, obtain the **palette** (cluster centers in the original color space) and the **label map** (assignments for each pixel).
- Convert cluster centers back to RGB (0‑255) for display and drawing.

#### 2.5 Stray‑Pixel Removal
- If `stray_pixel_removal_enabled` is true, apply a **bilateral filter** to the original image **before** quantization.  
  Use `cv2.bilateralFilter` with parameters from config:  
  `d = bilateral_filter_d`, `sigmaColor = bilateral_filter_sigma_color`, `sigmaSpace = bilateral_filter_sigma_space`.  
  This smooths small isolated color variations, which helps reduce stray pixels.  
  (Alternatively, you can post‑process the label map by merging small connected components; the config suggests bilateral is the intended method.)

#### 2.6 Quantized Preview
- Reconstruct the quantized image from the label map and the RGB palette.
- Display this preview in the GUI (e.g., in the Image Finder tab).

### 3. Drawing Order Generation

#### 3.1 Color Sorting
- For each cluster (color), compute:
  - **Area** = pixel count.
  - **Average brightness** = mean of RGB values (or convert to luminance).
- Sort clusters according to `layer_sort_strategy`:
  - `"largest_to_smallest"` → descending area.
  - `"bright_to_dark"` → descending brightness.
- Additionally, the `draw_order` (likely "top_to_bottom" or similar) may affect the traversal order of pixels within a color; you can interpret it as the direction of scan (e.g., top‑left to bottom‑right) but the primary DFS order is more important.

#### 3.2 DFS Pixel Traversal
- For each color (in sorted order), gather the set of pixel coordinates (row, col) that belong to that color.
- Choose a starting pixel – e.g., the top‑leftmost pixel of that color.
- Perform a **depth‑first search** (DFS) to order all pixels of that color.
- The directionality is controlled by `dfs_module_choice`:
  - `"old"` → uses a spiral‑like order (you may implement a simple spiral that starts at a corner and goes inward).
  - `"new"` → uses an A* bridge (optional, but you can implement a nearest‑neighbor path for simplicity if A* is overkill).
- The `custom_neighbor_order` (e.g., "12345678") defines the order in which neighbors are explored. Map each digit to a direction (1=up, 2=up‑right, 3=right, 4=down‑right, 5=down, 6=down‑left, 7=left, 8=up‑left). Use either 4‑directional or 8‑directional based on `"4-Directional"` vs `"8-Directional"` (from UI).
- The resulting path for each color is a list of (row, col) coordinates that the mouse will follow.

#### 3.3 Stray Pixel Removal (post‑process, optional)
- The config includes `stray_pixel_removal_enabled` – but if you applied bilateral pre‑filter, you may skip this. Alternatively, implement a **Smart Merge (V5)** that removes regions smaller than a threshold (e.g., 5 pixels) and reassigns them to the nearest larger region. This is an enhancement you can add.

#### 3.4 Generating the Full Action Sequence
- Combine all per‑color paths into a single list of actions: `(x, y, color_index)` where `(x,y)` are screen coordinates (computed from the draw region).  
- You can optionally group actions by color to reduce color‑picker changes; but the original seems to change color only when needed.

### 4. Color Picker Mapping & Calibration

The target application is assumed to have a color picker consisting of:
- A **color circle** (hue/saturation) with a center, radius, and rotation offset.
- A **brightness slider** (linear) that sets the value (brightness) from the HSV model.

#### 4.1 Calibration Data
The config stores:
- `circle_params_calib`: `[cx, cy, radius, rotation_offset]` (rotation_offset in radians).
- `slider_params_calib`: `[x_start, y_start, x_end]` – assuming a horizontal slider. If vertical, you'd have y coordinates; but we'll follow the original, likely horizontal.
- `palette_rotation_direction_calib`: `"ccw"` or `"cw"` – direction of increasing hue.

#### 4.2 Mapping an RGB color to screen coordinates
- Convert the RGB color to **HSV** (using `colorsys` or `skimage.color.rgb2hsv`).
- **Hue** (0‑360°): compute angle = `(H/360) * 2π`. Apply rotation_offset and direction (if ccw, angle = -angle? Usually the wheel is calibrated so that 0° points to some reference, and rotation_offset adjusts that. You can test by calibrating a known color).
- **Saturation** (0‑1): distance from center = `radius * S`.
- **Value** (0‑1): interpolate along the slider from start to end. If slider is horizontal: `x_slider = x_start + (x_end - x_start) * V`, `y_slider = y_start` (assuming y_start = y_end). If vertical: swap accordingly.
- Then the position on the color wheel:  
  `x_wheel = cx + distance * cos(angle)`  
  `y_wheel = cy - distance * sin(angle)` (since screen y increases downward).

#### 4.3 Calibration UI
- Provide buttons "Calibrate Color Circle" and "Calibrate Brightness Slider".
- When clicked, enter a calibration mode:
  - **Circle**: ask user to click on the center, then on a point on the perimeter at 0° hue (e.g., red). Record coordinates and compute radius and offset.
  - **Slider**: ask user to click on the left (or top) end and then the right (or bottom) end. Record coordinates.
- Save the calibrated values to the config.

### 5. Automation Engine

#### 5.1 Mouse Control
- Use **pynput** for mouse movement and clicking because it's significantly faster than pyautogui (critical for pixel‑by‑pixel work).  
- However, pynput's click is blocking; you can use `pynput.mouse.Controller` for moves and clicks.

#### 5.2 Drawing Loop
- For each action in the sequence:
  1. If the current color index differs from the last selected color:
     - Compute the screen coordinates for that color (using the mapping).
     - Move mouse to that coordinate.
     - Click (left button) to select the color.
  2. Move mouse to the target pixel screen location:  
     `screen_x = draw_region[0] + col * (draw_region[2] / image_width)`  
     `screen_y = draw_region[1] + row * (draw_region[3] / image_height)`
  3. If `brush_size == 1`: click once.
  4. If `brush_size > 1`: you can either click multiple times in a small area (e.g., a square of brush_size×brush_size) or drag to paint a stroke. Given that the original likely just clicks at the pixel, you can simulate a larger brush by clicking on the pixel and also on its neighbors (this may be slow). Alternatively, you can treat the brush size as the thickness of the drawn dot (i.e., scale the output image up by brush_size and draw each scaled pixel as a brush_size×brush_size block). Since the image is scaled to the draw region, brush size might be redundant if the scaling already handles size; but we'll implement it as the number of pixels to advance per drawn "pixel" – i.e., if brush_size=2, we skip every other pixel to speed up. However, the config suggests brush size is used to increase the drawing stroke width. We'll implement a simple approach: when brush_size>1, we draw a square of that size centered at the target pixel, but this multiplies clicks. For speed, we could just click once and assume the drawing tool uses the current brush size. Since we don't control the target app, we'll just click at the pixel coordinate, and the brush size in the target app must be set accordingly by the user.
  5. Wait `interval` seconds (convert from config: the value is likely in microseconds – your UI shows seconds, so treat it as seconds; the config has `interval: 7500` which may be 7.5 ms, but UI says 0.0055 seconds. Use the value from UI settings as seconds).
- Update progress: after each pixel, increment count and update progress bar.

#### 5.3 Pause/Resume/Stop
- The automation must run in a separate thread to keep the GUI responsive.
- Use a `threading.Event` for pause/resume and a flag for stop.
- When paused, the loop waits; when resumed, continue.
- Stop: break the loop and clean up.

#### 5.4 Hotkeys
- Register global hotkeys (using `keyboard` library or similar) for F1‑F6. F2 toggles start/pause, F3 stops/exit.

### 6. Configuration Management

- Load the config from a JSON file (default `config.json`) at startup.
- The config structure must exactly match the provided JSON, including all keys.
- All GUI controls
