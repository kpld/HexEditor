#
# 通过 Win32 枚举 HexEditor 窗口树，验证 UI 是否正确创建
import ctypes
import ctypes.wintypes as w

u32 = ctypes.windll.user32

EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
EnumChildProc = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)

found = []


def enum_proc(hwnd, lparam):
    buf = ctypes.create_unicode_buffer(256)
    u32.GetWindowTextW(hwnd, buf, 256)
    if "HexEditor" in buf.value or "HexEditor" in buf.value:
        found.append(hwnd)
    return True


u32.EnumWindows(EnumWindowsProc(enum_proc), 0)

print("top-level windows matching:", [hex(h) for h in found])


def dump(hwnd, depth=0):
    cls = ctypes.create_unicode_buffer(256)
    txt = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, cls, 256)
    u32.GetWindowTextW(hwnd, txt, 256)
    print("  " * depth + "[%s] %r" % (cls.value, txt.value))
    children = []

    def cb(h, l):
        children.append(h)
        return True

    u32.EnumChildWindows(hwnd, EnumChildProc(cb), 0)
    for c in children:
        dump(c, depth + 1)


if not found:
    found = [None]

for h in found:
    if h:
        dump(h)
