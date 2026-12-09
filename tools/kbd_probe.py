#
# 定位「点击后键盘输入无效」的原因：
#   1. 点击十六进制单元格后立刻截图（看光标是否出现）
#   2. 直接 PostMessage WM_CHAR 到宿主窗口，看是否产生编辑
import ctypes
import ctypes.wintypes as w
import os
import subprocess
import time

u32 = ctypes.windll.user32
WM_CHAR = 0x0102
WM_KEYDOWN = 0x0100


def find_window(pid):
    res = []

    def cb(hwnd, l):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(512)
            u32.GetWindowTextW(hwnd, buf, 512)
            res.append((hwnd, buf.value))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)(cb), 0)
    return res


def main():
    base = r"D:\tmp\hexgui"
    os.makedirs(base, exist_ok=True)
    src = os.path.join(base, "kbd_test.bin")
    with open(src, "wb") as f:
        f.write(bytes(range(256)) * 8)

    exe = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
    p = subprocess.Popen([exe, src])
    time.sleep(3)
    wins = find_window(p.pid)
    if not wins:
        print("no window")
        return 1
    hwnd, title = wins[0]
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.8)

    pt = w.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    cx, cy = pt.x, pt.y
    print("client origin", cx, cy)

    # 点击第一行第一个十六进制字节（hexview 现在紧跟工具栏，y≈34）
    x = cx + 2 + 80 + 6
    y = cy + 34 + 12
    u32.SetCursorPos(x, y)
    time.sleep(0.1)
    u32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
    time.sleep(0.15)

    subprocess.call(["C:\\Python311\\python.exe",
                     r"D:\WorkBuddyAIProjects\HexEditor\tools\capture_screen.py",
                     str(cx), str(cy), "600", "160",
                     r"D:\WorkBuddyAIProjects\HexEditor\click_caret.png"])

    # 直接投递字符消息（不依赖真实键盘状态）
    for ch in (ord('4'), ord('1')):
        u32.PostMessageW(hwnd, WM_CHAR, ch, 0)
        time.sleep(0.1)
    time.sleep(0.4)

    subprocess.call(["C:\\Python311\\python.exe",
                     r"D:\WorkBuddyAIProjects\HexEditor\tools\capture_screen.py",
                     str(cx), str(cy), "600", "160",
                     r"D:\WorkBuddyAIProjects\HexEditor\after_char.png"])

    # 点保存
    u32.SetCursorPos(cx + 88, cy + 14)
    time.sleep(0.1)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(1.0)

    p.terminate()
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()

    with open(src, "rb") as f:
        data = f.read(32)
    print("前 32 字节:", " ".join("%02X" % b for b in data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
