#
# 抓取指定父窗口下的子窗口（PrintWindow），并采样标题栏下方若干行的颜色
# 用法: capture_child.py <parent-title-prefix> <child-title> <out.png>
#
import ctypes
import struct
import sys
import zlib

user = ctypes.windll.user32
gdi = ctypes.windll.gdi32

parent_prefix = sys.argv[1] if len(sys.argv) > 1 else "HexEditor"
child_title = sys.argv[2] if len(sys.argv) > 2 else "数据检查器"
out = sys.argv[3] if len(sys.argv) > 3 else "child.png"


def wtitle(h):
    n = user.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    user.GetWindowTextW(h, b, n + 1)
    return b.value


parent = [0]


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def cb(h, l):
    if wtitle(h).startswith(parent_prefix):
        parent[0] = h
        return False
    return True


user.EnumWindows(cb, 0)
p = parent[0]
child = [0]


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def ccb(h, l):
    if wtitle(h) == child_title:
        child[0] = h
        return False
    return True


user.EnumChildWindows(p, ccb, 0)
hwnd = child[0]
if not hwnd:
    print("child not found")
    sys.exit(1)


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


rc = RECT()
user.GetWindowRect(hwnd, ctypes.byref(rc))
w = rc.right - rc.left
h = rc.bottom - rc.top
if w <= 0 or h <= 0:
    print("bad size")
    sys.exit(1)

hdcScreen = user.GetWindowDC(hwnd)
memdc = gdi.CreateCompatibleDC(hdcScreen)
bmp = gdi.CreateCompatibleBitmap(hdcScreen, w, h)
gdi.SelectObject(memdc, bmp)
ok = user.PrintWindow(hwnd, memdc, 2)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


bi = BITMAPINFOHEADER()
bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
bi.biWidth = w
bi.biHeight = -h
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0
bi.biSizeImage = w * h * 4

buf = ctypes.create_string_buffer(w * h * 4)
gdi.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
gdi.DeleteObject(bmp)
gdi.DeleteDC(memdc)
user.ReleaseDC(hwnd, hdcScreen)

px = buf.raw
raw = bytearray()
for i in range(0, w * h * 4, 4):
    raw += bytes([px[i + 2], px[i + 1], px[i]])


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def make_png(ww, hh, rgb):
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", ww, hh, 8, 2, 0, 0, 0)
    scanlines = bytearray()
    stride = ww * 3
    for r in range(hh):
        scanlines.append(0)
        scanlines.extend(rgb[r * stride:(r + 1) * stride])
    idat = zlib.compress(bytes(scanlines), 6)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


open(out, "wb").write(make_png(w, h, raw))
print("saved", out, w, h, "printwindow=", ok, "title=", repr(wtitle(hwnd)))

# 逐行采样（x=10 左侧空白，x=135 中间）
for y in range(0, min(50, h)):
    row = y * w * 3
    c1 = raw[row + 10 * 3: row + 10 * 3 + 3]
    c2 = raw[row + (w // 2) * 3: row + (w // 2) * 3 + 3]
    print("y=%2d  x10=(%3d,%3d,%3d)  xmid=(%3d,%3d,%3d)" %
          (y, c1[0], c1[1], c1[2], c2[0], c2[1], c2[2]))
