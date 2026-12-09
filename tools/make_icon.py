#
# 生成应用图标：深蓝圆角方块 + 白色 "0x" + 三条彩色数据条
# 输出 uires/image/app_icon.ico（含 16x16 / 32x32 两种尺寸）
import struct
import zlib

# 5x7 点阵字体（0 和 x）
GLYPHS = {
    "0": [
        "01110",
        "10001",
        "10011",
        "10101",
        "11001",
        "10001",
        "01110",
    ],
    "x": [
        "00000",
        "10001",
        "01010",
        "00100",
        "01010",
        "10001",
        "00000",
    ],
}


def draw(size):
    px = [[(0, 0, 0, 0) for _ in range(size)] for _ in range(size)]
    s = size / 32.0

    def put(x, y, c):
        if 0 <= x < size and 0 <= y < size:
            px[y][x] = c

    def rect(x0, y0, x1, y1, c):
        for y in range(int(y0), int(y1)):
            for x in range(int(x0), int(x1)):
                put(x, y, c)

    # 圆角背景
    bg = (31, 56, 100, 255)  # 深蓝
    r = max(2, int(5 * s))
    rect(0, 0, size, size, (0, 0, 0, 0))
    for y in range(size):
        for x in range(size):
            dx = min(x, size - 1 - x)
            dy = min(y, size - 1 - y)
            if dx >= r or dy >= r:
                put(x, y, bg)
            else:
                ddx = r - dx
                ddy = r - dy
                if ddx * ddx + ddy * ddy <= r * r:
                    put(x, y, bg)

    # 内面板
    rect(3 * s, 3 * s, size - 3 * s, size - 3 * s, (247, 249, 252, 255))

    # "0x" 文字
    gw, gh = 5, 7
    scale = max(1, int(2 * s))
    text_w = gw * scale * 2 + scale
    text_h = gh * scale
    ox = (size - text_w) // 2
    oy = int(5 * s)
    for idx, ch in enumerate("0x"):
        for gy, row in enumerate(GLYPHS[ch]):
            for gx, v in enumerate(row):
                if v == "1":
                    rect(ox + idx * (gw + 1) * scale + gx * scale,
                         oy + gy * scale,
                         ox + idx * (gw + 1) * scale + (gx + 1) * scale,
                         oy + (gy + 1) * scale,
                         (31, 56, 100, 255))

    # 三条数据条
    colors = [(0x2E, 0x86, 0xD6), (0x2E, 0xA0, 0x6A), (0xD9, 0x7A, 0x2B)]
    y = int(20 * s)
    for i, c in enumerate(colors):
        rect(6 * s, y, size - 6 * s - (i * 4 * s), y + max(2, int(2.5 * s)), c + (255,))
        y += max(3, int(3.5 * s))

    return px


def png_bytes(px):
    size = len(px)
    raw = bytearray()
    for row in px:
        raw.append(0)
        for (r, g, b, a) in row:
            raw.extend((r, g, b, a))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(
            ">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # RGBA
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def build_ico(sizes):
    images = [(s, png_bytes(draw(s))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    data = b""
    for s, png in images:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        data += png
    return header + entries + data


if __name__ == "__main__":
    ico = build_ico([16, 32])
    open(r"D:\WorkBuddyAIProjects\HexEditor\uires\image\app_icon.ico", "wb").write(ico)
    # 同时导出一张 32x32 的 png，便于预览
    open(r"D:\WorkBuddyAIProjects\HexEditor\uires\image\app_icon.png", "wb").write(png_bytes(draw(32)))
    print("icon written", len(ico), "bytes")
