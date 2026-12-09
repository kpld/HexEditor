#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 HexEditor“查看 -> 显示工具栏”开关。

启动 HexEditor -> 抓初始窗口 -> 发 IDM_VIEW_TOOLBAR -> 比较工具栏条带像素
-> 再发一次命令恢复显示并复查。
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.abspath(os.path.join(ROOT, "build", "bin", "HexEditor.exe"))
IDM_VIEW_TOOLBAR = 3007

u = ctypes.windll.user32
g = ctypes.windll.gdi32
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
WM_COMMAND = 0x0111
BUF = ctypes.create_unicode_buffer
CALLBACK = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def find_main(timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        found = []

        def cb(hwnd, _):
            if not u.IsWindowVisible(hwnd):
                return True
            cls = BUF(64)
            u.GetClassNameW(hwnd, cls, 64)
            if cls.value != "SOUI4HOST":
                return True
            n = u.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            b = BUF(n + 1)
            u.GetWindowTextW(hwnd, b, n + 1)
            if "HexEditor" in b.value:
                found.append(hwnd)
            return True

        u.EnumWindows(CALLBACK(cb), 0)
        if found:
            return found[0]
        time.sleep(0.3)
    return None


def grab(hwnd):
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    hdc = u.GetWindowDC(hwnd)
    mdc = g.CreateCompatibleDC(hdc)
    bmp = g.CreateCompatibleBitmap(hdc, w, h)
    g.SelectObject(mdc, bmp)
    try:
        if not u.PrintWindow(hwnd, mdc, PW_RENDERFULLCONTENT):
            g.BitBlt(mdc, 0, 0, w, h, hdc, 0, 0, SRCCOPY)
        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = -h
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        return (buf.raw[:w * h * 4], w, h)
    finally:
        g.DeleteObject(bmp)
        g.DeleteDC(mdc)
        u.ReleaseDC(hwnd, hdc)


def band_score(a, b, y0=58, y1=106):
    raw_a, wa, ha = a
    raw_b, wb, hb = b
    x0, x1 = 12, min(wa, wb) - 12
    y1 = min(y1, ha, hb)
    total = count = 0
    for y in range(y0, y1):
        base_a = (y * wa + x0) * 4
        base_b = (y * wb + x0) * 4
        for x in range(x0, x1):
            ia = base_a + (x - x0) * 4
            ib = base_b + (x - x0) * 4
            for c in range(3):
                total += abs(raw_a[ia + c] - raw_b[ib + c])
                count += 1
    return total / max(1, count)


def region_score(a, b, x0, x1, y0, y1):
    """指定矩形内的平均 RGB 字节差。"""
    raw_a, wa, ha = a
    raw_b, wb, hb = b
    x1, y1 = min(x1, wa, wb), min(y1, ha, hb)
    total = count = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            ia = (y * wa + x) * 4
            ib = (y * wb + x) * 4
            for c in range(3):
                total += abs(raw_a[ia + c] - raw_b[ib + c])
                count += 1
    return total / max(1, count)


def main():
    proc = None
    bindir = os.path.dirname(EXE)
    testfile = os.path.join(bindir, "toolbar_verify.bin")
    try:
        # 复现用户场景：打开一个文件，让标签条处于显示状态。
        with open(testfile, "wb") as f:
            f.write(b"toolbar verification payload\n")
        proc = subprocess.Popen([EXE, testfile], cwd=bindir)
        hwnd = find_main()
        if not hwnd:
            raise RuntimeError("main window not found")
        u.SetForegroundWindow(hwnd)
        time.sleep(1.2)

        before = grab(hwnd)
        u.SendMessageW(hwnd, WM_COMMAND, IDM_VIEW_TOOLBAR, 0)
        time.sleep(0.7)
        hidden = grab(hwnd)
        d_hide = band_score(before, hidden)
        d_lower_hide = band_score(before, hidden, 104, 128)
        d_tab_left_hide = region_score(before, hidden, 10, 220, 104, 128)
        row_scores = [(band_score(before, hidden, y, y + 1), y) for y in range(110, 200)]
        max_row, max_y = max(row_scores)

        u.SendMessageW(hwnd, WM_COMMAND, IDM_VIEW_TOOLBAR, 0)
        time.sleep(0.7)
        restored = grab(hwnd)
        d_restore = band_score(before, restored)
        d_lower_restore = band_score(before, restored, 104, 128)

        print("toolbar band diff: hidden=%.3f restored=%.3f" % (d_hide, d_restore))
        print("below-toolbar diff: hidden=%.3f restored=%.3f" % (d_lower_hide, d_lower_restore))
        print("max row diff below y=110: %.3f at y=%d" % (max_row, max_y))
        print("tab-left region diff: hidden=%.3f" % d_tab_left_hide)
        if d_hide < 0.5:
            print("RESULT: FAIL - toolbar did not visibly hide")
            return 1
        if d_lower_hide < 0.5:
            print("RESULT: FAIL - toolbar area did not collapse (blank band remains)")
            return 1
        if d_restore > 0.5 or d_lower_restore > 0.5:
            print("RESULT: FAIL - toolbar did not visibly return")
            return 1
        print("RESULT: PASS - HexEditor toolbar toggle works")
        return 0
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        if os.path.exists(testfile):
            os.remove(testfile)


if __name__ == "__main__":
    sys.exit(main())
