"""
image_processor.py
------------------
Advanced image processing pipeline for Hexedrawer Fable 5:

  * Load (PNG/JPG/BMP/TGA/WebP) via Pillow
  * Smart Crop – strip uniform borders / alpha padding
  * Optional Real-ESRGAN upscaling (subprocess, graceful fallback)
  * Bilateral filter pre-smoothing
  * Color-space conversion (sRGB / Oklab / CIELAB)
  * K-Means quantization (very_fast / kmeans++ / classic)
  * Color-tolerance cluster merge
  * Smart Merge of tiny connected components
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np
from PIL import Image
from skimage.color import lab2rgb, rgb2lab
from sklearn.cluster import KMeans, MiniBatchKMeans

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Oklab colour-space helpers (Björn Ottosson formulation)
# ---------------------------------------------------------------------------
def rgb_to_oklab(rgb_norm: np.ndarray) -> np.ndarray:
    """Convert normalized RGB [0..1] array of shape (..., 3) to Oklab."""
    rgb_norm = np.clip(rgb_norm, 0.0, 1.0)
    linear = np.where(
        rgb_norm > 0.04045,
        ((rgb_norm + 0.055) / 1.055) ** 2.4,
        rgb_norm / 12.92,
    )
    l = (
        0.4122214708 * linear[..., 0]
        + 0.5363325363 * linear[..., 1]
        + 0.0514459929 * linear[..., 2]
    )
    m = (
        0.2119034982 * linear[..., 0]
        + 0.6806995451 * linear[..., 1]
        + 0.1073969566 * linear[..., 2]
    )
    s = (
        0.0883024619 * linear[..., 0]
        + 0.2817188376 * linear[..., 1]
        + 0.6299787005 * linear[..., 2]
    )
    l_ = np.cbrt(l)
    m_ = np.cbrt(m)
    s_ = np.cbrt(s)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return np.stack([L, a, b], axis=-1)


def oklab_to_rgb(oklab: np.ndarray) -> np.ndarray:
    """Convert Oklab array of shape (..., 3) to uint8 RGB [0..255]."""
    L, a, b = oklab[..., 0], oklab[..., 1], oklab[..., 2]
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ ** 3
    m = m_ ** 3
    s = s_ ** 3
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b_ = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    linear = np.stack([r, g, b_], axis=-1)
    linear = np.clip(linear, 0.0, 1.0)
    rgb = np.where(
        linear > 0.0031308,
        1.055 * (linear ** (1.0 / 2.4)) - 0.055,
        12.92 * linear,
    )
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Smart crop
# ---------------------------------------------------------------------------
def smart_crop(img: Image.Image, tol: int = 8) -> Image.Image:
    """
    Automatically detect and remove uniform borders / fully-transparent
    padding. *tol* is the per-channel absolute difference tolerated when
    deciding whether a pixel matches the corner background colour.
    """
    # Preserve alpha for transparency detection when present
    has_alpha = img.mode in ("RGBA", "LA") or (
        img.mode == "P" and "transparency" in img.info
    )
    rgba = img.convert("RGBA")
    arr = np.asarray(rgba)
    h, w = arr.shape[:2]
    if h < 3 or w < 3:
        return img.convert("RGB")

    alpha = arr[..., 3]
    # Prefer alpha-based crop if there is meaningful transparency
    if has_alpha and np.any(alpha < 250):
        mask = alpha > 10
    else:
        # Sample four corners and take the median as background colour
        corners = np.array(
            [arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]],
            dtype=np.int16,
        )
        bg = np.median(corners, axis=0).astype(np.int16)
        diff = np.abs(arr[..., :3].astype(np.int16) - bg)
        mask = np.any(diff > tol, axis=-1)

    if not np.any(mask):
        return img.convert("RGB")

    rows = np.any(mask, axis=1)
    cols = np.any(mask, axis=0)
    rmin, rmax = int(np.argmax(rows)), int(h - np.argmax(rows[::-1]))
    cmin, cmax = int(np.argmax(cols)), int(w - np.argmax(cols[::-1]))

    # Bail if crop would remove almost everything
    if (rmax - rmin) < 2 or (cmax - cmin) < 2:
        return img.convert("RGB")
    if (rmax - rmin) * (cmax - cmin) < 0.05 * h * w:
        return img.convert("RGB")

    cropped = rgba.crop((cmin, rmin, cmax, rmax)).convert("RGB")
    if cropped.size != img.size:
        logger.info(
            "Smart crop: %sx%s → %sx%s",
            w,
            h,
            cropped.size[0],
            cropped.size[1],
        )
    return cropped


# ---------------------------------------------------------------------------
# Main processor
# ---------------------------------------------------------------------------
class ImageProcessor:
    """Full image → quantized palette / label-map pipeline."""

    def __init__(self, config: Any) -> None:
        self.config = config

    # ---- public API -------------------------------------------------------
    def process_image(
        self,
        image_path: str,
        draw_region: Optional[list] = None,
        *,
        apply_smart_crop: Optional[bool] = None,
    ) -> Tuple[Image.Image, np.ndarray, np.ndarray]:
        """
        Load → (optional crop/enhance/filter) → quantize.

        Returns
        -------
        quantized_pil_image : PIL.Image
        label_map           : np.ndarray[h, w] int
        rgb_palette         : np.ndarray[k, 3] uint8
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image path not found: {image_path}")

        # Pillow supports PNG, JPG, BMP, TGA, WebP, etc.
        img = Image.open(image_path)
        # Convert palette / grayscale / etc. carefully
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        logger.info("Loaded image %s size=%s mode=%s", image_path, img.size, img.mode)

        do_crop = (
            self.config.get("smart_crop_enabled", True)
            if apply_smart_crop is None
            else apply_smart_crop
        )
        if do_crop:
            img = smart_crop(img)
        else:
            img = img.convert("RGB")

        # Real-ESRGAN Enhancement
        if self.config.get("enhancer_enabled", False):
            esrgan_path = self.config.get(
                "realesrgan_path", "./realesrgan-ncnn-vulkan"
            )
            scale = int(self.config.get("enhancer_custom_scale", 2))
            img = self._apply_realesrgan(img, esrgan_path, scale)

        # Scale to draw region
        if draw_region and len(draw_region) == 4:
            _, _, rw, rh = draw_region
            rw, rh = max(1, int(rw)), max(1, int(rh))
            brush = int(self.config.get("brush_size", 1))
            mode = self.config.get("brush_mode", "click_once")
            if mode == "scale_coords" and brush > 1:
                # Draw fewer, larger "pixels" – downscale target grid
                tw = max(1, rw // brush)
                th = max(1, rh // brush)
                img = img.resize((tw, th), Image.Resampling.LANCZOS)
                logger.info(
                    "Resized (brush-scale) to %sx%s for brush_size=%s",
                    tw,
                    th,
                    brush,
                )
            else:
                img = img.resize((rw, rh), Image.Resampling.LANCZOS)
                logger.info("Resized image to draw region: %sx%s", rw, rh)

        np_img = np.array(img.convert("RGB"))

        # Bilateral Filtering
        if self.config.get("stray_pixel_removal_enabled", False):
            d = int(self.config.get("bilateral_filter_d", 9))
            sc = float(self.config.get("bilateral_filter_sigma_color", 75))
            ss = float(self.config.get("bilateral_filter_sigma_space", 75))
            # d must be odd and positive for OpenCV
            if d % 2 == 0:
                d += 1
            d = max(1, d)
            bgr = cv2.cvtColor(np_img, cv2.COLOR_RGB2BGR)
            filtered = cv2.bilateralFilter(bgr, d, sc, ss)
            np_img = cv2.cvtColor(filtered, cv2.COLOR_BGR2RGB)
            logger.info("Applied bilateral filter (d=%s, σc=%s, σs=%s)", d, sc, ss)

        color_space = self.config.get("quantization_color_space", "sRGB")
        features, shape = self._convert_to_color_space(np_img, color_space)

        k = max(2, min(256, int(self.config.get("k_clusters", 10))))
        method = self.config.get("quantization_method", "very_fast")
        iters = int(self.config.get("kmeans_iterations", 100))

        labels, centers = self._quantize_features(features, k, method, iters)

        # Color-tolerance merge of near-identical clusters
        tolerance = float(self.config.get("color_tolerance", 0.0))
        if tolerance > 0:
            labels, centers = self._merge_by_tolerance(
                labels, centers, tolerance, color_space
            )

        rgb_palette = self._convert_centers_to_rgb(centers, color_space)
        label_map = labels.reshape((shape[0], shape[1]))

        # Smart merge of tiny connected components
        if self.config.get("smart_merge_enabled", False):
            min_size = int(
                self.config.get(
                    "min_region_size",
                    self.config.get("smart_merge_min_pixels", 5),
                )
            )
            label_map = self._smart_merge(label_map, min_size)
            # Compact palette / labels after merges that may drop colours
            label_map, rgb_palette = self._compact_palette(label_map, rgb_palette)

        quantized_pixels = rgb_palette[label_map]
        quantized_img = Image.fromarray(quantized_pixels.astype(np.uint8), mode="RGB")

        return quantized_img, label_map, rgb_palette

    def load_preview(self, image_path: str) -> Image.Image:
        """Load + optional smart-crop for UI thumbnail (no quantize)."""
        img = Image.open(image_path)
        if self.config.get("smart_crop_enabled", True):
            return smart_crop(img)
        return img.convert("RGB")

    # ---- internals --------------------------------------------------------
    def _apply_realesrgan(
        self, img: Image.Image, esrgan_path: str, scale: int
    ) -> Image.Image:
        if not esrgan_path or not os.path.exists(esrgan_path):
            logger.warning(
                "Real-ESRGAN executable not found at %s – skipping enhancement.",
                esrgan_path,
            )
            return img

        temp_dir = tempfile.mkdtemp(prefix="hexedrawer_esrgan_")
        inp_path = os.path.join(temp_dir, "input.png")
        out_path = os.path.join(temp_dir, "output.png")

        try:
            img.save(inp_path)
            cmd = [esrgan_path, "-i", inp_path, "-o", out_path, "-s", str(scale)]
            logger.info("Running Real-ESRGAN: %s", " ".join(cmd))
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=120,
                check=False,
            )
            if res.returncode == 0 and os.path.exists(out_path):
                enhanced = Image.open(out_path).convert("RGB")
                logger.info("Real-ESRGAN upscaling complete → %s", enhanced.size)
                return enhanced
            err = res.stderr.decode("utf-8", errors="ignore")
            logger.error("Real-ESRGAN failed (code %s): %s", res.returncode, err)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error running Real-ESRGAN: %s", exc)

        return img

    def _convert_to_color_space(
        self, np_img: np.ndarray, color_space: str
    ) -> Tuple[np.ndarray, Tuple[int, int]]:
        h, w, _ = np_img.shape
        flat = np_img.reshape(-1, 3).astype(np.float64)

        if color_space == "CIELAB":
            lab = rgb2lab(np_img.astype(np.float64) / 255.0)
            features = lab.reshape(-1, 3)
        elif color_space == "Oklab":
            ok = rgb_to_oklab(np_img.astype(np.float64) / 255.0)
            features = ok.reshape(-1, 3)
        else:  # sRGB
            features = flat

        return features, (h, w)

    def _quantize_features(
        self, features: np.ndarray, k: int, method: str, iters: int
    ) -> Tuple[np.ndarray, np.ndarray]:
        n_samples = features.shape[0]
        k = min(k, n_samples)  # cannot have more clusters than samples

        # n_init kept modest for interactive latency
        if method == "very_fast":
            clf = MiniBatchKMeans(
                n_clusters=k,
                batch_size=min(1000, max(100, n_samples // 10)),
                max_iter=iters,
                n_init=3,
                random_state=42,
            )
        elif method == "kmeans++":
            clf = KMeans(
                n_clusters=k,
                init="k-means++",
                max_iter=iters,
                n_init=5,
                random_state=42,
            )
        else:  # classic
            clf = KMeans(
                n_clusters=k,
                init="random",
                max_iter=iters,
                n_init=5,
                random_state=42,
            )

        labels = clf.fit_predict(features)
        centers = clf.cluster_centers_
        return labels, centers

    def _merge_by_tolerance(
        self,
        labels: np.ndarray,
        centers: np.ndarray,
        tolerance: float,
        color_space: str,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Greedily merge cluster pairs whose centre distance is below
        *tolerance*. Distance is Euclidean in the active feature space.
        For sRGB, tolerance is interpreted on a 0-255 scale; for Oklab /
        CIELAB it is roughly ΔE-like (typical useful range 1–15).
        """
        # Scale sRGB tolerance so UI 0-100 maps onto 0-255 roughly
        if color_space == "sRGB":
            thresh = (tolerance / 100.0) * 255.0 * 0.5  # half-channel-span
        else:
            thresh = tolerance * 0.15  # mild scaling for perceptual spaces

        if thresh <= 0:
            return labels, centers

        n = centers.shape[0]
        parent = list(range(n))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                # Prefer the larger cluster as root (count later)
                parent[rb] = ra

        # Pairwise distances – k is small (≤256) so O(k²) is fine
        for i in range(n):
            for j in range(i + 1, n):
                dist = float(np.linalg.norm(centers[i] - centers[j]))
                if dist <= thresh:
                    union(i, j)

        # Build remap and new centres (mean of members)
        roots = [find(i) for i in range(n)]
        unique_roots = sorted(set(roots))
        root_to_new = {r: idx for idx, r in enumerate(unique_roots)}

        new_labels = np.array([root_to_new[roots[int(lab)]] for lab in labels])
        new_centers = np.zeros((len(unique_roots), centers.shape[1]), dtype=np.float64)
        counts = np.zeros(len(unique_roots), dtype=np.int64)
        for i, r in enumerate(roots):
            ni = root_to_new[r]
            # weight by how many pixels originally assigned to cluster i
            cnt = int(np.sum(labels == i))
            new_centers[ni] += centers[i] * max(cnt, 1)
            counts[ni] += max(cnt, 1)
        counts = np.maximum(counts, 1)
        new_centers /= counts[:, None]

        if len(unique_roots) < n:
            logger.info(
                "Color-tolerance merge: %d → %d clusters (thresh=%.3f)",
                n,
                len(unique_roots),
                thresh,
            )
        return new_labels, new_centers

    def _convert_centers_to_rgb(
        self, centers: np.ndarray, color_space: str
    ) -> np.ndarray:
        if color_space == "CIELAB":
            lab_centers = centers.reshape(1, -1, 3)
            rgb_centers = lab2rgb(lab_centers) * 255.0
            return np.clip(rgb_centers.reshape(-1, 3), 0, 255).astype(np.uint8)
        if color_space == "Oklab":
            ok_centers = centers.reshape(1, -1, 3)
            rgb_centers = oklab_to_rgb(ok_centers)
            return rgb_centers.reshape(-1, 3)
        return np.clip(centers, 0, 255).astype(np.uint8)

    def _smart_merge(self, label_map: np.ndarray, min_size: int) -> np.ndarray:
        """Reassign connected components smaller than *min_size* to neighbors."""
        try:
            import scipy.ndimage as ndimage
        except ImportError:
            logger.warning("scipy not available – smart merge skipped")
            return label_map

        merged = label_map.copy()
        unique_colors = np.unique(label_map)
        for c in unique_colors:
            mask = label_map == c
            labeled_array, num_features = ndimage.label(mask)
            for f in range(1, num_features + 1):
                comp = labeled_array == f
                size = int(np.sum(comp))
                if size < min_size:
                    dilated = ndimage.binary_dilation(comp)
                    border = dilated & (~comp)
                    neighbor_labels = label_map[border]
                    if neighbor_labels.size > 0:
                        most_common = int(np.bincount(neighbor_labels.ravel()).argmax())
                        merged[comp] = most_common
        return merged

    @staticmethod
    def _compact_palette(
        label_map: np.ndarray, rgb_palette: np.ndarray
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Remove unused palette entries and renumber labels contiguously."""
        used = np.unique(label_map)
        remap = {old: new for new, old in enumerate(used)}
        new_map = np.vectorize(remap.get)(label_map).astype(np.int32)
        new_palette = rgb_palette[used]
        return new_map, new_palette
