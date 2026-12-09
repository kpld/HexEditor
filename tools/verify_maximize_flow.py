"""最大化相关全流程回归（真实输入）。

重要：本窗口是无边框自绘窗口，标题栏是客户区里的 <caption> 控件，
WM_NCHITTEST 在标题栏区域一律返回 HTCLIENT，真实鼠标双击产生的是
WM_LBUTTONDBLCLK -> SCaption::OnLButtonDblClk -> WM_SYSCOMMAND(SC_MAXIMIZE|HTCAPTION)。
因此测试必须用真实鼠标事件（mouse_event），不能用 PostMessage(WM_NCLBUTTONDBLCLK)
伪造——那条路径真实输入根本不会走，会得出假阳性结论。

断言：任何状态下窗口底边都不越出工作区（状态栏不被任务栏遮挡），
双击标题栏与"最大化/还原"按钮等价（最大化 <-> 还原 交替）。

用法: python tools/verify_maximize_flow.py
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

u = ctypes.windll.user32

EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
TMP = r"D:\WorkBuddyAIProjects\HexEditor\tools\_t_flow.bin"

WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SC_MAXIMIZE = 0xF030
SC_RESTORE = 0xF120
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
BUTTON_X_FROM_RIGHT = 74   # btn_max / btn_restore 中心距窗口右缘
BUTTON_Y_FROM_TOP = 16     # caption 高 32


class MI(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def find_main(pid, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        found = []

        @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(h, _):
            if u.IsWindowVisible(h):
                p = wt.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(p))
                if p.value == pid and (u.GetWindowLongW(h, -20) & 0x80) == 0:
                    found.append(h)
            return True

        u.EnumWindows(cb, 0)
        if found:
            def area(h):
                r = wt.RECT()
                u.GetWindowRect(h, ctypes.byref(r))
                return (r.right - r.left) * (r.bottom - r.top)
            return max(found, key=area)
        time.sleep(0.2)
    return None


def state(hwnd, tag, results):
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    hm = u.MonitorFromWindow(hwnd, 2)
    mi = MI()
    mi.cb = ctypes.sizeof(MI)
    u.GetMonitorInfoW(hm, ctypes.byref(mi))
    ov = r.bottom - mi.rcWork.bottom
    zoom = u.IsZoomed(hwnd)
    iconic = u.IsIconic(hwnd)
    ok = ov <= 0
    print("%-26s win=(%5d %5d %5d %5d) overflow=%d zoom=%d iconic=%d %s"
          % (tag, r.left, r.top, r.right, r.bottom, ov, zoom, iconic,
             "OK" if ok else "*** OVERFLOW ***"))
    results.append((tag, ok, (r.left, r.top, r.right, r.bottom), iconic))
    return ok


def activate(hwnd):
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    time.sleep(0.2)


def real_dblclick_titlebar(hwnd):
    """真实鼠标双击标题栏中部（避开右侧系统按钮）。"""
    activate(hwnd)
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    x, y = r.left + 300, r.top + 12
    u.SetCursorPos(x, y)
    time.sleep(0.08)
    for _ in range(2):
        u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.06)
    time.sleep(0.9)


def real_click_max_button(hwnd):
    """真实鼠标点击标题栏的 最大化/还原 按钮（同一位置，按状态切换显隐）。"""
    activate(hwnd)
    r = wt.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    x, y = r.right - BUTTON_X_FROM_RIGHT, r.top + BUTTON_Y_FROM_TOP
    u.SetCursorPos(x, y)
    time.sleep(0.08)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.9)


def main():
    with open(TMP, "wb") as f:
        f.write(b"\x00" * (64 * 1024))
    p = subprocess.Popen([EXE, TMP], cwd=os.path.dirname(EXE))
    results = []
    try:
        h = find_main(p.pid)
        if not h:
            print("FAIL: main window not found (startup crash?)")
            return 1
        time.sleep(1.2)
        # 预热：首次点击常被"激活窗口"吞掉，丢弃该输入，避免假 FAIL
        activate(h)
        u.SetCursorPos(400, 400)
        u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.5)
        state(h, "0 initial", results)
        initial = results[0][2]

        print("--- 真实鼠标双击标题栏 6 次（应 最大化 <-> 还原 交替）---")
        dbl_ov = []
        for i in range(1, 7):
            real_dblclick_titlebar(h)
            dbl_ov.append(state(h, "%d) real dblclick" % i, results))

        print("--- 与「最大化/还原」按钮交叉验证（两者必须等价）---")
        cross = []
        real_dblclick_titlebar(h)   # 双击 -> 最大化
        cross.append(state(h, "G1 dblclick -> MAX", results))
        real_click_max_button(h)    # 点还原按钮 -> 还原
        cross.append(state(h, "G2 btn_restore -> restore", results))
        real_click_max_button(h)    # 点最大化按钮 -> 最大化
        cross.append(state(h, "G3 btn_max -> MAX", results))
        real_dblclick_titlebar(h)   # 关键：按钮最大化后，双击应能还原
        cross.append(state(h, "G4 dblclick -> RESTORE", results))
        cross_r = [results[-4][2], results[-3][2], results[-2][2], results[-1][2]]
        work = (0, 0, 1536, 816)
        cross_ok = (cross_r[0] == work and
                    abs(cross_r[1][2] - initial[2]) <= 2 and
                    cross_r[2] == work and
                    abs(cross_r[3][2] - initial[2]) <= 2)

        print("--- 其它入口 ---")
        u.ShowWindow(h, 3)
        time.sleep(1.0)
        state(h, "A ShowWindow(MAX)", results)
        u.PostMessageW(h, WM_SYSCOMMAND, SC_RESTORE, 0)
        time.sleep(0.8)
        state(h, "B SC_RESTORE", results)
        u.PostMessageW(h, WM_SYSCOMMAND, SC_MAXIMIZE, 0)
        time.sleep(0.8)
        state(h, "C SC_MAXIMIZE", results)
        u.PostMessageW(h, WM_SYSCOMMAND, SC_MINIMIZE, 0)
        time.sleep(0.8)
        state(h, "D SC_MINIMIZE", results)
        u.PostMessageW(h, WM_SYSCOMMAND, SC_RESTORE, 0)
        time.sleep(1.0)
        state(h, "E restore from min", results)
        u.PostMessageW(h, WM_SYSCOMMAND, SC_RESTORE, 0)
        time.sleep(0.8)
        state(h, "F SC_RESTORE again", results)

        print()
        nonicon_states = [x for x in results if not x[3]]
        all_ok = all(x[1] for x in nonicon_states)
        dbl_ok = all(dbl_ov)
        # 奇数次双击应最大化到工作区，偶数次应还原到初始矩形
        odd_max = all(results[i][2] == (0, 0, 1536, 816)
                      for i in (1, 3, 5))
        even_restore = all(abs(results[i][2][2] - initial[2]) <= 2
                           and abs(results[i][2][3] - initial[3]) <= 2
                           for i in (2, 4, 6))
        restore_from_min = not results[-2][3] and not results[-1][3]
        print("CHECKS")
        print("  no overflow in any state   :", all_ok)
        print("  6 dblclicks no overflow    :", dbl_ok)
        print("  odd clicks  -> work area   :", odd_max)
        print("  even clicks -> initial rect:", even_restore)
        print("  restored from minimize     :", restore_from_min)
        print("  dblclick == max/rest button:", cross_ok)
        print("  process alive              :", p.poll() is None)
        passed = (all_ok and dbl_ok and odd_max and even_restore
                  and restore_from_min and cross_ok and p.poll() is None)
        print("RESULT:", "PASS" if passed else "FAIL")
        return 0 if passed else 2
    finally:
        if p.poll() is None:
            p.terminate()
        try:
            os.remove(TMP)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
