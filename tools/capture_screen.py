#
# 用 ctypes 截取屏幕指定区域并保存为 PNG（纯 Python，无需第三方库）
import ctypes
import struct
import sys
import zlib

SM_CXSCREEN = 0
SM_CYSCREEN = 1

gdi = ctypes.windll.gdi32
user = ctypes.windll.user32

width = user.GetSystemMetrics(SM_CXSCREEN)
height = user.GetSystemMetrics(SM_CYSCREEN)

if len(sys.argv) > 4:
    x, y, w, h = (int(a) for a in sys.argv[1:5])
else:
    x, y, w, h = 0, 0, width, height

srcdc = gdi.CreateDCW("DISPLAY", None, None)
memdc = gdi.CreateCompatibleDC(srcdc)
bmp = gdi.CreateCompatibleBitmap(srcdc, w, h)
gdi.SelectObject(memdc, bmp)
gdi.BitBlt(memdc, 0, 0, w, h, srcdc, x, y, 0x00CC0020)  # SRCCOPY

# 读像素（BITMAPINFOHEADER 需先填充）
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
bi.biHeight = -h  # 自上而下
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0  # BI_RGB
bi.biSizeImage = w * h * 4

buf = ctypes.create_string_buffer(w * h * 4)
gdi.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bi), 0)

gdi.DeleteObject(bmp)
gdi.DeleteDC(memdc)
gdi.DeleteDC(srcdc)

# BGRA -> RGB，生成 PNG
raw = bytearray()
px = buf.raw
for i in range(0, w * h * 4, 4):
    raw += bytes([px[i + 2], px[i + 1], px[i]])  # RGB


def chunk(tag, data):
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def make_png(w, h, rgb):
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    scanlines = bytearray()
    stride = w * 3
    for r in range(h):
        scanlines.append(0)  # filter type 0
        scanlines.extend(rgb[r * stride : (r + 1) * stride])
    idat = zlib.compress(bytes(scanlines), 6)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


out = sys.argv[5] if len(sys.argv) > 5 else "capture.png"
open(out, "wb").write(make_png(w, h, raw))
print("saved", out, w, h)
