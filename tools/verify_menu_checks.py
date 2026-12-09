#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HexEditor 查看菜单勾选态自检（纯 ctypes，无 PIL）。

启动 HexEditor -> 打开“查看”菜单 -> 抓下拉弹层 -> 发 WM_COMMAND 切换状态 -> 再抓。
输出 BMP 到 tools/menu_checks_*.bmp，供目视确认 check 标记。
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import subprocess
import sys
import time

u = ctypes.windll.user32
g = ctypes.windll.gdi32
u.SetProcessDPIAware()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(ROOT, "build", "bin", "HexEditor.exe")
TOOLS = os.path.join(ROOT, "tools")

WM_COMMAND = 0x0111
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_ESCAPE = 0x1B

CMD_INSPECTOR = 3005
CMD_STATUSBAR = 3006
CMD_TOOLBAR = 3007
CMD_THEME_LIGHT = 3009
CMD_THEME_DARK = 3010
CMD_LANG_ZH = 3011
CMD_LANG_EN = 3012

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


def rect(hwnd):
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def enum_windows():
    out = []

    def cb(hwnd, _):
        if not u.IsWindowVisible(hwnd):
            return True
        cls = BUF(64)
        u.GetClassNameW(hwnd, cls, 64)
        n = u.GetWindowTextLengthW(hwnd)
        title = BUF(n + 1).value if n else ""
        if n:
            b = BUF(n + 1)
            u.GetWindowTextW(hwnd, b, n + 1)
            title = b.value
        out.append((hwnd, cls.value, title, rect(hwnd)))
        return True

    u.EnumWindows(CALLBACK(cb), 0)
    return out


def find_main(timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        for hwnd, cls, title, rc in enum_windows():
            if cls == "SOUI4HOST" and title.startswith("HexEditor"):
                return hwnd
        time.sleep(0.3)
    return None


def grab_bmp(hwnd, path):
    x, y, w, h = rect(hwnd)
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
        img_size = w * h * 4
        fh = struct.pack("<2sIHHI", b"BM", 14 + 40 + img_size, 0, 0, 54)
        ih = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, img_size, 0, 0, 0, 0)
        with open(path, "wb") as f:
            f.write(fh)
            f.write(ih)
            f.write(buf.raw)
        print("saved", path, "%dx%d" % (w, h), "at", (x, y))
    finally:
        g.DeleteObject(bmp)
        g.DeleteDC(mdc)
        u.ReleaseDC(hwnd, hdc)


def find_popup(main_hwnd):
    m = rect(main_hwnd)
    cands = []
    for hwnd, cls, title, rc in enum_windows():
        if hwnd == main_hwnd:
            continue
        if cls != "SOUI4HOST":
            continue
        # _dummy 是 SOUI 的 1x1 辅助窗口，不是菜单弹层。
        if rc[2] <= 4 or rc[3] <= 4:
            continue
        # SMenuEx 弹层通常比主窗口小很多；排除关于框/查找框的已知标题。
        if rc[2] >= m[2] or rc[3] >= m[3]:
            continue
        if title and ("关于" in title or "About" in title or "查找" in title):
            continue
        cands.append((hwnd, cls, title, rc))
    return cands


def open_view_menu(main_hwnd, dx=220):
    x, y, w, h = rect(main_hwnd)
    # 本机 HexEditor 是 DPI 虚拟化窗口：物理坐标约为逻辑坐标的 1.5 倍。
    # 中文“查看”在 x+220，英文“View”菜单整体更靠左，在 x+180。
    px, py = x + dx, y + 68
    u.SetForegroundWindow(main_hwnd)
    time.sleep(0.15)
    u.SetCursorPos(px, py)
    cur = wt.POINT()
    u.GetCursorPos(ctypes.byref(cur))
    print("click at", (px, py), "cursor", (cur.x, cur.y))
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)
    return find_popup(main_hwnd)


def close_menu():
    u.keybd_event(VK_ESCAPE, 0, 0, 0)
    u.keybd_event(VK_ESCAPE, 0, 2, 0)
    time.sleep(0.25)


def send(cmd):
    u.SendMessageW(MAIN, WM_COMMAND, cmd, 0)
    time.sleep(0.45)


def capture_state(name, dx=220):
    cands = open_view_menu(MAIN, dx)
    if not cands:
        print("NO POPUP for", name)
        return False
    # 若有多个自绘弹层，取面积最小的（菜单列表通常最窄）。
    hwnd, cls, title, rc = min(cands, key=lambda c: c[3][2] * c[3][3])
    print(name, "popup:", cls, repr(title), rc)
    grab_bmp(hwnd, os.path.join(TOOLS, "menu_checks_%s.bmp" % name))
    close_menu()
    return True


def main():
    global MAIN
    proc = subprocess.Popen([EXE], cwd=os.path.dirname(EXE))
    try:
        MAIN = find_main()
        if not MAIN:
            raise RuntimeError("main window not found")
        u.SetForegroundWindow(MAIN)
        time.sleep(1.2)
        print("main rect:", rect(MAIN))
        grab_bmp(MAIN, os.path.join(TOOLS, "menu_checks_main.bmp"))

        # 先统一到已知状态：浅色 + 中文；三个显隐项保持启动默认，由截图读取。
        send(CMD_THEME_LIGHT)
        send(CMD_LANG_ZH)
        time.sleep(0.8)
        capture_state("default_zh_light")

        # 切到另一组状态：深色 + 英文，并把三个显隐项全部反相。
        send(CMD_INSPECTOR)
        send(CMD_STATUSBAR)
        send(CMD_TOOLBAR)
        send(CMD_THEME_DARK)
        send(CMD_LANG_EN)
        time.sleep(1.0)
        capture_state("toggled_en_dark", dx=180)

        # 恢复，便于脚本重复运行后不留下异常 ini 状态。
        send(CMD_INSPECTOR)
        send(CMD_STATUSBAR)
        send(CMD_TOOLBAR)
        send(CMD_THEME_LIGHT)
        send(CMD_LANG_ZH)
        time.sleep(1.0)
        capture_state("restored_zh_light")
        return 0
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
