#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HexEditor 关于窗口自检（纯 ctypes，无 PIL）：启动 -> 打开关于框 -> 亮/暗 + 中/英 BMP。

发 WM_COMMAND(IDM_HELP_ABOUT=6001) 打开关于框，
找关于框窗口（class=SOUI4HOST，标题含“关于 HexEditor”），PrintWindow 抓取写 BMP。
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import subprocess
import sys
import time

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(ROOT, "build", "bin", "HexEditor.exe")
INI = os.path.join(ROOT, "build", "bin", "HexEditor.ini")

WM_COMMAND = 0x0111
WM_CLOSE = 0x0010
CMD_ABOUT = 6001
CMD_THEME_LIGHT = 3009
CMD_THEME_DARK = 3010
CMD_LANG_ZH = 3011
CMD_LANG_EN = 3012
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020

BUF = ctypes.create_unicode_buffer
CALLBACK = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def enum_soui():
    out = []

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = BUF(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != "SOUI4HOST":
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = BUF(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        out.append((hwnd, buf.value))
        return True

    user32.EnumWindows(CALLBACK(cb), 0)
    return out


def find_main(timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        for hwnd, title in enum_soui():
            if title.startswith("HexEditor"):
                return hwnd, title
        time.sleep(0.3)
    return None, None


def find_about():
    for hwnd, title in enum_soui():
        if "HexEditor" in title and ("关于" in title or "About" in title):
            return hwnd, title
    return None, None


def grab_bmp(hwnd, path):
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    try:
        if not user32.PrintWindow(hwnd, mdc, PW_RENDERFULLCONTENT):
            gdi32.BitBlt(mdc, 0, 0, w, h, hdc, 0, 0, SRCCOPY)
        bi = BITMAPINFO()
        bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bi.bmiHeader.biWidth = w
        bi.bmiHeader.biHeight = -h
        bi.bmiHeader.biPlanes = 1
        bi.bmiHeader.biBitCount = 32
        bi.bmiHeader.biCompression = 0
        buf = ctypes.create_string_buffer(w * h * 4)
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        img_size = w * h * 4
        fh = struct.pack("<2sIHHI", b"BM", 14 + 40 + img_size, 0, 0, 54)
        ih = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, img_size, 0, 0, 0, 0)
        with open(path, "wb") as f:
            f.write(fh)
            f.write(ih)
            f.write(buf.raw)
        print("saved", path, "(%dx%d)" % (w, h))
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mdc)
        user32.ReleaseDC(hwnd, hdc)


def cmd(hwnd, cid):
    user32.PostMessageW(hwnd, WM_COMMAND, cid, 0)
    time.sleep(1.0)


def snap_about(path):
    hwnd, title = find_about()
    if not hwnd:
        print("about window not found")
        return False
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    grab_bmp(hwnd, path)
    print("  title=", title)
    return True


def main():
    backup = open(INI, "rb").read() if os.path.exists(INI) else None
    proc = None
    try:
        proc = subprocess.Popen([EXE], cwd=os.path.dirname(EXE))
        main_hwnd, _ = find_main()
        if not main_hwnd:
            raise RuntimeError("main window not found")
        print("main window ready")

        cmd(main_hwnd, CMD_LANG_ZH)
        cmd(main_hwnd, CMD_THEME_LIGHT)
        cmd(main_hwnd, CMD_ABOUT)
        time.sleep(0.6)
        snap_about("tools/about_align_zh_light.bmp")

        cmd(main_hwnd, CMD_THEME_DARK)
        time.sleep(0.5)
        snap_about("tools/about_align_zh_dark.bmp")

        cmd(main_hwnd, CMD_LANG_EN)
        time.sleep(0.5)
        snap_about("tools/about_align_en_dark.bmp")

        cmd(main_hwnd, CMD_THEME_LIGHT)
        time.sleep(0.5)
        snap_about("tools/about_align_en_light.bmp")

        hwnd, _ = find_about()
        if hwnd:
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        if backup is None:
            if os.path.exists(INI):
                os.remove(INI)
        else:
            open(INI, "wb").write(backup)
        print("ini restored")


if __name__ == "__main__":
    main()
