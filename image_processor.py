import os
import tempfile
import subprocess
import logging
import numpy as np
from PIL import Image
import cv2
from skimage.color import rgb2lab, lab2rgb
from sklearn.cluster import KMeans, MiniBatchKMeans

logger = logging.getLogger(__name__)

def rgb_to_oklab(rgb_norm):
    """Converts normalized RGB [0..1] array of shape (..., 3) to Oklab."""
    rgb_norm = np.clip(rgb_norm, 0.0, 1.0)
    linear = np.where(rgb_norm > 0.04045, ((rgb_norm + 0.055) / 1.055) ** 2.4, rgb_norm / 12.92)
    l = 0.4122214708 * linear[..., 0] + 0.5363325363 * linear[..., 1] + 0.0514459929 * linear[..., 2]
    m = 0.2119034982 * linear[..., 0] + 0.6806995451 * linear[..., 1] + 0.1073969566 * linear[..., 2]
    s = 0.0883024619 * linear[..., 0] + 0.2817188376 * linear[..., 1] + 0.6299787005 * linear[..., 2]
    l_ = np.cbrt(l)
    m_ = np.cbrt(m)
    s_ = np.cbrt(s)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return np.stack([L, a, b], axis=-1)

def oklab_to_rgb(oklab):
    """Converts Oklab array of shape (..., 3) to uint8 RGB [0..255]."""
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
    rgb = np.where(linear > 0.0031308, 1.055 * (linear ** (1.0 / 2.4)) - 0.055, 12.92 * linear)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)

class ImageProcessor:
    def __init__(self, config):
        self.config = config

    def process_image(self, image_path, draw_region=None):
        """
        Loads image, applies Real-ESRGAN (if enabled), resizes to draw_region (if provided),
        applies bilateral filter (if enabled), converts color space, quantizes via K-Means,
        and returns (quantized_pil_image, label_map, rgb_palette).
        """
        if not os.path.exists(image_path):
            raise FileNotFoundError(f"Image path not found: {image_path}")

        img = Image.open(image_path).convert("RGB")
        logger.info(f"Loaded image {image_path} with size {img.size}")

        # Real-ESRGAN Enhancement
        if self.config.get("enhancer_enabled", False):
            esrgan_path = self.config.get("realesrgan_path", "./realesrgan-ncnn-vulkan.exe")
            scale = self.config.get("enhancer_custom_scale", 2)
            img = self._apply_realesrgan(img, esrgan_path, scale)

        # Scale image to draw region if target draw region is set
        if draw_region and len(draw_region) == 4:
            _, _, w, h = draw_region
            w, h = max(1, int(w)), max(1, int(h))
            # Fit/scale to exact draw dimensions or maintain aspect within box
            img = img.resize((w, h), Image.Resampling.LANCZOS)
            logger.info(f"Resized image to match draw region dimensions: {w}x{h}")

        np_img = np.array(img)

        # Bilateral Filtering for Stray Pixel Removal
        if self.config.get("stray_pixel_removal_enabled", False):
            d = int(self.config.get("bilateral_filter_d", 9))
            sc = float(self.config.get("bilateral_filter_sigma_color", 75))
            ss = float(self.config.get("bilateral_filter_sigma_space", 75))
            bgr = cv2.cvtColor(np_img, cv2.COLOR_RGB2BGR)
            filtered_bgr = cv2.bilateralFilter(bgr, d, sc, ss)
            np_img = cv2.cvtColor(filtered_bgr, cv2.COLOR_BGR2RGB)
            logger.info("Applied bilateral filter pre-processing.")

        # Color Space Conversion
        color_space = self.config.get("quantization_color_space", "sRGB")
        features, shape = self._convert_to_color_space(np_img, color_space)

        # Quantization (K-Means)
        k = max(2, min(256, int(self.config.get("k_clusters", 10))))
        method = self.config.get("quantization_method", "very_fast")
        iters = int(self.config.get("kmeans_iterations", 100))

        labels, centers = self._quantize_features(features, k, method, iters)

        # Convert cluster centers back to RGB palette
        rgb_palette = self._convert_centers_to_rgb(centers, color_space)

        label_map = labels.reshape((shape[0], shape[1]))

        # Reconstruct quantized preview image
        quantized_pixels = rgb_palette[label_map]
        quantized_img = Image.fromarray(quantized_pixels.astype(np.uint8))

        return quantized_img, label_map, rgb_palette

    def _apply_realesrgan(self, img, esrgan_path, scale):
        if not os.path.exists(esrgan_path):
            logger.warning(f"Real-ESRGAN executable not found at {esrgan_path}. Skipping enhancement.")
            return img

        temp_dir = tempfile.mkdtemp()
        inp_path = os.path.join(temp_dir, "input.png")
        out_path = os.path.join(temp_dir, "output.png")

        try:
            img.save(inp_path)
            cmd = [esrgan_path, "-i", inp_path, "-o", out_path, "-s", str(scale)]
            logger.info(f"Running Real-ESRGAN: {' '.join(cmd)}")
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            if res.returncode == 0 and os.path.exists(out_path):
                enhanced_img = Image.open(out_path).convert("RGB")
                logger.info("Real-ESRGAN upscaling complete.")
                return enhanced_img
            else:
                logger.error(f"Real-ESRGAN failed with code {res.returncode}: {res.stderr.decode('utf-8', errors='ignore')}")
        except Exception as e:
            logger.error(f"Error running Real-ESRGAN: {e}")

        return img

    def _convert_to_color_space(self, np_img, color_space):
        h, w, _ = np_img.shape
        flat = np_img.reshape(-1, 3).astype(np.float32)

        if color_space == "CIELAB":
            lab = rgb2lab(np_img / 255.0)
            features = lab.reshape(-1, 3)
        elif color_space == "Oklab":
            ok = rgb_to_oklab(np_img / 255.0)
            features = ok.reshape(-1, 3)
        else:  # sRGB
            features = flat

        return features, (h, w)

    def _quantize_features(self, features, k, method, iters):
        if method == "very_fast":
            clf = MiniBatchKMeans(n_clusters=k, batch_size=1000, max_iter=iters, random_state=42)
        elif method == "kmeans++":
            clf = KMeans(n_clusters=k, init="k-means++", max_iter=iters, random_state=42)
        else:  # classic
            clf = KMeans(n_clusters=k, init="random", max_iter=iters, random_state=42)

        labels = clf.fit_predict(features)
        centers = clf.cluster_centers_
        return labels, centers

    def _convert_centers_to_rgb(self, centers, color_space):
        if color_space == "CIELAB":
            lab_centers = centers.reshape(1, -1, 3)
            rgb_centers = lab2rgb(lab_centers) * 255.0
            return np.clip(rgb_centers.reshape(-1, 3), 0, 255).astype(np.uint8)
        elif color_space == "Oklab":
            ok_centers = centers.reshape(1, -1, 3)
            rgb_centers = oklab_to_rgb(ok_centers)
            return rgb_centers.reshape(-1, 3)
        else:  # sRGB
            return np.clip(centers, 0, 255).astype(np.uint8)
