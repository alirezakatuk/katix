"""Generates the PWA icons (pure Python, no dependencies): rounded gradient square with a stylised K. Run: python3 tools/make_icons.py"""
import math, os, struct, zlib

OUT = os.path.join(os.path.dirname(__file__), "..", "app", "katix", "web", "icons")


def png(path, size, maskable=False):
    pad = 0 if maskable else size * 0.06
    r = size * (0.0 if maskable else 0.22)
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            # rounded-rect mask
            dx = max(pad + r - x, 0, x - (size - pad - r)); dy = max(pad + r - y, 0, y - (size - pad - r))
            inside = pad <= x < size - pad and pad <= y < size - pad and math.hypot(dx, dy) <= r + 0.5
            if not inside:
                row += bytes([0, 0, 0, 0]); continue
            t = (x + y) / (2 * size)
            R, G, B = int(110 + (155 - 110) * t), int(168 + (140 - 168) * t), 255            # #6ea8ff -> #9b8cff
            # the K: vertical bar + two diagonals
            u, v = x / size, y / size
            bar = 0.30 <= u <= 0.40 and 0.22 <= v <= 0.78
            d1 = abs((v - 0.50) - (-(u - 0.40) * 1.25)) < 0.055 and 0.40 <= u <= 0.72 and v <= 0.52
            d2 = abs((v - 0.50) - ((u - 0.40) * 1.25)) < 0.055 and 0.40 <= u <= 0.72 and v >= 0.48
            if bar or d1 or d2:
                R, G, B = 14, 19, 32
            row += bytes([R, G, B, 255])
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    open(path, "wb").write(data)


def mono(path, size):
    """White K silhouette on transparent: Android notification badge / monochrome icon."""
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            u, v = x / size, y / size
            bar = 0.26 <= u <= 0.38 and 0.18 <= v <= 0.82
            d1 = abs((v - 0.50) - (-(u - 0.38) * 1.25)) < 0.07 and 0.38 <= u <= 0.78 and v <= 0.53
            d2 = abs((v - 0.50) - ((u - 0.38) * 1.25)) < 0.07 and 0.38 <= u <= 0.78 and v >= 0.47
            row += bytes([255, 255, 255, 255 if (bar or d1 or d2) else 0])
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def splash(path, w, h):
    """iOS launch screen: deep background with the logo mark centred (flat colours compress to a few KB)."""
    bg = (11, 15, 23)
    side = int(min(w, h) * 0.22)
    x0, y0 = (w - side) // 2, (h - side) // 2
    rows = []
    for y in range(h):
        row = bytearray([0])
        if y < y0 or y >= y0 + side:
            row += bytes(bg) * w
        else:
            row += bytes(bg) * x0
            for x in range(side):
                u, v = x / side, (y - y0) / side
                dx = max(0.22 - u, 0, u - 0.78); dy = max(0.22 - v, 0, v - 0.78)
                inside = math.hypot(dx, dy) <= 0.0 + 0.001 or (0.0 <= u <= 1 and 0.0 <= v <= 1 and math.hypot(max(0.22 - u, 0, u - 0.78), max(0.22 - v, 0, v - 0.78)) <= 0.22)
                if not inside:
                    row += bytes(bg); continue
                t = (u + v) / 2
                col = (int(110 + 45 * t), int(168 - 28 * t), 255)
                bar = 0.30 <= u <= 0.40 and 0.22 <= v <= 0.78
                d1 = abs((v - 0.50) + (u - 0.40) * 1.25) < 0.055 and 0.40 <= u <= 0.72 and v <= 0.52
                d2 = abs((v - 0.50) - (u - 0.40) * 1.25) < 0.055 and 0.40 <= u <= 0.72 and v >= 0.48
                row += bytes((14, 19, 32) if (bar or d1 or d2) else col)
            row += bytes(bg) * (w - x0 - side)
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


os.makedirs(OUT, exist_ok=True)
png(os.path.join(OUT, "icon-192.png"), 192)
png(os.path.join(OUT, "icon-512.png"), 512)
png(os.path.join(OUT, "icon-maskable-512.png"), 512, True)
png(os.path.join(OUT, "apple-touch-icon.png"), 180, True)
png(os.path.join(OUT, "favicon-32.png"), 32)
mono(os.path.join(OUT, "badge-96.png"), 96)
mono(os.path.join(OUT, "icon-monochrome-512.png"), 512)
for w, h in ((750, 1334), (1125, 2436), (1170, 2532), (1179, 2556), (1284, 2778), (1290, 2796)):
    splash(os.path.join(OUT, f"splash-{w}x{h}.png"), w, h)
print("icons written")
