#
# 测量 HexEditor 打开指定文件到主窗口出现的时间
# 用法: open_bench.py <file> [timeout_s]
#
import ctypes
import subprocess
import sys
import time

user = ctypes.windll.user32
EXE = r"D:\WorkBuddyAIProjects\HexEditor\build\bin\HexEditor.exe"
CWD = r"D:\WorkBuddyAIProjects\HexEditor\build\bin"

path = sys.argv[1] if len(sys.argv) > 1 else ""
timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
needle = path.split("\\")[-1].split("/")[-1]


def find_main():
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, lparam):
        cls = ctypes.create_unicode_buffer(256)
        user.GetClassNameW(hwnd, cls, 256)
        if cls.value != "SOUI4HOST":
            return True
        n = user.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value.startswith("HexEditor") and user.IsWindowVisible(hwnd):
                found.append((hwnd, buf.value, True))
        return True

    user.EnumWindows(cb, 0)
    return found


t0 = time.perf_counter()
proc = subprocess.Popen([EXE, path], cwd=CWD)
deadline = t0 + timeout
hit = None
last_report = 0.0
while time.perf_counter() < deadline:
    if proc.poll() is not None:
        print("process exited early, code=", proc.returncode)
        break
    w = find_main()
    if w:
        hit = w[0]
        break
    el = time.perf_counter() - t0
    if el - last_report >= 5.0:
        last_report = el
        print("... %.1f s, no window yet" % el)
    time.sleep(0.02)

elapsed = time.perf_counter() - t0
if hit:
    print("window appeared in %.1f ms (visible=%s)" % (elapsed * 1000.0, hit[2]))
    print("title:", repr(hit[1]))
else:
    print("window NOT found within %.1f s" % timeout)
    print("elapsed %.1f ms" % (elapsed * 1000.0))

# 让窗口留一会儿便于观察，然后结束进程
time.sleep(0.3)
proc.terminate()
try:
    proc.wait(timeout=3)
except Exception:
    proc.kill()
