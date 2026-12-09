#
# 找到 HexEditor 顶层窗口，置前并输出其矩形
import ctypes
import ctypes.wintypes as w

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32


def find_by_pid(pid):
    res = []

    def cb(hwnd, l):
        p = ctypes.c_ulong()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(hwnd, buf, 256)
            res.append((hwnd, buf.value))
        return True

    cbtype = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    u32.EnumWindows(cbtype(cb), 0)
    return res


# 通过进程名找 PID（CreateToolhelp32Snapshot 简化：用 tasklist 输出不如直接枚举）
import subprocess

out = subprocess.check_output(["tasklist", "/fi", "imagename eq HexEditor.exe", "/fo", "csv", "/nh"])
pids = []
for line in out.decode(errors="ignore").splitlines():
    if "HexEditor.exe" in line:
        pids.append(int(line.split('","')[1]))

print("pids:", pids)
for pid in pids:
    for hwnd, title in find_by_pid(pid):
        r = w.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        u32.SetForegroundWindow(hwnd)
        u32.ShowWindow(hwnd, 3)
        print("hwnd=%s title=%r rect=%s" % (hex(hwnd), title, (r.left, r.top, r.right, r.bottom)))
