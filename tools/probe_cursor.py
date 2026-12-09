"""验证 HexEditor 的光标形状：
  - hex/ascii 内容区 → I-beam
  - 滚动条区域 → 箭头
  - 拖动滚动条时即使指针移到内容区 → 仍为箭头

做法：本机前台被别的进程占住，真实光标无法自然落在被测窗口上，
所以用 SetCursorPos 摆好真实光标位置，再手动 SendMessage(WM_SETCURSOR)，
最后用 GetCursorInfo 读回当前光标句柄与 IDC_ARROW / IDC_IBEAM 比对。
"""
import ctypes, ctypes.wintypes as wt, time, subprocess, os

u = ctypes.windll.user32
WM_SETCURSOR, WM_MOUSEMOVE = 0x0020, 0x0200
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
HTCLIENT = 1
IDC_ARROW, IDC_IBEAM = 32512, 32513
EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"


class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hCursor", wt.HANDLE),
                ("ptScreenPos", wt.POINT)]


def lparam(x, y):
    return (y << 16) | (x & 0xFFFF)


def find_by_pid(pid, to=15):
    end = time.time() + to
    while time.time() < end:
        res = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if u.IsWindowVisible(h):
                p = wt.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(p))
                if p.value == pid and u.GetWindowTextLengthW(h) > 0:
                    res.append(h)
            return True

        u.EnumWindows(cb, 0)
        if res:
            return res[0]
        time.sleep(0.3)
    return None


def cur_name():
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    u.GetCursorInfo(ctypes.byref(ci))
    for name, ident in (("IBEAM", IDC_IBEAM), ("ARROW", IDC_ARROW)):
        if ci.hCursor == u.LoadCursorW(None, ctypes.cast(ident, wt.LPCWSTR)):
            return name
    return "OTHER(%s)" % ci.hCursor


p = subprocess.Popen([EXE, EXE], cwd=os.path.dirname(EXE))
try:
    hwnd = find_by_pid(p.pid)
    if not hwnd:
        print("NO_WINDOW"); raise SystemExit(1)
    time.sleep(1.5)
    org = wt.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(org))
    rc = wt.RECT(); u.GetClientRect(hwnd, ctypes.byref(rc))
    print("client=%dx%d origin=(%d,%d)" % (rc.right, rc.bottom, org.x, org.y))

    def probe(tag, cx, cy):
        u.SetCursorPos(org.x + cx, org.y + cy)
        time.sleep(0.15)
        u.SendMessageW(hwnd, WM_SETCURSOR, hwnd, lparam(HTCLIENT, WM_MOUSEMOVE))
        print("  %-34s client(%3d,%3d) -> %s" % (tag, cx, cy, cur_name()))

    print("基线：")
    probe("hex 内容区", 120, 300)
    probe("ascii 内容区", 520, 300)
    probe("滚动条区域", 826, 300)

    print("拖动滚动条（按下滑块后把指针移到内容区）：")
    # 注意顺序：先把真实光标摆到内容区并等消息队列排空，再合成 LBUTTONDOWN。
    # 否则 SetCursorPos 产生的真实 WM_MOUSEMOVE（wParam 无 MK_LBUTTON）会被
    # OnMouseMove 的「按键已抬起」兜底逻辑判定为拖动结束。
    for tag, cx, cy in (("拖动中·内容区(hex)", 120, 300), ("拖动中·内容区(ascii)", 520, 300)):
        u.SetCursorPos(org.x + cx, org.y + cy)
        time.sleep(0.25)
        u.SendMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam(826, 140))
        time.sleep(0.1)
        u.SendMessageW(hwnd, WM_SETCURSOR, hwnd, lparam(HTCLIENT, WM_MOUSEMOVE))
        print("  %-34s client(%3d,%3d) -> %s" % (tag, cx, cy, cur_name()))
        u.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam(826, 140))
        time.sleep(0.2)

    # 拖动中指针停在滚动条上
    u.SetCursorPos(org.x + 826, org.y + 300)
    time.sleep(0.25)
    u.SendMessageW(hwnd, WM_LBUTTONDOWN, 1, lparam(826, 140))
    time.sleep(0.1)
    u.SendMessageW(hwnd, WM_SETCURSOR, hwnd, lparam(HTCLIENT, WM_MOUSEMOVE))
    print("  %-34s client(%3d,%3d) -> %s" % ("拖动中·滚动条", 826, 300, cur_name()))
    u.SendMessageW(hwnd, WM_LBUTTONUP, 0, lparam(826, 140))
    time.sleep(0.3)

    print("松开后：")
    probe("hex 内容区", 120, 300)
    print("alive=%s" % (p.poll() is None))
finally:
    if p.poll() is None:
        p.terminate()
