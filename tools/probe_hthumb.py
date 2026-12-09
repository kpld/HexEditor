"""HexEditor 水平滚动条滑块宽度验证（针对 4096 字节/行 的"成点"问题）。

不依赖 PIL：直接对 PrintWindow 抓到的 BGRA 缓冲做像素分析。
静止态下 DrawOverlayScroll 只画滑块胶囊（轨道不填充），所以检测"非背景的横向
长条"即可拿到滑块水平长度（与位置无关，无需滚动）。
"""
import ctypes, ctypes.wintypes as wt, sys, time, subprocess, os
from collections import Counter

u = ctypes.windll.user32; g = ctypes.windll.gdi32
PW_RENDERFULLCONTENT = 0x00000002
EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
OUT = r"D:\WorkBuddyAIProjects\HexEditor\_ov"
os.makedirs(OUT, exist_ok=True)


class BH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class BI(ctypes.Structure):
    _fields_ = [("bmiHeader", BH), ("bmiColors", wt.DWORD * 3)]


def find_by_pid(pid, to=15):
    end = time.time() + to
    while time.time() < end:
        res = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if not u.IsWindowVisible(h):
                return True
            wpid = wt.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(wpid))
            if wpid.value == pid and u.GetWindowTextLengthW(h) > 0:
                res.append(h)
            return True

        u.EnumWindows(cb, 0)
        if res:
            return res[0]
        time.sleep(0.3)
    return None


def grab(hwnd):
    r = wt.RECT(); u.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    sc = u.GetDC(0); mdc = g.CreateCompatibleDC(sc)
    bmp = g.CreateCompatibleBitmap(sc, w, h); g.SelectObject(mdc, bmp)
    if not u.PrintWindow(hwnd, mdc, PW_RENDERFULLCONTENT):
        g.BitBlt(mdc, 0, 0, w, h, sc, r.left, r.top, 0x00CC0020)
    bi = BI(); bi.bmiHeader.biSize = ctypes.sizeof(BH)
    bi.bmiHeader.biWidth = w; bi.bmiHeader.biHeight = -h
    bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(0, sc)
    return w, h, bytes(buf)


def save_bmp(path, w, h, buf):
    """24-bit BMP from BGRA buffer (no PIL)."""
    import struct
    row_bytes = (w * 3 + 3) & ~3
    pad = row_bytes - w * 3
    pixels = bytearray()
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            b, g_, r = buf[i], buf[i+1], buf[i+2]
            pixels += bytes((r, g_, b))
        pixels += b'\x00' * pad
    fh = 14
    ih = 40
    size = fh + ih + len(pixels)
    with open(path, 'wb') as f:
        f.write(b'BM')
        f.write(struct.pack('<I', size))
        f.write(b'\x00\x00\x00\x00')
        f.write(struct.pack('<I', fh + ih))
        f.write(struct.pack('<I', ih))
        f.write(struct.pack('<i', w))
        f.write(struct.pack('<i', -h))
        f.write(struct.pack('<H', 1))
        f.write(struct.pack('<H', 24))
        f.write(struct.pack('<I', 0))
        f.write(struct.pack('<I', len(pixels)))
        f.write(struct.pack('<I', 2835))
        f.write(struct.pack('<I', 2835))
        f.write(struct.pack('<I', 0))
        f.write(struct.pack('<I', 0))
        f.write(bytes(pixels))


def bbox(buf, w, h):
    """返回非零 alpha/颜色的包围盒（用于裁剪黑边），这里窗口无透明，直接用全幅。"""
    return 0, 0, w, h


# 启动：HEX_BPR=4096，打开测试文件
env = dict(os.environ); env["HEX_BPR"] = "4096"
fpath = os.path.abspath(os.path.join(os.path.dirname(EXE), "..", "tools", "_test_1mb.bin"))
p = subprocess.Popen([EXE, fpath], cwd=os.path.dirname(EXE), env=env)
try:
    hwnd = find_by_pid(p.pid)
    if not hwnd:
        print("NO_WINDOW"); sys.exit(1)
    time.sleep(2.0)
    w, h, buf = grab(hwnd)
    save_bmp(os.path.join(OUT, "hthumb.bmp"), w, h, buf)
    print("window=%dx%d" % (w, h))

    def px(x, y):
        i = (y * w + x) * 4
        return (buf[i], buf[i+1], buf[i+2])  # B,G,R

    # 背景色众数（抽样）
    samp = [px((x*7) % w, (y*13) % h) for x in range(0, w, 17) for y in range(0, h, 17)]
    bg = Counter(samp).most_common(1)[0][0]
    print("bg=", bg)

    def diff(c):
        return max(abs(c[0]-bg[0]), abs(c[1]-bg[1]), abs(c[2]-bg[2]))

    # 底部 60px 逐行扫描横向连续段
    band_top = h - 60
    best_len = 0
    best_rows = []
    for y in range(band_top, h):
        x = 0
        while x < w:
            if diff(px(x, y)) > 35:
                x2 = x
                while x2 < w and diff(px(x2, y)) > 35:
                    x2 += 1
                run = x2 - x
                if run > 4 and run < 0.85 * w:
                    if run > best_len:
                        best_len = run; best_rows = [y]
                    elif run == best_len:
                        best_rows.append(y)
                x = x2
            else:
                x += 1
    print("HSB thumb horizontal length ~= %d px  (rows %s)" % (best_len, best_rows[:8]))
    print("approx track width (window) = %d px -> thumb/track = %.1f%%" % (w, 100.0*best_len/w))
    print("FINAL alive=%s" % (p.poll() is None))
finally:
    if p.poll() is None:
        p.terminate()
