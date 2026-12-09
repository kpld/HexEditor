"""最大化后测量主窗口矩形 vs 工作区，看是否溢出任务栏。"""
import ctypes, ctypes.wintypes as wt, time, subprocess, os, sys

u = ctypes.windll.user32; g = ctypes.windll.gdi32
EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
OUT = r"D:\WorkBuddyAIProjects\HexEditor\_ov"
os.makedirs(OUT, exist_ok=True)

def find_main(pid, to=25):
    end = time.time() + to
    while time.time() < end:
        res = []
        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if not u.IsWindowVisible(h):
                return True
            wpid = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(wpid))
            ex = u.GetWindowLongW(h, -20)  # GWL_EXSTYLE
            if wpid.value == pid and (ex & 0x80) == 0:  # 排除 WS_EX_TOOLWINDOW（检查器/查找/关于）
                res.append(h)
            return True
        u.EnumWindows(cb, 0)
        if res:
            # 取面积最大的（主窗口）
            best = None; besta = -1
            for h in res:
                r = wt.RECT(); u.GetWindowRect(h, ctypes.byref(r))
                a = (r.right-r.left)*(r.bottom-r.top)
                if a > besta:
                    besta = a; best = h
            return best
        time.sleep(0.3)
    return None

# 临时小文件
fp = r"D:\WorkBuddyAIProjects\HexEditor\tools\_t_max.bin"
open(fp, 'wb').write(b'\x00' * (64 * 1024))

p = subprocess.Popen([EXE, fp], cwd=os.path.dirname(EXE))
try:
    hwnd = find_main(p.pid)
    if not hwnd:
        print("NO_WINDOW"); sys.exit(1)
    time.sleep(1.5)
    # 最大化
    u.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
    time.sleep(1.0)
    rc = wt.RECT(); u.GetWindowRect(hwnd, ctypes.byref(rc))
    print("WINDOW rect =", rc.left, rc.top, rc.right, rc.bottom, " w=%d h=%d" % (rc.right-rc.left, rc.bottom-rc.top))
    cr = wt.RECT(); u.GetClientRect(hwnd, ctypes.byref(cr))
    print("CLIENT rect =", cr.left, cr.top, cr.right, cr.bottom)
    # 工作区
    hm = u.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    class MI(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
    mi = MI(); mi.cb = ctypes.sizeof(MI)
    u.GetMonitorInfoW(hm, ctypes.byref(mi))
    print("MONITOR =", mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right, mi.rcMonitor.bottom)
    print("WORK    =", mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)
    # 溢出判断
    over_b = rc.bottom - mi.rcWork.bottom
    over_r = rc.right - mi.rcWork.right
    print("window bottom - work bottom = %d (px below taskbar top)" % over_b)
    print("window right  - work right  = %d" % over_r)
    print("=> overflow taskbar? %s" % ("YES" if over_b > 0 else "no"))
    style = u.GetWindowLongW(hwnd, -16)  # GWL_STYLE
    exstyle = u.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    print("GWL_STYLE = 0x%08X" % style)
    print("  WS_THICKFRAME=0x40000? %s  WS_CAPTION=0xC00000? %s" % (
        "YES" if style & 0x40000 else "no", "YES" if style & 0xC00000 else "no"))
    print("GWL_EXSTYLE = 0x%08X" % exstyle)
    cx = ctypes.windll.user32.GetSystemMetrics(32)  # SM_CXFRAME
    cy = ctypes.windll.user32.GetSystemMetrics(33)  # SM_CYFRAME
    print("SM_CXFRAME=%d SM_CYFRAME=%d" % (cx, cy))
finally:
    if p.poll() is None:
        p.terminate()
    try: os.remove(fp)
    except: pass
