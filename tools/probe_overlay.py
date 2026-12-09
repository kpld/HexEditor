"""HexEditor 浮层滚动条验证：静止态 / 悬停态（连抓多帧）/ 拖拽滚动。"""
import ctypes, ctypes.wintypes as wt, sys, time, subprocess, os
from PIL import Image, ImageChops
from collections import Counter

u = ctypes.windll.user32; g = ctypes.windll.gdi32
PW_RENDERFULLCONTENT = 0x00000002
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
OUT = r"D:\WorkBuddyAIProjects\HexEditor\_ov"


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
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    bb = ImageChops.difference(img, Image.new("RGB", img.size, (0, 0, 0))).getbbox()
    return img.crop(bb) if bb else img


def lparam(x, y):
    return (y << 16) | (x & 0xFFFF)


BG = {(0x1E, 0x1E, 0x1E), (0x25, 0x25, 0x26), (0x30, 0x30, 0x30), (0x1B, 0x1B, 0x1B),
      (0x00, 0x00, 0x00)}


def sb_metrics(img, x0, x1, y0, y1):
    """在给定窗口内：每行「非背景」像素宽度，返回最宽值与竖直范围。"""
    maxw = 0
    ys = []
    for y in range(y0, y1):
        n = 0
        for x in range(x0, x1):
            if img.getpixel((x, y)) not in BG:
                n += 1
        if n:
            ys.append(y)
        maxw = max(maxw, n)
    return maxw, (min(ys), max(ys)) if ys else None


exe = EXE
p = subprocess.Popen([exe, exe], cwd=os.path.dirname(exe))
try:
    hwnd = find_by_pid(p.pid)
    if not hwnd:
        print("NO_WINDOW"); sys.exit(1)
    time.sleep(1.5)
    rc = wt.RECT(); u.GetClientRect(hwnd, ctypes.byref(rc))
    cw, ch = rc.right, rc.bottom
    print("client=%dx%d" % (cw, ch))

    def mv(x, y):
        u.SendMessageW(hwnd, WM_MOUSEMOVE, 0, lparam(x, y))

    def snap(name):
        img = grab(hwnd)
        img.save(os.path.join(OUT, name))
        return img

    # 滚动条在 hexview 右缘：x≈822..828，y 从 ~126 起
    SBX = 826

    img = snap("_rest.png")
    mw, rng = sb_metrics(img, 818, 832, 100, 700)
    print("REST  sbwidth=%d range=%s" % (mw, rng))

    # 悬停：连发 mousemove 并连抓多帧，取最宽的一次（真实光标不在窗口上，
    # 系统会持续补 WM_MOUSELEAVE，只在消息处理瞬间是悬停态）
    best = 0
    bestrng = None
    for i in range(40):
        mv(SBX, 300)
        img = grab(hwnd)
        mw, rng = sb_metrics(img, 812, 832, 100, 700)
        if mw > best:
            best, bestrng = mw, rng
            img.save(os.path.join(OUT, "_hover.png"))
    print("HOVER best sbwidth=%d range=%s" % (best, bestrng))

    # 拖拽：按在滑块上（y≈135）向下拖 300px
    mv(SBX, 135); time.sleep(0.15)
    u.SendMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam(SBX, 135)); time.sleep(0.1)
    for dy in range(0, 320, 20):
        u.SendMessageW(hwnd, WM_MOUSEMOVE, 1, lparam(SBX, 135 + dy)); time.sleep(0.03)
    u.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam(SBX, 455)); time.sleep(0.4)
    img2 = snap("_drag.png")
    mw, rng = sb_metrics(img2, 812, 832, 100, 700)
    print("DRAG  sbwidth=%d range=%s" % (mw, rng))
    diff = ImageChops.difference(img.convert("L"), img2.convert("L"))
    print("drag content-shift bbox=", diff.getbbox())

    print("FINAL alive=%s rc=%s" % (p.poll() is None, p.poll()))
finally:
    if p.poll() is None:
        p.terminate()
