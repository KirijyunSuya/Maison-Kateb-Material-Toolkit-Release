"""DDS header capabilities, deliberately separate from semantic interpretation."""
from dataclasses import dataclass
import struct


@dataclass(frozen=True)
class Layout:
    codec: str
    channels: str
    alpha: str

    @property
    def independent_alpha(self):
        return self.channels == "RGB" and self.alpha in {"4-bit", "independent"}


# Formats used by verified assets, plus other common DirectDraw encodings.
DXGI = {
    2: ("RGBA32F", "RGB", "independent"), 10: ("RGBA16F", "RGB", "independent"),
    28: ("RGBA8", "RGB", "independent"), 29: ("RGBA8 sRGB", "RGB", "independent"),
    61: ("R8", "R", "none"),
    71: ("BC1", "RGB", "punch-through"), 72: ("BC1 sRGB", "RGB", "punch-through"),
    74: ("BC2", "RGB", "4-bit"), 75: ("BC2 sRGB", "RGB", "4-bit"),
    77: ("BC3", "RGB", "independent"), 78: ("BC3 sRGB", "RGB", "independent"),
    80: ("BC4 UNORM", "R", "none"), 81: ("BC4 SNORM", "R", "none"),
    83: ("BC5 UNORM", "RG", "none"), 84: ("BC5 SNORM", "RG", "none"),
    87: ("BGRA8", "RGB", "independent"), 88: ("BGRX8", "RGB", "none"),
    91: ("BGRA8 sRGB", "RGB", "independent"), 93: ("BGRX8 sRGB", "RGB", "none"),
    95: ("BC6H UF16", "RGB", "none"), 96: ("BC6H SF16", "RGB", "none"),
    98: ("BC7", "RGB", "independent"), 99: ("BC7 sRGB", "RGB", "independent"),
}
LEGACY = {
    b"DXT1": ("BC1", "RGB", "punch-through"), b"DXT3": ("BC2", "RGB", "4-bit"),
    b"DXT5": ("BC3", "RGB", "independent"),
    b"DXT2": ("BC2 premultiplied", "RGB", "unverified"),
    b"DXT4": ("BC3 premultiplied", "RGB", "unverified"),
    b"BC4U": ("BC4 UNORM", "R", "none"), b"BC4S": ("BC4 SNORM", "R", "none"),
    b"ATI1": ("BC4 ATI1", "R", "none"),
    b"BC5U": ("BC5 UNORM", "RG", "none"), b"BC5S": ("BC5 SNORM", "RG", "none"),
    b"ATI2": ("BC5 ATI2", "RG", "none"),
}


def read_layout(path):
    with open(path, "rb") as stream:
        header = stream.read(148)
    if len(header) < 128 or header[:4] != b"DDS ":
        return Layout("invalid", "?", "unverified")
    flags = struct.unpack_from("<I", header, 80)[0]
    fourcc = header[84:88]
    if fourcc == b"DX10":
        if len(header) < 148:
            return Layout("DX10 truncated", "?", "unverified")
        code = struct.unpack_from("<I", header, 128)[0]
        name, channels, alpha = DXGI.get(code, ("unknown", "?", "unverified"))
        return Layout(f"DXGI {code} {name}", channels, alpha)
    if fourcc in LEGACY:
        name, channels, alpha = LEGACY[fourcc]
        return Layout(f"{fourcc.decode()} {name}", channels, alpha)
    if fourcc == bytes(4):
        masks = struct.unpack_from("<4I", header, 92)
        if flags & 0x40 and all(masks[:3]):
            return Layout("uncompressed RGB", "RGB",
                          "independent" if (flags & 1 and masks[3]) else "none")
        if flags & 0x20000:
            return Layout("uncompressed luminance", "R", "none")
    return Layout(repr(fourcc), "?", "unverified")


def alpha_samples(image, grid=9):
    """A small sample describes decoded values, without certifying semantic or GPU behaviour."""
    width, height = image.size
    pixels = image.pixels
    if width < 1 or height < 1 or len(pixels) != width * height * 4:
        return None
    xs = {round(i * (width - 1) / (grid - 1)) for i in range(grid)}
    ys = {round(i * (height - 1) / (grid - 1)) for i in range(grid)}
    values = [pixels[(y * width + x) * 4 + 3] for y in ys for x in xs]
    return min(values), max(values)

