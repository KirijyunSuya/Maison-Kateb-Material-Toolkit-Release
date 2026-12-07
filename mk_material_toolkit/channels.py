"""Native image decoding and on-demand RGBA inspection."""
import os
import struct

import bpy
import numpy as np

CONSTANTS = {"$black": 0.0, "$white": 1.0}


def codec(path):
    if path.lower().endswith(".dds"):
        try:
            with open(path, "rb") as stream:
                header = stream.read(148)
            if header[:4] != b"DDS " or len(header) < 128:
                return "DDS header invalid"
            fourcc = header[84:88]
            if fourcc == b"DX10" and len(header) >= 148:
                return f"DDS DXGI {struct.unpack_from('<I', header, 128)[0]}"
            return f"DDS {fourcc.decode('ascii', errors='replace').strip(chr(0)) or 'RGB'}"
        except OSError:
            return "DDS"
    return os.path.splitext(path)[1].upper().lstrip(".") or "image"


def load_native(path, space=None):
    """Decode into a private image datablock; callers own it."""
    if not os.path.isfile(path):
        raise FileNotFoundError("文件未找到: " + path)
    image = None
    try:
        image = bpy.data.images.load(path, check_existing=False)
        if space:
            image.colorspace_settings.name = space
            if space == "Non-Color":
                image.alpha_mode = "CHANNEL_PACKED"
        if min(image.size) < 1 or not len(image.pixels):
            raise ValueError("无有效像素")
        return image
    except Exception as error:
        if image is not None:
            bpy.data.images.remove(image)
        raise RuntimeError(f"解码失败 ({codec(path)}): {path}: {error}") from error


def rgba(image):
    width, height = image.size
    if width < 1 or height < 1 or image.source in {"TILED", "MOVIE", "SEQUENCE"}:
        raise ValueError("请选择单张有效的静态图像")
    pixels = np.empty(width * height * 4, dtype=np.float32)
    if len(image.pixels) != pixels.size:
        raise ValueError("Blender 未提供完整 RGBA 缓冲区")
    image.pixels.foreach_get(pixels)
    return pixels.reshape(height, width, 4)


def statistics(pixels):
    stats = {}
    for index, label in enumerate("RGBA"):
        values = pixels[:, :, index]
        lo, hi = float(values.min()), float(values.max())
        stats[label] = (lo, hi, hi - lo < 0.001)
    return stats


def transform(values, invert=False, gain=1.0, normalize=False):
    if normalize:
        low, high = float(values.min()), float(values.max())
        if high > low:
            values = (values - low) / (high - low)
    if invert:
        values = 1.0 - values
    return values * gain


def gray_pixels(image, channel, *, limit=512, invert=False, gain=1.0, normalize=False):
    pixels = rgba(image)
    height, width = pixels.shape[:2]
    scale = min(1.0, limit / max(height, width)) if limit else 1.0
    new_width, new_height = max(1, round(width * scale)), max(1, round(height * scale))
    rows = np.arange(new_height) * height // new_height
    cols = np.arange(new_width) * width // new_width
    plane = pixels[:, :, "RGBA".index(channel)]
    if normalize:
        plane = transform(plane, normalize=True)
    values = transform(plane[np.ix_(rows, cols)], invert=invert, gain=gain)
    output = np.ones((new_height, new_width, 4), dtype=np.float32)
    output[:, :, :3] = values[:, :, None]
    return output


def gray_image(image, channel, **options):
    pixels = gray_pixels(image, channel, **options)
    height, width = pixels.shape[:2]
    preview = bpy.data.images.new(f"MKMT · {image.name} · {channel}", width, height,
                                  alpha=True, float_buffer=True, is_data=True)
    try:
        preview.pixels.foreach_set(pixels.ravel())
        preview.update()
    except Exception:
        bpy.data.images.remove(preview)
        raise
    return preview

