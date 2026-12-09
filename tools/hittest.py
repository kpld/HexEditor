#
# 验证停靠检查器贴边侧的 WM_NCHITTEST 行为
#
import ctypes

user = ctypes.windll.user32
WM_NCHITTEST = 0x0084
HTNAMES = {
    0: "HTNOWHERE", 1: "HTCLIENT", 2: "HTCAPTION", 10: "HTLEFT", 11: "HTRIGHT",
    12: "HTTOP", 13: "HTTOPLEFT", 14: "HTTOPRIGHT", 15: "HTBOTTOM",
    16: "HTBOTTOMLEFT", 17: "HTBOTTOMRIGHT", 18: "HTBORDER", -1: "HTTRANSPARENT",
}


class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                ("r", ctypes.c_long), ("b", ctypes.c_long)]


def title(h):
    n = user.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    b = ctypes.create_unicode_buffer(n + 1)
    user.GetWindowTextW(h, b, n + 1)
    return b.value


main = [0]


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def cb(h, l):
    c = ctypes.create_unicode_buffer(64)
    user.GetClassNameW(h, c, 64)
    if c.value == "SOUI4HOST" and title(h).startswith("HexEditor"):
        main[0] = h
        return False
    return True


user.EnumWindows(cb, 0)
m = main[0]
insp = [0]


@ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
def ccb(h, l):
    c = ctypes.create_unicode_buffer(64)
    user.GetClassNameW(h, c, 64)
    if c.value == "SOUI4HOST" and title(h) == "数据检查器":
        insp[0] = h
        return False
    return True


user.EnumChildWindows(m, ccb, 0)
i = insp[0]
rm = RECT()
ri = RECT()
user.GetWindowRect(m, ctypes.byref(rm))
user.GetWindowRect(i, ctypes.byref(ri))
print("main", (rm.l, rm.t, rm.r, rm.b))
print("insp", (ri.l, ri.t, ri.r, ri.b))


def hit(hwnd, x, y):
    lp = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
    r = user.SendMessageW(hwnd, WM_NCHITTEST, 0, lp)
    if r > 0x7FFFFFFF:
        r -= 0x100000000
    return r


cy = (ri.t + ri.b) // 2
cases = [
    ("insp 右缘内 3px", i, ri.r - 3, cy),
    ("main 同一点", m, ri.r - 3, cy),
    ("insp 右缘内 6px", i, ri.r - 6, cy),
    ("insp 内容区", i, ri.r - 30, cy),
    ("insp 左缘内 3px", i, ri.l + 3, cy),
]
for name, hwnd, x, y in cases:
    r = hit(hwnd, x, y)
    print("%-18s -> %d (%s)" % (name, r, HTNAMES.get(r, "?")))
