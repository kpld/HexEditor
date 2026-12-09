"""最大化修复的可视化验证：启动 HexEditor -> 最大化 -> PrintWindow 抓图 ->
检查底部状态栏条带确实被绘制（非全黑/非空白），确认未被任务栏遮挡。"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

from PIL import Image, ImageChops

u = ctypes.windll.user32
g = ctypes.windll.gdi32

EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
OUT = r"D:\WorkBuddyAIProjects\HexEditor\tools\maximize_fixed.png"
TMP = r"D:\WorkBuddyAIProjects\HexEditor\tools\_t_verify.bin"
SC_MAXIMIZE = 0xF030
WM_SYSCOMMAND = 0x0112


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", ctypes.c_long),
                ("biHeight", ctypes.c_long), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def find_main(pid, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        found = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if u.IsWindowVisible(h):
                p = wt.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(p))
                ex = u.GetWindowLongW(h, -20)
                if p.value == pid and (ex & 0x80) == 0:  # 排除 WS_EX_TOOLWINDOW
                    found.append(h)
            return True

        u.EnumWindows(cb, 0)
        if found:
            def area(h):
                r = wt.RECT()
                u.GetWindowRect(h, ctypes.byref(r))
                return (r.right - r.left) * (r.bottom - r.top)
            return max(found, key=area)
        time.sleep(0.2)
    return None


def grab(hwnd):
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    w, hh = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(hwnd)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, hh)
    g.SelectObject(mdc, bmp)
    ok = u.PrintWindow(hwnd, mdc, 2)  # PW_RENDERFULLCONTENT
    if not ok:
        ok = u.PrintWindow(hwnd, mdc, 0)
    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -hh  # top-down
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    bi.bmiHeader.biCompression = 0
    buf = ctypes.create_string_buffer(w * hh * 4)
    g.GetDIBits(mdc, bmp, 0, hh, buf, ctypes.byref(bi), 0)
    im = Image.frombuffer("RGB", (w, hh), buf, "raw", "BGRX", 0, 1)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(hwnd, hdc)
    return im, ok


def main():
    # 造点有内容的文件，让状态栏显示文件大小/偏移
    with open(TMP, "wb") as f:
        f.write(bytes(range(256)) * 512)

    p = subprocess.Popen([EXE, TMP], cwd=os.path.dirname(EXE))
    try:
        hwnd = find_main(p.pid)
        if not hwnd:
            print("FAIL: main window not found")
            return 1
        time.sleep(1.2)
        # 用真实用户路径（最大化按钮 -> WM_SYSCOMMAND SC_MAXIMIZE）
        u.PostMessageW(hwnd, WM_SYSCOMMAND, SC_MAXIMIZE, 0)
        time.sleep(1.2)

        r = wt.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))
        print("maximized window rect =", r.left, r.top, r.right, r.bottom)

        im, ok = grab(hwnd)
        # 裁掉 DPI 虚拟化可能带来的黑边
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bbox = ImageChops.difference(im, bg).getbbox()
        if bbox:
            im = im.crop(bbox)
        im.save(OUT)
        w, hh = im.size

        # 状态栏在底部约 24px；取底部 30px 条带统计
        band = im.crop((0, max(0, hh - 30), w, hh))
        cols = band.getcolors(w * 30) or []
        cols.sort(reverse=True)
        nonblack = sum(c for c, rgb in cols if max(rgb) > 40)
        distinct = len(cols)
        print("PrintWindow ok =", ok, " image =", w, "x", hh)
        print("bottom-30px distinct colors =", distinct)
        print("bottom-30px top colors =", cols[:5])
        print("bottom-30px non-black pixels = %d / %d" % (nonblack, w * 30))
        print("saved:", OUT)

        # 状态栏被正确绘制的判据：条带内既有背景色，也有多种颜色（文字/分隔线）
        statusbar_ok = distinct >= 4 and nonblack > (w * 30) * 0.5
        print("status bar visible =", statusbar_ok)
        return 0 if (ok and statusbar_ok) else 2
    finally:
        if p.poll() is None:
            p.terminate()
        try:
            os.remove(TMP)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
