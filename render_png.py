#!/usr/bin/env python3
"""Rasterize the 4 Dec 2026 world-day brief with FreeType and write a PNG."""

from __future__ import annotations

import ctypes
import struct
import zlib
from pathlib import Path

W, H = 1024, 1024
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"

INK = (26, 20, 12)
RED = (122, 29, 29)
PAPER = (243, 234, 214)
CARD = (255, 250, 240)


class FT_FaceRec(ctypes.Structure):
    _fields_ = [
        ("num_faces", ctypes.c_long),
        ("face_index", ctypes.c_long),
        ("face_flags", ctypes.c_long),
        ("style_flags", ctypes.c_long),
        ("num_glyphs", ctypes.c_long),
        ("family_name", ctypes.c_char_p),
        ("style_name", ctypes.c_char_p),
        ("num_fixed_sizes", ctypes.c_int),
        ("available_sizes", ctypes.c_void_p),
        ("num_charmaps", ctypes.c_int),
        ("charmaps", ctypes.c_void_p),
        ("generic_data", ctypes.c_void_p),
        ("generic_finalizer", ctypes.c_void_p),
        ("bbox", ctypes.c_long * 4),
        ("units_per_EM", ctypes.c_ushort),
        ("ascender", ctypes.c_short),
        ("descender", ctypes.c_short),
        ("height", ctypes.c_short),
        ("max_advance_width", ctypes.c_short),
        ("max_advance_height", ctypes.c_short),
        ("underline_position", ctypes.c_short),
        ("underline_thickness", ctypes.c_short),
        ("glyph", ctypes.c_void_p),
    ]


class FT_Bitmap(ctypes.Structure):
    _fields_ = [
        ("rows", ctypes.c_uint),
        ("width", ctypes.c_uint),
        ("pitch", ctypes.c_int),
        ("buffer", ctypes.POINTER(ctypes.c_ubyte)),
        ("num_grays", ctypes.c_ushort),
        ("pixel_mode", ctypes.c_ubyte),
        ("palette_mode", ctypes.c_ubyte),
        ("palette", ctypes.c_void_p),
    ]


class FT_GlyphSlotRec(ctypes.Structure):
    _fields_ = [
        ("library", ctypes.c_void_p),
        ("face", ctypes.c_void_p),
        ("next", ctypes.c_void_p),
        ("glyph_index", ctypes.c_uint),
        ("generic", ctypes.c_void_p * 2),
        ("metrics", ctypes.c_long * 8),
        ("linearHoriAdvance", ctypes.c_long),
        ("linearVertAdvance", ctypes.c_long),
        ("advance_x", ctypes.c_long),
        ("advance_y", ctypes.c_long),
        ("format", ctypes.c_int),
        ("bitmap", FT_Bitmap),
        ("bitmap_left", ctypes.c_int),
        ("bitmap_top", ctypes.c_int),
    ]


FT = ctypes.CDLL("libfreetype.so.6")
FT.FT_Init_FreeType.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
FT.FT_New_Face.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)]
FT.FT_Set_Pixel_Sizes.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
FT.FT_Load_Char.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int32]
FT_LOAD_RENDER = 4

_lib = ctypes.c_void_p()
if FT.FT_Init_FreeType(ctypes.byref(_lib)) != 0:
    raise SystemExit("FT_Init_FreeType failed")

_faces: dict[str, ctypes.c_void_p] = {}


def face(path: str) -> ctypes.c_void_p:
    if path not in _faces:
        f = ctypes.c_void_p()
        if FT.FT_New_Face(_lib, path.encode(), 0, ctypes.byref(f)) != 0:
            raise SystemExit("FT_New_Face failed: " + path)
        _faces[path] = f
    return _faces[path]


def fill(px: bytearray, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int]) -> None:
    x0 = max(0, x0)
    y0 = max(0, y0)
    x1 = min(W, x1)
    y1 = min(H, y1)
    r, g, b = rgb
    row = bytearray([r, g, b]) * (x1 - x0)
    for y in range(y0, y1):
        off = (y * W + x0) * 3
        px[off : off + len(row)] = row


def rect(px: bytearray, x0: int, y0: int, x1: int, y1: int, rgb: tuple[int, int, int], t: int = 2) -> None:
    fill(px, x0, y0, x1, y0 + t, rgb)
    fill(px, x0, y1 - t, x1, y1, rgb)
    fill(px, x0, y0, x0 + t, y1, rgb)
    fill(px, x1 - t, y0, x1, y1, rgb)


def blit_glyph(px: bytearray, slot, x: int, y: int, rgb: tuple[int, int, int]) -> None:
    bmp = slot.bitmap
    if not bmp.buffer:
        return
    rows, width, pitch = bmp.rows, bmp.width, bmp.pitch
    buf = ctypes.cast(bmp.buffer, ctypes.POINTER(ctypes.c_ubyte * (pitch * rows))).contents
    r, g, b = rgb
    left, top = slot.bitmap_left, slot.bitmap_top
    for gy in range(rows):
        py = y - top + gy
        if py < 0 or py >= H:
            continue
        for gx in range(width):
            a = buf[gy * pitch + gx]
            if a == 0:
                continue
            px_x = x + left + gx
            if px_x < 0 or px_x >= W:
                continue
            off = (py * W + px_x) * 3
            ia = 255 - a
            px[off] = (px[off] * ia + r * a) // 255
            px[off + 1] = (px[off + 1] * ia + g * a) // 255
            px[off + 2] = (px[off + 2] * ia + b * a) // 255


def text(
    px: bytearray,
    s: str,
    x: int,
    y: int,
    size: int,
    font: str,
    rgb: tuple[int, int, int],
    max_w: int | None = None,
) -> int:
    f = face(font)
    FT.FT_Set_Pixel_Sizes(f, 0, size)
    rec = ctypes.cast(f, ctypes.POINTER(FT_FaceRec)).contents
    slot = ctypes.cast(rec.glyph, ctypes.POINTER(FT_GlyphSlotRec)).contents
    pen = x
    for ch in s:
        if FT.FT_Load_Char(f, ord(ch), FT_LOAD_RENDER) != 0:
            continue
        if max_w is not None and pen + (slot.advance_x >> 6) > x + max_w:
            break
        blit_glyph(px, slot, pen, y, rgb)
        pen += slot.advance_x >> 6
    return pen


def wrap(
    px: bytearray,
    s: str,
    x: int,
    y: int,
    size: int,
    font: str,
    rgb: tuple[int, int, int],
    max_w: int,
    leading: int,
) -> int:
    f = face(font)
    FT.FT_Set_Pixel_Sizes(f, 0, size)
    rec = ctypes.cast(f, ctypes.POINTER(FT_FaceRec)).contents
    slot = ctypes.cast(rec.glyph, ctypes.POINTER(FT_GlyphSlotRec)).contents
    words = s.split()
    line: list[str] = []
    cy = y

    def width_of(parts: list[str]) -> int:
        w = 0
        for i, p in enumerate(parts):
            chunk = p if i == 0 else " " + p
            for ch in chunk:
                if FT.FT_Load_Char(f, ord(ch), 0) != 0:
                    continue
                w += slot.advance_x >> 6
        return w

    def flush() -> None:
        nonlocal cy, line
        if line:
            text(px, " ".join(line), x, cy, size, font, rgb, max_w)
            cy += leading
            line = []

    for w in words:
        trial = line + [w]
        if line and width_of(trial) > max_w:
            flush()
        line.append(w)
    flush()
    return cy


def write_png(path: Path, px: bytearray) -> None:
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw.extend(px[y * stride : (y + 1) * stride])
    compressed = zlib.compress(bytes(raw), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(data, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")
    path.write_bytes(png)


def main() -> None:
    px = bytearray([PAPER[0], PAPER[1], PAPER[2]]) * (W * H)
    fill(px, 0, 0, W, H, PAPER)

    text(px, "WORLD DAY", 32, 48, 18, SANS_B, RED)
    text(px, "Friday 4 December 2026", 32, 118, 54, SERIF_B, INK)
    text(px, "ONE-DAY WORLD NEWS BRIEF", 32, 158, 20, SANS_B, INK)
    fill(px, 32, 176, 992, 182, INK)

    cards = [
        ("STRAIT OF HORMUZ", "Iran hits ships and US drones",
         "Fighting at summer-high intensity. CENTCOM says 163 vessels turned from Iranian ports. Bessent: US pressure has halted Iran oil trade."),
        ("KYIV", "Russia strikes a shopping centre",
         "Third consecutive day of attacks. Ukrainian authorities: five killed, 19 to hospital after the mall and other sites were hit."),
        ("GAZA", "UN force of 500 expected",
         "A UN-mandated stabilisation force of about 500 troops from several countries is expected to deploy within two months."),
        ("HORN OF AFRICA", "UN warns of famine risk",
         "Secretary-General Guterres seeks $2.8 billion to prevent hunger as climate shocks and food prices threaten millions."),
        ("DR CONGO", "Ebola models warn of spread",
         "Nature Health models say the outbreak could reach 11 countries, including South Sudan, Burundi and the Central African Republic."),
        ("CLIMATE", "Record El Nino set to peak",
         "WMO says the strongest El Nino on record is expected to peak in December and January, with effects lasting into 2027."),
    ]

    cols, rows = 2, 3
    x0, y0 = 32, 198
    gap = 14
    cw = (992 - 32 - gap) // 2
    ch = (948 - 198 - 2 * gap) // 3
    for i, (place, head, body) in enumerate(cards):
        c, r = i % cols, i // cols
        x = x0 + c * (cw + gap)
        y = y0 + r * (ch + gap)
        fill(px, x, y, x + cw, y + ch, CARD)
        rect(px, x, y, x + cw, y + ch, INK, 3)
        text(px, place, x + 16, y + 28, 15, SANS_B, RED)
        wrap(px, head, x + 16, y + 64, 24, SERIF_B, INK, cw - 32, 28)
        wrap(px, body, x + 16, y + 128, 16, SERIF, INK, cw - 32, 22)

    fill(px, 32, 968, 992, 972, INK)
    text(px, "As reported 4 December 2026. Events of this day, named on the page. Type only.", 32, 998, 14, SANS, INK)

    out = Path("/home/jason/money-tracker/work/news-image-20261204/bot/entry.png")
    write_png(out, px)
    print("wrote", out, "bytes", out.stat().st_size)


if __name__ == "__main__":
    main()
