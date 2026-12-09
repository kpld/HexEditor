#
# 向 HexEditor 主窗口投递 WM_COMMAND（用于自动化验证菜单动作）
# 用法：
#   post_cmd.py list
#   post_cmd.py post <commandId>
#   post_cmd.py dismiss
#
import ctypes
import sys

user = ctypes.windll.user32
WM_COMMAND = 0x0111
WM_CLOSE = 0x0010


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def enum_windows():
    out = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, lparam):
        if user.IsWindowVisible(hwnd):
            n = user.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1) if n > 0 else None
            if buf:
                user.GetWindowTextW(hwnd, buf, n + 1)
                title = buf.value
            else:
                title = ""
            cls = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(hwnd, cls, 256)
            rc = RECT()
            user.GetWindowRect(hwnd, ctypes.byref(rc))
            out.append((hwnd, cls.value, title,
                        (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)))
        return True

    user.EnumWindows(cb, 0)
    return out


def main():
    if len(sys.argv) < 2:
        print("usage: post_cmd.py list|post <id>|dismiss")
        return
    mode = sys.argv[1]
    wins = enum_windows()
    if mode == "list":
        for hwnd, cls, title, rc in wins:
            print(hex(hwnd), cls, repr(title), rc)
        return
    if mode == "post":
        cmd = int(sys.argv[2], 0)
        targets = [
            w for w in wins
            if w[1] != "#32770" and (w[2].startswith("HexEditor") or w[2] == "未命名 - HexEditor")
        ]
        if not targets:
            print("main window not found")
            return
        hwnd = targets[0][0]
        user.PostMessageW(hwnd, WM_COMMAND, cmd & 0xFFFF, 0)
        print("posted", cmd, "to", hex(hwnd), repr(targets[0][2]))
        return
    if mode == "focus":
        targets = [
            w for w in wins
            if w[1] != "#32770" and (w[2].startswith("HexEditor") or w[2] == "未命名 - HexEditor")
        ]
        if not targets:
            print("main window not found")
            return
        hwnd = targets[0][0]
        user.ShowWindow(hwnd, 9)  # SW_RESTORE
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        user.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        user.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        user.SetForegroundWindow(hwnd)
        print("focused", hex(hwnd), repr(targets[0][2]))
        return
    if mode == "top":
        targets = [w for w in wins if w[1] == "SOUI4HOST" and w[2] in ("HOSTWND", "查找 / 替换")]
        if not targets:
            print("popup not found")
            return
        hwnd = targets[0][0]
        user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # TOPMOST
        user.SetForegroundWindow(hwnd)
        print("topmost", hex(hwnd), targets[0][3])
        return
    if mode == "hidepopup":
        targets = [w for w in wins if w[1] == "SOUI4HOST" and w[2] in ("HOSTWND", "查找 / 替换")]
        for w in targets:
            user.ShowWindow(w[0], 0)
        print("hidden", len(targets))
        return
    if mode == "setprompt":
        text = sys.argv[2] if len(sys.argv) > 2 else ""
        for hwnd, cls, title, rc in wins:
            if cls == "HexEditorPromptWnd":
                hEdit = user.FindWindowExW(hwnd, 0, "EDIT", None)
                if hEdit:
                    user.SetWindowTextW(hEdit, text)
                    buf = ctypes.create_unicode_buffer(256)
                    user.GetWindowTextW(hEdit, buf, 256)
                    print("prompt edit readback:", repr(buf.value))
                else:
                    print("prompt edit not found")
                user.PostMessageW(hwnd, WM_COMMAND, 1, 0)  # IDOK
                print("prompt set to", repr(text))
                return
        print("prompt not found")
        return
    if mode == "promptlist":
        for hwnd, cls, title, rc in wins:
            if cls == "HexEditorPromptWnd":
                hEdit = user.FindWindowExW(hwnd, 0, "EDIT", None)
                buf = ctypes.create_unicode_buffer(256)
                if hEdit:
                    user.GetWindowTextW(hEdit, buf, 256)
                print("prompt", hex(hwnd), "edit", hex(hEdit) if hEdit else None,
                      "text", repr(buf.value), "visible", user.IsWindowVisible(hwnd))
        return
    if mode == "clickclient":
        x, y = int(sys.argv[2]), int(sys.argv[3])
        targets = [w for w in wins if w[1] == "SOUI4HOST" and w[2].startswith("HexEditor")]
        if not targets:
            print("main not found")
            return
        hwnd = targets[0][0]
        lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
        user.PostMessageW(hwnd, 0x0201, 0x0001, lparam)  # WM_LBUTTONDOWN
        user.PostMessageW(hwnd, 0x0202, 0, lparam)       # WM_LBUTTONUP
        print("clicked client", x, y)
        return
    if mode == "chars":
        text = sys.argv[2] if len(sys.argv) > 2 else ""
        targets = [w for w in wins if w[1] == "SOUI4HOST" and w[2].startswith("HexEditor")]
        if not targets:
            print("main not found")
            return
        hwnd = targets[0][0]
        for ch in text:
            user.PostMessageW(hwnd, 0x0102, ord(ch), 1)  # WM_CHAR
        print("chars sent:", repr(text))
        return
    if mode == "prompttype":
        text = sys.argv[2] if len(sys.argv) > 2 else ""
        for hwnd, cls, title, rc in wins:
            if cls == "HexEditorPromptWnd":
                hEdit = user.FindWindowExW(hwnd, 0, "EDIT", None)
                if hEdit:
                    user.SetFocus(hEdit)
                    user.SendMessageW(hEdit, 0x00B1, 0, -1)  # EM_SETSEL 0,-1
                    for ch in text:
                        user.SendMessageW(hEdit, 0x0102, ord(ch), 1)  # WM_CHAR
                    buf = ctypes.create_unicode_buffer(256)
                    user.GetWindowTextW(hEdit, buf, 256)
                    print("typed readback:", repr(buf.value))
                return
        print("prompt not found")
        return
    if mode == "promptset":
        text = sys.argv[2] if len(sys.argv) > 2 else ""
        for hwnd, cls, title, rc in wins:
            if cls == "HexEditorPromptWnd":
                hEdit = user.FindWindowExW(hwnd, 0, "EDIT", None)
                if hEdit:
                    user.SetWindowTextW(hEdit, text)
                    buf = ctypes.create_unicode_buffer(256)
                    user.GetWindowTextW(hEdit, buf, 256)
                    print("set readback:", repr(buf.value))
                else:
                    print("edit not found")
                return
        print("prompt not found")
        return
    if mode == "promptok":
        for hwnd, cls, title, rc in wins:
            if cls == "HexEditorPromptWnd":
                user.PostMessageW(hwnd, WM_COMMAND, 1, 0)  # IDOK
                print("ok sent to", hex(hwnd))
                return
        print("prompt not found")
        return
    if mode == "dismiss":
        n = 0
        for hwnd, cls, title, rc in wins:
            if cls in ("#32770", "HexEditorPromptWnd") or title == "mesagebox":
                user.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                n += 1
        print("dismissed", n, "dialogs")
        return


if __name__ == "__main__":
    main()
