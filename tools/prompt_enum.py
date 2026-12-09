#
# 枚举所有 HexEditorPromptWnd（含不可见）及其 EDIT 子窗口
#
import ctypes

user = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                ("r", ctypes.c_long), ("b", ctypes.c_long)]


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def cb(hwnd, lparam):
    cls = ctypes.create_unicode_buffer(256)
    user.GetClassNameW(hwnd, cls, 256)
    if cls.value != "HexEditorPromptWnd":
        return True
    n = user.GetWindowTextLengthW(hwnd)
    b = ctypes.create_unicode_buffer(n + 1) if n > 0 else None
    if b:
        user.GetWindowTextW(hwnd, b, n + 1)
    rc = RECT()
    user.GetWindowRect(hwnd, ctypes.byref(rc))
    print("PROMPT", hex(hwnd), "visible", user.IsWindowVisible(hwnd),
          "title", repr(b.value if b else ""), "rect", (rc.l, rc.t, rc.r - rc.l, rc.b - rc.t))
    # 枚举所有 EDIT 子窗口
    child = 0
    while True:
        child = user.FindWindowExW(hwnd, child, "EDIT", None)
        if not child:
            break
        tb = ctypes.create_unicode_buffer(256)
        user.GetWindowTextW(child, tb, 256)
        print("   EDIT", hex(child), "visible", user.IsWindowVisible(child),
              "text", repr(tb.value))
    return True


user.EnumWindows(cb, 0)
