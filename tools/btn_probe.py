# 测试工具栏按钮点击是否生效：点“查找”看查找栏是否出现
import ctypes, ctypes.wintypes as w, os, subprocess, time
u32 = ctypes.windll.user32
base = r"D:/tmp/hexgui"; os.makedirs(base, exist_ok=True)
src = os.path.join(base, "btn_test.bin")
open(src, "wb").write(bytes(range(256)) * 4)
exe = r"D:/WorkBuddyAIProjects/HexEditor/build/bin/HexEditor.exe"
p = subprocess.Popen([exe, src]); time.sleep(3)

res = []
def cb(h, l):
    pid = ctypes.c_ulong(); u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
    if pid.value == p.pid and u32.IsWindowVisible(h):
        res.append(h)
    return True
u32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)(cb), 0)
hwnd = res[0]
u32.ShowWindow(hwnd, 9); u32.SetForegroundWindow(hwnd); time.sleep(0.6)
pt = w.POINT(0, 0); u32.ClientToScreen(hwnd, ctypes.byref(pt))
cx, cy = pt.x, pt.y

def click(x, y):
    u32.SetCursorPos(x - 5, y)
    time.sleep(0.15)
    u32.SetCursorPos(x, y)
    time.sleep(0.15)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.12)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.4)

# 先点十六进制视图，再点“查找”
click(cx + 88, cy + 46)
time.sleep(0.3)
click(cx + 148, cy + 14)
subprocess.call(["C://Python311//python.exe", r"D:/WorkBuddyAIProjects/HexEditor/tools/capture_screen.py",
                 str(cx), str(cy), "700", "180", r"D:/WorkBuddyAIProjects/HexEditor/btn_find.png"])
p.terminate()
try: p.wait(timeout=5)
except Exception: p.kill()
print("done")
