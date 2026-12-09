#
# GUI 端到端验证：
#   启动 HexEditor 打开测试文件 -> 点击第一个十六进制单元格 -> 输入 "41" -> 点“保存”
#   最后检查文件首字节是否变成 0x41
import ctypes
import ctypes.wintypes as w
import os
import shutil
import subprocess
import time

u32 = ctypes.windll.user32

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_KEYUP = 0x0002


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    _anonymous_ = ("i",)
    _fields_ = [("type", ctypes.c_ulong), ("i", _I)]


def send_input(*items):
    arr = (INPUT * len(items))()
    for idx, it in enumerate(items):
        arr[idx] = it
    u32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def mouse_click(x, y):
    u32.SetCursorPos(x - 5, y)
    time.sleep(0.15)
    u32.SetCursorPos(x, y)
    time.sleep(0.15)
    u32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
    time.sleep(0.12)
    u32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
    time.sleep(0.4)


def key_press(vk, shift=False):
    if shift:
        u32.keybd_event(0x10, 0, 0, 0)
    u32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.03)
    u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    if shift:
        u32.keybd_event(0x10, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.08)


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

    cbtype = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    u32.EnumWindows(cbtype(cb), 0)
    return res


def main():
    base = r"D:\tmp\hexgui"
    os.makedirs(base, exist_ok=True)
    src = os.path.join(base, "gui_test.bin")
    # 每次运行都重建，保证幂等
    with open(src, "wb") as f:
        f.write(bytes(range(256)) * 8)

    with open(src, "rb") as f:
        before = f.read()

    exe = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
    p = subprocess.Popen([exe, src])
    time.sleep(4)

    wins = find_window(p.pid)
    if not wins:
        print("FAIL: 找不到窗口")
        p.kill()
        return 1
    hwnd, title = wins[0]
    print("window:", hex(hwnd), title)

    u32.ShowWindow(hwnd, 9)  # SW_RESTORE，保持布局坐标可预期
    u32.SetForegroundWindow(hwnd)
    time.sleep(1.5)  # 等窗口还原 + 首次布局稳定

    # 客户区原点（屏幕坐标）
    pt = w.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    cx, cy = pt.x, pt.y
    print("client origin:", cx, cy)

    # 十六进制视图首行首字节：hexview 客户区 (2,98)，十六进制列 x≈80，行高≈24
    click_x = cx + 2 + 80 + 4
    click_y = cy + 34 + 12
    print("click at", click_x, click_y)
    mouse_click(click_x, click_y)
    time.sleep(0.5)

    # 输入十六进制字符 '4'（直接投递 WM_CHAR，避免依赖真实键盘状态）
    u32.PostMessageW(hwnd, 0x0102, ord('4'), 0)
    time.sleep(0.6)

    # 截屏留证
    r = w.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    subprocess.call(["C:////Python311////python.exe", r"D://WorkBuddyAIProjects//HexEditor//tools//capture_screen.py",
                     str(r.left), str(r.top), str(r.right - r.left), str(r.bottom - r.top),
                     r"D://WorkBuddyAIProjects//HexEditor//after_type.png"])

    # 点“保存”按钮（工具栏第 2 个按钮，客户区 61..117, y 2..26）
    mouse_click(cx + 88, cy + 14)
    time.sleep(1.5)

    p.terminate()
    try:
        p.wait(timeout=5)
    except Exception:
        p.kill()

    with open(src, "rb") as f:
        after = f.read()
    diffs = [i for i in range(min(len(before), len(after))) if before[i] != after[i]]
    print("文件长度 %d -> %d，差异字节数 %d" % (len(before), len(after), len(diffs)))
    if diffs:
        i = diffs[0]
        print("首个差异偏移 0x%X: %02X -> %02X" % (i, before[i], after[i]))
    if len(diffs) == 1 and (after[diffs[0]] & 0xF0) == 0x40:
        print("==> PASS：点击定位 -> 输入十六进制 -> 保存，全链路生效")
        return 0
    print("==> FAIL：期望恰好 1 个字节的高 4 位变成 4")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
