#
# 布局二分：逐个去掉可疑节点，看窗口是否能正常绘制
# 判据：截图里非黑像素比例 > 5% 视为“正常绘制”
import ctypes
import ctypes.wintypes as w
import os
import re
import shutil
import subprocess
import sys
import time
import zlib
import struct

u32 = ctypes.windll.user32

BIN = r"D:\WorkBuddyAIProjects\HexEditor\build\bin"
SRC = r"D:\WorkBuddyAIProjects\HexEditor\uires\layout\main.xml"
DST = os.path.join(BIN, r"uires\layout\main.xml")
EXE = os.path.join(BIN, "HexEditor.exe")
TESTFILE = r"D:\WorkBuddyAIProjects\HexEditor\src\HexView.cpp"


def read_png(path):
    d = open(path, "rb").read()
    pos = 8
    ww = hh = 0
    idat = b""
    ct = 6
    while pos < len(d):
        ln = struct.unpack(">I", d[pos:pos + 4])[0]
        tag = d[pos + 4:pos + 8]
        data = d[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IHDR":
            ww, hh, bd, ct, _, _, _ = struct.unpack(">IIBBBBB", data)
        elif tag == b"IDAT":
            idat += data
        elif tag == b"IEND":
            break
    raw = zlib.decompress(idat)
    bpp = 3 if ct == 2 else 4
    stride = ww * bpp
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(hh):
        f = raw[i]
        i += 1
        line = bytearray(raw[i:i + stride])
        i += stride
        if f == 1:
            for x in range(bpp, stride):
                line[x] = (line[x] + line[x - bpp]) & 255
        elif f == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        rows.append(bytes(line))
        prev = line
    return ww, hh, bpp, rows


def non_black_ratio(path):
    ww, hh, bpp, rows = read_png(path)
    total = 0
    nz = 0
    for y in range(0, hh, 3):
        for x in range(0, ww, 3):
            r, g, b = rows[y][x * bpp:x * bpp + 3]
            total += 1
            if r + g + b > 30:
                nz += 1
    return nz / max(1, total)


def run_once(tag):
    p = subprocess.Popen([EXE, TESTFILE])
    time.sleep(3.5)
    out = subprocess.check_output(["tasklist", "/fi", "imagename eq HexEditor.exe", "/fo", "csv", "/nh"]).decode(
        errors="ignore")
    pids = [int(l.split('","')[1]) for l in out.splitlines() if "HexEditor.exe" in l]
    res = []

    def cb(h, l):
        pid = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u32.IsWindowVisible(h):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(h, buf, 256)
            r = w.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            res.append((h, buf.value, r.left, r.top, r.right, r.bottom))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)(cb), 0)
    shot = os.path.join(r"D:\WorkBuddyAIProjects\HexEditor", "bisect_%s.png" % tag)
    ratio = 0.0
    title = ""
    if res:
        h, title, l, tp, r, b = res[0]
        u32.SetForegroundWindow(h)
        time.sleep(0.8)
        subprocess.call(["C:\\Python311\\python.exe",
                         r"D:\WorkBuddyAIProjects\HexEditor\tools\capture_screen.py",
                         str(l), str(tp), str(r - l), str(b - tp), shot],
                        stdout=subprocess.DEVNULL)
        try:
            ratio = non_black_ratio(shot)
        except Exception as e:
            print("  capture err", e)
    p.terminate()
    try:
        p.wait(timeout=4)
    except Exception:
        p.kill()
    time.sleep(0.6)
    return title, ratio


def variant(name, remove_patterns):
    s = open(SRC, encoding="utf-8").read()
    for pat in remove_patterns:
        s2 = re.sub(pat, "", s, flags=re.S)
        if s2 == s:
            print("  [warn] pattern not matched:", pat[:40])
        s = s2
    open(DST, "w", encoding="utf-8").write(s)
    title, ratio = run_once(name)
    print("%-16s title=%-30s non-black=%.1f%%  %s" % (name, title, ratio * 100,
                                                      "OK" if ratio > 0.05 else "BLACK"))
    return ratio > 0.05


if __name__ == "__main__":
    shutil.copy(SRC, DST)
    tests = [
        ("full", []),
        ("no_menubar", [r"<menubar.*?</menubar>"]),
        ("no_caption", [r"<caption.*?</caption>"]),
        ("no_combo", [r"<combobox.*?</combobox>"]),
        ("no_toolbar", [r"<window name=\"toolbar\".*?</window>\s*<!-- =+ 查找栏"]),
    ]
    for name, pats in tests:
        if name != "full":
            pass
        variant(name, pats)
    shutil.copy(SRC, DST)
