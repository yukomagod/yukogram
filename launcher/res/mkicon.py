"""Значок Yukogram: светлая граненая буква Y на графитовом круге.

Рисует геометрию из web/logo.svg без внешних библиотек (только стандартный Python) и пишет
    app/yukogram/web/icon-64.png   и   launcher/res/yukogram.ico
Запуск (из корня репозитория):  python launcher/res/mkicon.py [preview.png]
Если меняешь фигуры — меняй и app/yukogram/web/logo.svg: это та же геометрия (viewBox 256×256).
Размеры .ico и формат записей — как раньше: 16…128 в BMP/DIB 32 бита, 256 в PNG.
"""
from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

CIRCLE = (128.0, 128.0, 124.0, (0x2C, 0x2F, 0x3A))
POLYS = [  # по порядку из logo.svg, всё без градиентов
    ([(128, 224.1), (107.98, 124), (128, 124)], (255, 255, 255)),   # ножка идёт первой и заходит под лопасти — стык без щели
    ([(128, 224.1), (128, 124), (148.02, 124)], (0xC9, 0xCC, 0xD8)),
    ([(66, 50.5), (109.4, 140.4), (123.35, 129.55)], (255, 255, 255)),
    ([(66, 50.5), (123.35, 129.55), (137.3, 118.7)], (0xC9, 0xCC, 0xD8)),
    ([(190, 50.5), (146.6, 140.4), (132.65, 129.55)], (0xC9, 0xCC, 0xD8)),
    ([(190, 50.5), (132.65, 129.55), (118.7, 118.7)], (255, 255, 255)),
]
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
THICKEN_UP_TO = 24   # на мелких размерах лопасти буквы чуть утолщаем
THICKEN_PX = 0.3     # на столько пикселей в каждую сторону


def _inside(p, tri):
    (x, y), (a, b, c) = p, tri
    d1 = (x - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (y - b[1])
    d2 = (x - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (y - c[1])
    d3 = (x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def _dist_seg(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _hit(p, tri, grow):
    if _inside(p, tri):
        return True
    return grow > 0 and any(_dist_seg(p, tri[i], tri[(i + 1) % 3]) <= grow for i in range(3))


def render(size: int) -> list[tuple[int, int, int, int]]:
    """RGBA построчно сверху вниз, без предумножения; вне круга прозрачно."""
    ss = 8 if size <= 64 else 4
    k = 256.0 / (size * ss)
    grow = THICKEN_PX * 256.0 / size if size <= THICKEN_UP_TO else 0.0
    cx, cy, cr, ccol = CIRCLE
    out = []
    for py in range(size):
        for px in range(size):
            r = g = b = n = 0
            for sy in range(ss):
                y = (py * ss + sy + 0.5) * k
                for sx in range(ss):
                    x = (px * ss + sx + 0.5) * k
                    if (x - cx) ** 2 + (y - cy) ** 2 > cr * cr:
                        continue
                    col = ccol
                    for tri, c in POLYS:
                        if _hit((x, y), tri, grow):
                            col = c
                    r += col[0]; g += col[1]; b += col[2]; n += 1
            total = ss * ss
            if n == 0:
                out.append((0, 0, 0, 0))
            else:
                out.append((round(r / n), round(g / n), round(b / n), round(255 * n / total)))
    return out


def png(size_w: int, size_h: int, px: list[tuple[int, int, int, int]]) -> bytes:
    raw = b"".join(b"\0" + b"".join(bytes(p) for p in px[y * size_w:(y + 1) * size_w]) for y in range(size_h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size_w, size_h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib(size: int, px: list[tuple[int, int, int, int]]) -> bytes:
    """Запись .ico в формате BMP: заголовок, пиксели BGRA снизу вверх, маска AND."""
    head = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    body = b"".join(bytes((p[2], p[1], p[0], p[3])) for y in range(size - 1, -1, -1) for p in px[y * size:(y + 1) * size])
    stride = (size + 31) // 32 * 4
    mask = b""
    for y in range(size - 1, -1, -1):
        row = bytearray(stride)
        for x in range(size):
            if px[y * size + x][3] == 0:
                row[x // 8] |= 0x80 >> (x % 8)
        mask += bytes(row)
    return head + body + mask


def ico(images: list[tuple[int, bytes]]) -> bytes:
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for size, data in images:
        out += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(d for _, d in images)


def main() -> None:
    renders = {s: render(s) for s in sorted(set(ICO_SIZES + [64]))}
    (ROOT / "app/yukogram/web/icon-64.png").write_bytes(png(64, 64, renders[64]))
    images = [(s, png(s, s, renders[s]) if s >= 256 else dib(s, renders[s])) for s in ICO_SIZES]
    (HERE / "yukogram.ico").write_bytes(ico(images))
    print("icon-64.png, yukogram.ico:", ", ".join(str(s) for s in ICO_SIZES))
    if len(sys.argv) > 1:
        preview(Path(sys.argv[1]), renders)


def preview(path: Path, renders: dict) -> None:
    """Контрольный лист: 256/64/32/24/16 на светлой и тёмной полосе и увеличенные мелкие размеры."""
    shown = [256, 64, 32, 24, 16]
    pad = 20
    W = max(sum(shown) + pad * (len(shown) + 1), 2 * (sum(s * k for s, k in [(16, 8), (24, 6), (32, 4)]) + 4 * pad))
    strip = 256 + 2 * pad
    mag = [(16, 8), (24, 6), (32, 4)]
    magh = 32 * 4 + 2 * pad
    H = 2 * strip + magh
    buf = [[(0, 0, 0, 255)] * W for _ in range(H)]

    def blit(img, size, x0, y0, bg, scale=1):
        for y in range(size * scale):
            for x in range(size * scale):
                r, g, b, a = img[(y // scale) * size + x // scale]
                buf[y0 + y][x0 + x] = tuple((c * a + bc * (255 - a)) // 255 for c, bc in zip((r, g, b), bg)) + (255,)

    for i, bg in enumerate([(244, 245, 248), (24, 25, 30)]):
        for y in range(strip):
            buf[i * strip + y] = [bg + (255,)] * W
        x = pad
        for s in shown:
            blit(renders[s], s, x, i * strip + pad + (256 - s) // 2, bg)
            x += s + pad
    for y in range(magh):
        buf[2 * strip + y] = [(244, 245, 248, 255)] * (W // 2) + [(24, 25, 30, 255)] * (W - W // 2)
    x = pad
    for s, sc in mag:
        blit(renders[s], s, x, 2 * strip + pad, (244, 245, 248), sc)
        x += s * sc + pad
    x = W // 2 + pad
    for s, sc in mag:
        blit(renders[s], s, x, 2 * strip + pad, (24, 25, 30), sc)
        x += s * sc + pad
    path.write_bytes(png(W, H, [p for row in buf for p in row]))


if __name__ == "__main__":
    main()
