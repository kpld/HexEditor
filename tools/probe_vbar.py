"""验证 25GB 稀疏文件 @ bpr=8 下纵向滚动条是否出现（之前的 bug：total>INT_MAX
导致 nMax 溢出成负数、SbThumb 返回空、静止态啥都不画 -> 纵向条"消失"）。

检测：静止态下只有滑块胶囊被画（轨道不填充）。在右缘竖带里找竖向连续的非背景灰
色段 = 纵向滑块；在底缘横带里找横向连续段 = 横向滑块。
"""
import ctypes, ctypes.wintypes as wt, sys, time, subprocess, os
from collections import Counter

u = ctypes.windll.user32; g = ctypes.windll.gdi32
PW = 0x00000002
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


def find_by_pid(pid, to=20):
    end = time.time() + to
    while time.time() < end:
        res = []
        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if not u.IsWindowVisible(h):
                return True
            wpid = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(wpid))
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
    if not u.PrintWindow(hwnd, mdc, PW):
        g.BitBlt(mdc, 0, 0, w, h, sc, r.left, r.top, 0x00CC0020)
    bi = BI(); bi.bmiHeader.biSize = ctypes.sizeof(BH)
    bi.bmiHeader.biWidth = w; bi.bmiHeader.biHeight = -h
    bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(0, sc)
    return w, h, bytes(buf)


def save_bmp(path, w, h, buf):
    import struct
    row_bytes = (w * 3 + 3) & ~3
    pad = row_bytes - w * 3
    px = bytearray()
    for y in range(h):
        for x in range(w):
            i = (y * w + x) * 4
            px += bytes((buf[i+2], buf[i+1], buf[i]))
        px += b'\x00' * pad
    size = 14 + 40 + len(px)
    with open(path, 'wb') as f:
        f.write(b'BM'); f.write(struct.pack('<I', size)); f.write(b'\x00\x00\x00\x00')
        f.write(struct.pack('<I', 54)); f.write(struct.pack('<I', 40))
        f.write(struct.pack('<i', w)); f.write(struct.pack('<i', -h))
        f.write(struct.pack('<H', 1)); f.write(struct.pack('<H', 24))
        f.write(struct.pack('<I', 0)); f.write(struct.pack('<I', len(px)))
        f.write(struct.pack('<I', 2835)); f.write(struct.pack('<I', 2835))
        f.write(struct.pack('<I', 0)); f.write(struct.pack('<I', 0))
        f.write(bytes(px))


def px(buf, w, x, y):
    i = (y * w + x) * 4
    return (buf[i], buf[i+1], buf[i+2])


def diff(c, bg):
    return max(abs(c[0]-bg[0]), abs(c[1]-bg[1]), abs(c[2]-bg[2]))


fpath = os.path.abspath(r"D:\WorkBuddyAIProjects\HexEditor\tools\_test_25g.bin")
env = dict(os.environ); env["HEX_BPR"] = "8"
p = subprocess.Popen([EXE, fpath], cwd=os.path.dirname(EXE), env=env)
try:
    hwnd = find_by_pid(p.pid)
    if not hwnd:
        print("NO_WINDOW"); sys.exit(1)
    time.sleep(3.0)
    w, h, buf = grab(hwnd)
    save_bmp(os.path.join(OUT, "vbar_bpr8.png") if False else os.path.join(OUT, "vbar_bpr8.bmp"), w, h, buf)
    print("window=%dx%d" % (w, h))

    # 背景众数
    samp = [px(buf, w, (x*7) % w, (y*13) % h) for x in range(0, w, 17) for y in range(0, h, 17)]
    bg = Counter(samp).most_common(1)[0][0]
    print("bg=", bg)

    # 纵向滑块：静止态下只有滑块胶囊被画成灰色（轨道不填充）。扫描所有客户区列，
    # 找「竖向连续的非背景灰段」最长者 = 纵向滑块（停靠检查器时条不在窗口最右缘，
    # 故全宽扫描）。背景(bg)本身是白时，灰胶囊 diff>35 即命中。
    best_run = 0; best_x = -1; best_ytop = -1
    for x in range(6, w - 6):  # 跳过窗口 6px 边框
        run = 0; ytop = -1
        for y in range(0, h - 24):  # 避开底部状态栏
            if diff(px(buf, w, x, y), bg) > 35:
                if run == 0:
                    ytop = y
                run += 1
                if run > best_run:
                    best_run = run; best_x = x; best_ytop = ytop
            else:
                run = 0
    print("VERTICAL thumb: best vertical run = %d px at x=%d ytop=%d" % (best_run, best_x, best_ytop))
    print("  -> vertical scrollbar %s" % ("VISIBLE" if best_run > 20 else "MISSING/BROKEN"))

    # 底缘横带：横向滑块
    yb0, yb1 = h - 60, h - 24
    best_h = 0
    for y in range(yb0, yb1):
        x = 0
        while x < w:
            if diff(px(buf, w, x, y), bg) > 35:
                x2 = x
                while x2 < w and diff(px(buf, w, x2, y), bg) > 35:
                    x2 += 1
                rlen = x2 - x
                if rlen > 4 and rlen < 0.85 * w:
                    best_h = max(best_h, rlen)
                x = x2
            else:
                x += 1
    print("HORIZONTAL thumb max length = %d px" % best_h)
finally:
    if p.poll() is None:
        p.terminate()
