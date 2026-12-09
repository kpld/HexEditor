#
# 直接抓取指定窗口（PrintWindow，不受遮挡影响）
# 用法: capture_window.py <title-prefix> <out.png>
#
import ctypes
import struct
import sys
import zlib

user = ctypes.windll.user32
gdi = ctypes.windll.gdi32

prefix = sys.argv[1] if len(sys.argv) > 1 else "HexEditor"
out = sys.argv[2] if len(sys.argv) > 2 else "window.png"


def find_window():
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, lparam):
        if user.IsWindowVisible(hwnd):
            n = user.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                user.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.startswith(prefix):
                    found.append((hwnd, buf.value))
        return True

    user.EnumWindows(cb, 0)
    return found[0] if found else (None, None)


hwnd, title = find_window()
if not hwnd:
    print("window not found")
    sys.exit(1)

# 用简单结构避免 wintypes 依赖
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
ok = user.PrintWindow(hwnd, memdc, 2)  # PW_RENDERFULLCONTENT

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

raw = bytearray()
px = buf.raw
for i in range(0, w * h * 4, 4):
    raw += bytes([px[i + 2], px[i + 1], px[i]])


def chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def make_png(w, h, rgb):
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    scanlines = bytearray()
    stride = w * 3
    for r in range(h):
        scanlines.append(0)
        scanlines.extend(rgb[r * stride:(r + 1) * stride])
    idat = zlib.compress(bytes(scanlines), 6)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


open(out, "wb").write(make_png(w, h, raw))
print("saved", out, w, h, "printwindow=", ok, "title=", repr(title))
