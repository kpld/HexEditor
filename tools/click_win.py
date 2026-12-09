#
# 点击 Windows 窗口内的相对坐标（用于验证菜单等交互）
# 用法: click_win.py <title-prefix> <relX> <relY>
#
import ctypes
import sys
import time

user = ctypes.windll.user32

prefix = sys.argv[1] if len(sys.argv) > 1 else "HexEditor"
rx = int(sys.argv[2]) if len(sys.argv) > 2 else 100
ry = int(sys.argv[3]) if len(sys.argv) > 3 else 100


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


found = []


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def cb(hwnd, lparam):
    if user.IsWindowVisible(hwnd):
        n = user.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.startswith(prefix):
                found.append(hwnd)
    return True


user.EnumWindows(cb, 0)
if not found:
    print("window not found")
    sys.exit(1)

hwnd = found[0]
rc = RECT()
user.GetWindowRect(hwnd, ctypes.byref(rc))
x = rc.left + rx
y = rc.top + ry
print("rect=%d,%d,%d,%d click=%d,%d" % (rc.left, rc.top, rc.right, rc.bottom, x, y))

user.SetForegroundWindow(hwnd)
time.sleep(0.4)
user.SetCursorPos(x, y)
time.sleep(0.15)
user.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
time.sleep(0.06)
user.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
time.sleep(0.9)
print("clicked")
