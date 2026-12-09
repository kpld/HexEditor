"""抓取 HexEditor 左侧偏移列，确认位数与布局。"""
import ctypes, ctypes.wintypes as wt, sys, time, subprocess, os

u = ctypes.windll.user32; g = ctypes.wintll.gdi32 if False else ctypes.windll.gdi32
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


def find_by_pid(pid, to=15):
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


fpath = os.path.abspath(r"D:\WorkBuddyAIProjects\HexEditor\tools\_test_off.bin")
open(fpath, 'wb').write(bytes((i * 7) & 0xFF for i in range(300 * 1024)))
p = subprocess.Popen([EXE, fpath], cwd=os.path.dirname(EXE))
try:
    hwnd = find_by_pid(p.pid)
    if not hwnd:
        print("NO_WINDOW"); sys.exit(1)
    time.sleep(2.0)
    w, h, buf = grab(hwnd)
    save_bmp(os.path.join(OUT, "offset.bmp"), w, h, buf)
    print("saved offset.bmp %dx%d" % (w, h))
finally:
    if p.poll() is None:
        p.terminate()
