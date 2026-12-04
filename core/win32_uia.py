# core/win32_uia.py
import ctypes
from ctypes import wintypes
import os
import time
import uiautomation as auto

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

LSFW_LOCK = 1
LSFW_UNLOCK = 2

WM_ACTIVATE = 0x0006
WA_ACTIVE = 1
WM_SETFOCUS = 0x0007
WM_SETTEXT = 0x000C

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
MK_LBUTTON = 0x0001

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_HOME = 0x24
VK_DOWN = 0x28

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.SetFocus.argtypes = [wintypes.HWND]
user32.SetFocus.restype = wintypes.HWND
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

EXCLUDED_PROCESSES = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "code.exe",
    "explorer.exe",
}


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", RECT),
    ]


user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL


def _get_window_exstyle(hwnd):
    try:
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        return user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    except AttributeError:
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        return user32.GetWindowLongW(hwnd, GWL_EXSTYLE)


def _set_window_exstyle(hwnd, style):
    try:
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        return user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style)
    except AttributeError:
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long
        return user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def keep_behind_active_window(target_hwnd, active_fg_hwnd=None, restore_foreground=False):
    if not target_hwnd:
        return
    fg = active_fg_hwnd or user32.GetForegroundWindow()
    if fg and fg != target_hwnd and user32.IsWindow(fg):
        user32.SetWindowPos(
            target_hwnd,
            fg,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
        if restore_foreground and user32.GetForegroundWindow() == target_hwnd:
            user32.SetForegroundWindow(fg)


class WindowNoActivateGuard:
    """Memasang WS_EX_NOACTIVATE + LockSetForegroundWindow agar bot jalan di background."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.original_exstyle = None
        self.active = False

    def enable(self):
        if not self.hwnd or self.active:
            return
        try:
            fg_before = user32.GetForegroundWindow()
            self.original_exstyle = _get_window_exstyle(self.hwnd)
            new_style = self.original_exstyle | WS_EX_NOACTIVATE
            _set_window_exstyle(self.hwnd, new_style)
            insert_after = (
                fg_before
                if (fg_before and fg_before != self.hwnd and user32.IsWindow(fg_before))
                else 0
            )
            z_flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE
            if not insert_after:
                z_flags |= SWP_NOZORDER
            user32.SetWindowPos(self.hwnd, insert_after, 0, 0, 0, 0, z_flags)
            user32.LockSetForegroundWindow(LSFW_LOCK)
            self.active = True
            print("  [OK] Mode background lock aktif (WS_EX_NOACTIVATE + LSFW_LOCK).")
        except Exception as e:
            print(f"  [WARNING] Gagal mengaktifkan WS_EX_NOACTIVATE: {e}")

    def disable(self):
        if not self.hwnd or not self.active:
            return
        try:
            fg_now = user32.GetForegroundWindow()
            if self.original_exstyle is not None:
                _set_window_exstyle(self.hwnd, self.original_exstyle)
                insert_after = (
                    fg_now
                    if (fg_now and fg_now != self.hwnd and user32.IsWindow(fg_now))
                    else 0
                )
                z_flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE
                if not insert_after:
                    z_flags |= SWP_NOZORDER
                user32.SetWindowPos(self.hwnd, insert_after, 0, 0, 0, 0, z_flags)
            user32.LockSetForegroundWindow(LSFW_UNLOCK)
            self.active = False
            print("  [OK] Mode background lock dilepas.")
        except Exception as e:
            print(f"  [WARNING] Gagal melepas WS_EX_NOACTIVATE: {e}")

    def __enter__(self):
        self.enable()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disable()
        return False


def get_process_name_by_hwnd(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h_proc:
        return ""
    try:
        buf_len = wintypes.DWORD(260)
        buf = ctypes.create_unicode_buffer(260)
        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(buf_len)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(h_proc)
    return ""


def find_enterprise_browser_window(substring="Enterprise Browser"):
    """Cari top-level HWND milik Enterprise Browser (mengecualikan Chrome/Edge/dll)."""
    target = substring.lower()
    candidates = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )

    def callback(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value
        title_lower = title.lower()

        if target not in title_lower:
            return True
        if "- google chrome" in title_lower or "- microsoft edge" in title_lower:
            return True

        proc_name = get_process_name_by_hwnd(hwnd)
        if proc_name in EXCLUDED_PROCESSES:
            return True

        candidates.append((hwnd, title, proc_name))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)

    if not candidates:
        return None, None

    for hwnd, title, _ in candidates:
        try:
            ctrl = auto.ControlFromHandle(hwnd)
            if ctrl.EditControl(AutomationId="txtUrl", searchDepth=8).Exists(0, 0):
                return hwnd, title
        except Exception:
            pass

    return candidates[0][0], candidates[0][1]


def is_window_minimized(hwnd):
    return bool(user32.IsIconic(hwnd))


def get_visible_render_hwnds(parent_hwnd):
    if not parent_hwnd:
        return []
    found_hwnds = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            class_buf = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buf, 256)
            if class_buf.value == "Chrome_RenderWidgetHostHWND":
                found_hwnds.append(hwnd)
        return True

    user32.EnumChildWindows(parent_hwnd, EnumWindowsProc(callback), 0)
    return found_hwnds


def find_render_hwnd_for_point(parent_hwnd, screen_x=None, screen_y=None):
    hwnds = get_visible_render_hwnds(parent_hwnd)
    if not hwnds:
        return parent_hwnd
    if screen_x is not None and screen_y is not None:
        rect = RECT()
        for hwnd in hwnds:
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                if rect.left <= screen_x <= rect.right and rect.top <= screen_y <= rect.bottom:
                    return hwnd
    return hwnds[-1]


def make_lparam(x, y):
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def activate_render_in_bg(parent_hwnd, render_hwnd=None):
    """Beri sinyal aktif/fokus internal ke WebView2 tanpa mencuri foreground OS."""
    fg_before = user32.GetForegroundWindow()
    if parent_hwnd:
        user32.SendMessageW(parent_hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
    if render_hwnd and render_hwnd != parent_hwnd:
        user32.SendMessageW(render_hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
        user32.SendMessageW(render_hwnd, WM_SETFOCUS, 0, 0)
    if fg_before and fg_before != parent_hwnd:
        keep_behind_active_window(parent_hwnd, fg_before, restore_foreground=True)


def post_mouse_click_bg(target_hwnd, screen_x, screen_y, parent_hwnd=None):
    """Kirim klik background via PostMessageW tanpa menggerakkan kursor fisik."""
    if not target_hwnd:
        return False
    pt = POINT(int(screen_x), int(screen_y))
    if not user32.ScreenToClient(target_hwnd, ctypes.byref(pt)):
        return False
    if pt.x < 0 or pt.y < 0:
        return False
    if parent_hwnd:
        activate_render_in_bg(parent_hwnd, target_hwnd)
    lparam = make_lparam(pt.x, pt.y)
    user32.PostMessageW(target_hwnd, WM_MOUSEMOVE, 0, lparam)
    time.sleep(0.03)
    user32.PostMessageW(target_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lparam)
    time.sleep(0.04)
    user32.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, lparam)
    return True


def post_key_bg(hwnd, vk_code, send_char=False):
    if not hwnd:
        return False
    scan_code = user32.MapVirtualKeyW(vk_code, 0)
    ext_bit = (1 << 24) if vk_code in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E) else 0
    lparam_down = 1 | (scan_code << 16) | ext_bit
    lparam_up = 1 | (scan_code << 16) | ext_bit | (3 << 30)
    user32.PostMessageW(hwnd, WM_KEYDOWN, vk_code, lparam_down)
    if send_char:
        user32.PostMessageW(hwnd, WM_CHAR, vk_code, lparam_down)
    time.sleep(0.03)
    user32.PostMessageW(hwnd, WM_KEYUP, vk_code, lparam_up)
    return True


def post_text_chars_bg(hwnd, text):
    """Kirim karakter teks satu per satu ke HWND di background via WM_CHAR."""
    if not hwnd or not text:
        return False
    for ch in str(text):
        if ch == "\r":
            continue
        if ch == "\n":
            post_key_bg(hwnd, VK_RETURN, send_char=False)
        else:
            code = ord(ch)
            user32.PostMessageW(hwnd, WM_CHAR, code, 1)
            time.sleep(0.015)
    return True


def get_thread_focused_hwnd(target_hwnd):
    """Mengembalikan child HWND yang sedang memegang fokus keyboard di dalam thread `target_hwnd`."""
    if not target_hwnd:
        return None
    tid = user32.GetWindowThreadProcessId(target_hwnd, None)
    if not tid:
        return None
    gui_info = GUITHREADINFO()
    gui_info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if user32.GetGUIThreadInfo(tid, ctypes.byref(gui_info)):
        return gui_info.hwndFocus
    return None


def select_tab_bg(tab_ctrl):
    """Pilih tab Enterprise Browser di background via SelectionItemPattern / LegacyIAccessible."""
    try:
        sel = tab_ctrl.GetSelectionItemPattern()
        if sel:
            if sel.CurrentIsSelected:
                return True
            sel.Select()
            return True
    except Exception:
        pass
    try:
        leg = tab_ctrl.GetLegacyIAccessiblePattern()
        if leg:
            leg.DoDefaultAction()
            return True
    except Exception:
        pass
    return False


def _needs_scroll_into_view(ctrl, parent_hwnd, uia_rect=None, clip_ctrl=None):
    try:
        if ctrl.IsOffscreen:
            return True
    except Exception:
        pass

    try:
        rect = uia_rect or ctrl.BoundingRectangle
    except Exception:
        return True

    if not rect or rect.width() <= 0 or rect.height() <= 0:
        return True

    cx = (rect.left + rect.right) // 2
    cy = (rect.top + rect.bottom) // 2

    if clip_ctrl is not None:
        try:
            c_rect = clip_ctrl.BoundingRectangle
            if c_rect.width() > 0 and c_rect.height() > 0:
                if cy < c_rect.top + 8 or cy > c_rect.bottom - 12:
                    return True
        except Exception:
            pass

    if parent_hwnd:
        render_hwnd = find_render_hwnd_for_point(parent_hwnd, cx, cy)
        if not render_hwnd:
            return True
        r_rect = RECT()
        if user32.GetWindowRect(render_hwnd, ctypes.byref(r_rect)):
            if not ((r_rect.left + 4 <= cx <= r_rect.right - 4) and (r_rect.top + 8 <= cy <= r_rect.bottom - 12)):
                return True

    return False


def ensure_scrolled_into_view(ctrl, parent_hwnd=None, clip_ctrl=None, force=False, settle_delay=0.3):
    """Otomatis scroll elemen ke area viewport yang terlihat sebelum diklik / diisi."""
    if not ctrl:
        return None
    try:
        rect = ctrl.BoundingRectangle
    except Exception:
        rect = None

    if force or _needs_scroll_into_view(ctrl, parent_hwnd, rect, clip_ctrl=clip_ctrl):
        scrolled = False
        try:
            scroll_pat = ctrl.GetScrollItemPattern()
            if scroll_pat:
                scroll_pat.ScrollIntoView()
                scrolled = True
        except Exception:
            pass

        if not scrolled and hasattr(ctrl, "ScrollIntoView"):
            try:
                ctrl.ScrollIntoView()
                scrolled = True
            except Exception:
                pass

        if scrolled:
            time.sleep(settle_delay)
            try:
                rect = ctrl.BoundingRectangle
            except Exception:
                pass

    return rect


def resolve_edit_hwnd(ctrl, parent_hwnd=None):
    try:
        native = ctrl.NativeWindowHandle
        if native and native != parent_hwnd:
            return native
    except Exception:
        pass
    if not parent_hwnd:
        return None
    try:
        rect = ctrl.BoundingRectangle
        if rect.width() <= 0 or rect.height() <= 0:
            return None
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
    except Exception:
        return None

    matched = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            c_rect = RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(c_rect)):
                if c_rect.left <= cx <= c_rect.right and c_rect.top <= cy <= c_rect.bottom:
                    class_buf = ctypes.create_unicode_buffer(256)
                    user32.GetClassNameW(hwnd, class_buf, 256)
                    if "EDIT" in class_buf.value.upper():
                        matched.append(hwnd)
        return True

    user32.EnumChildWindows(parent_hwnd, EnumWindowsProc(callback), 0)
    return matched[-1] if matched else None


def focus_control_bg(ctrl, parent_hwnd=None, label="Control"):
    """
    Memindahkan fokus keyboard internal WinForms ke `ctrl` (misal txtUrl) di background
    via WM_ACTIVATE internal + AttachThreadInput + SetFocus, tanpa mencuri foreground window user.
    """
    ctrl_hwnd = resolve_edit_hwnd(ctrl, parent_hwnd)
    if not ctrl_hwnd:
        return False, None

    fg_before = user32.GetForegroundWindow()
    host_hwnd = parent_hwnd or ctrl_hwnd

    if parent_hwnd:
        user32.SendMessageW(parent_hwnd, WM_ACTIVATE, WA_ACTIVE, 0)

    c_rect = RECT()
    if user32.GetClientRect(ctrl_hwnd, ctypes.byref(c_rect)):
        cx = max(2, (c_rect.right - c_rect.left) // 2)
        cy = max(2, (c_rect.bottom - c_rect.top) // 2)
        lp = make_lparam(cx, cy)
        user32.PostMessageW(ctrl_hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
        time.sleep(0.03)
        user32.PostMessageW(ctrl_hwnd, WM_LBUTTONUP, 0, lp)
        time.sleep(0.05)

    cur_tid = kernel32.GetCurrentThreadId()
    target_tid = user32.GetWindowThreadProcessId(ctrl_hwnd, None)
    attached = False
    try:
        if target_tid and cur_tid != target_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
        user32.SetFocus(ctrl_hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, target_tid, False)

    time.sleep(0.06)
    if fg_before and fg_before != parent_hwnd:
        keep_behind_active_window(parent_hwnd, fg_before, restore_foreground=True)

    focused_hwnd = get_thread_focused_hwnd(host_hwnd)
    is_focused = (focused_hwnd == ctrl_hwnd)
    if not is_focused:
        try:
            is_focused = bool(ctrl.HasKeyboardFocus)
        except Exception:
            pass

    return is_focused, ctrl_hwnd


def is_control_visible(ctrl):
    try:
        if not ctrl or not ctrl.Exists(0, 0):
            return False
        if ctrl.IsOffscreen:
            return False
        rect = ctrl.BoundingRectangle
        return (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0
    except Exception:
        return False


def wait_for_control(search_fn, timeout=5.0, interval=0.3, require_visible=True):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            ctrl = search_fn()
            if ctrl and ctrl.Exists(0, 0):
                if not require_visible or is_control_visible(ctrl):
                    return ctrl
        except Exception:
            pass
        time.sleep(interval)
    return None


def click_uia_fallback(ctrl, label="Element"):
    try:
        inv_pat = ctrl.GetInvokePattern()
        if inv_pat:
            inv_pat.Invoke()
            return True
    except Exception:
        pass
    try:
        leg_pat = ctrl.GetLegacyIAccessiblePattern()
        if leg_pat:
            leg_pat.DoDefaultAction()
            return True
    except Exception:
        pass
    return False


def safe_click(ctrl, parent_hwnd=None, prefer_uia=False, allow_post_click=True, clip_ctrl=None, force_scroll=False):
    """Auto-scroll elemen lalu klik di background via PostMessageW / UIA pattern tanpa menggerakkan kursor."""
    if not ctrl or not ctrl.Exists(0, 0):
        return False

    rect = ensure_scrolled_into_view(ctrl, parent_hwnd=parent_hwnd, clip_ctrl=clip_ctrl, force=force_scroll)

    if prefer_uia:
        return click_uia_fallback(ctrl)

    if allow_post_click:
        try:
            if not rect:
                rect = ctrl.BoundingRectangle
            if rect and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
                cx = (rect.left + rect.right) // 2
                cy = (rect.top + rect.bottom) // 2
                if parent_hwnd:
                    render_hwnd = find_render_hwnd_for_point(parent_hwnd, cx, cy)
                    r_rect = RECT()
                    if render_hwnd and user32.GetWindowRect(render_hwnd, ctypes.byref(r_rect)):
                        if r_rect.left <= cx <= r_rect.right and r_rect.top <= cy <= r_rect.bottom:
                            if post_mouse_click_bg(render_hwnd, cx, cy, parent_hwnd=parent_hwnd):
                                return True
                native_hwnd = ctrl.NativeWindowHandle
                if native_hwnd and native_hwnd != parent_hwnd:
                    if post_mouse_click_bg(native_hwnd, cx, cy, parent_hwnd=parent_hwnd):
                        return True
        except Exception:
            pass

    return click_uia_fallback(ctrl)


def safe_set_text(
    ctrl,
    text,
    clear_first=True,
    parent_hwnd=None,
    press_enter=False,
    require_focus_before_enter=False,
    clip_ctrl=None,
):
    text_str = "" if text is None else str(text)
    if text_str.lower() == "nan":
        text_str = ""

    rect = ensure_scrolled_into_view(ctrl, parent_hwnd=parent_hwnd, clip_ctrl=clip_ctrl)

    ctrl_hwnd = resolve_edit_hwnd(ctrl, parent_hwnd)
    if require_focus_before_enter:
        _, resolved = focus_control_bg(ctrl, parent_hwnd)
        if resolved:
            ctrl_hwnd = resolved

    filled = False
    try:
        vp = ctrl.GetValuePattern()
        if vp and not vp.IsReadOnly:
            vp.SetValue(text_str)
            time.sleep(0.06)
            cur_val = vp.Value or ""
            if cur_val != text_str and text_str != "":
                vp.SetValue(text_str)
                time.sleep(0.05)
                cur_val = vp.Value or ""
            if cur_val == text_str or text_str == "":
                filled = True
    except Exception:
        pass

    if not filled and ctrl_hwnd:
        try:
            buf = ctypes.create_unicode_buffer(text_str)
            user32.SendMessageW(ctrl_hwnd, WM_SETTEXT, 0, ctypes.cast(buf, ctypes.c_void_p).value)
            time.sleep(0.05)
            filled = True
        except Exception:
            pass

    if not filled:
        try:
            leg = ctrl.GetLegacyIAccessiblePattern()
            if leg:
                leg.SetValue(text_str)
                filled = True
        except Exception:
            pass

    # Fallback pengetikan background untuk WebView2 <input>/<textarea> jika ValuePattern gagal
    if not filled and parent_hwnd and rect and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        render_hwnd = find_render_hwnd_for_point(parent_hwnd, cx, cy)
        if render_hwnd and post_mouse_click_bg(render_hwnd, cx, cy, parent_hwnd=parent_hwnd):
            time.sleep(0.06)
            if clear_first:
                user32.PostMessageW(render_hwnd, WM_KEYDOWN, VK_CONTROL, 1)
                user32.PostMessageW(render_hwnd, WM_KEYDOWN, ord("A"), 1)
                user32.PostMessageW(render_hwnd, WM_KEYUP, ord("A"), 1 | (3 << 30))
                user32.PostMessageW(render_hwnd, WM_KEYUP, VK_CONTROL, 1 | (3 << 30))
                time.sleep(0.03)
                post_key_bg(render_hwnd, VK_BACK, send_char=False)
                time.sleep(0.03)
            post_text_chars_bg(render_hwnd, text_str)
            filled = True

    if filled and press_enter:
        time.sleep(0.08)
        if require_focus_before_enter:
            is_focused = False
            for _ in range(2):
                focused, resolved = focus_control_bg(ctrl, parent_hwnd)
                if resolved:
                    ctrl_hwnd = resolved
                if focused and ctrl_hwnd:
                    is_focused = True
                    break
                time.sleep(0.08)

            if not is_focused or not ctrl_hwnd:
                return False

            # Pastikan ulang isi teks tidak ter-reset setelah fokus dipindahkan
            try:
                vp_check = ctrl.GetValuePattern()
                if vp_check and vp_check.Value != text_str:
                    vp_check.SetValue(text_str)
                    time.sleep(0.05)
            except Exception:
                pass

            post_key_bg(ctrl_hwnd, VK_RETURN, send_char=False)
        else:
            hwnd = ctrl_hwnd or (find_render_hwnd_for_point(parent_hwnd) if parent_hwnd else None)
            if hwnd:
                post_key_bg(hwnd, VK_RETURN, send_char=False)

    return filled


def get_control_value(ctrl):
    try:
        sel = ctrl.GetSelectionPattern()
        if sel:
            items = sel.GetSelection()
            if items:
                return (items[0].Name or "").strip()
    except Exception:
        pass
    try:
        vp = ctrl.GetValuePattern()
        if vp:
            return (vp.Value or "").strip()
    except Exception:
        pass
    try:
        legacy = ctrl.GetLegacyIAccessiblePattern()
        if legacy:
            return (legacy.Value or "").strip()
    except Exception:
        pass
    return (ctrl.Name or "").strip()


def _matches_option_text(candidate_text, target_text, case_insensitive=True):
    cand = (candidate_text or "").strip()
    want = (target_text or "").strip()
    if not cand or not want:
        return False
    if case_insensitive:
        cand = cand.lower()
        want = want.lower()
    return cand == want or want in cand


def _find_popup_list_items(combo_ctrl):
    items = []
    try:
        for item, _ in auto.WalkControl(combo_ctrl, maxDepth=4):
            if item.ControlTypeName == "ListItemControl":
                items.append(item)
    except Exception:
        pass

    if items:
        return items

    try:
        pid = combo_ctrl.ProcessId
        for win in auto.GetRootControl().GetChildren():
            if win.ProcessId == pid:
                for item, _ in auto.WalkControl(win, maxDepth=6):
                    if item.ControlTypeName == "ListItemControl":
                        items.append(item)
    except Exception:
        pass

    return items


def select_combobox_option(combo_ctrl, target_text, case_insensitive=True, parent_hwnd=None, clip_ctrl=None):
    """
    Auto-scroll + pilih opsi ComboBoxControl (<select> WebView2) di background:
    1) ScrollIntoView otomatis jika elemen di luar viewport
    2) SelectionItemPattern langsung jika opsi sudah ada di UIA tree
    3) Klik background (WM_ACTIVATE + WM_SETFOCUS + PostMessageW) + ExpandCollapse + klik opsi popup
    4) Fallback keyboard type-ahead / VK_DOWN pada <select> terfokus + verifikasi nilai terpilih
    """
    if target_text is None:
        return False
    want = str(target_text).strip()
    if not want or want.lower() == "nan":
        return False

    if _matches_option_text(get_control_value(combo_ctrl), want, case_insensitive=case_insensitive):
        return True

    rect = ensure_scrolled_into_view(combo_ctrl, parent_hwnd=parent_hwnd, clip_ctrl=clip_ctrl)

    # 1. Cek jika opsi ListItemControl sudah langsung tersedia di dalam combo_ctrl
    for item in _find_popup_list_items(combo_ctrl):
        if _matches_option_text(item.Name, want, case_insensitive=case_insensitive):
            try:
                sp = item.GetSelectionItemPattern()
                if sp:
                    sp.Select()
                    time.sleep(0.08)
                    return True
            except Exception:
                pass
            if click_uia_fallback(item):
                time.sleep(0.08)
                return True

    # 2. Klik background pada <select> + ExpandCollapse untuk memunculkan popup opsi
    render_hwnd = None
    cx = cy = None
    if parent_hwnd and rect and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2
        render_hwnd = find_render_hwnd_for_point(parent_hwnd, cx, cy)
        if render_hwnd:
            post_mouse_click_bg(render_hwnd, cx, cy, parent_hwnd=parent_hwnd)
            time.sleep(0.12)

    expanded = False
    try:
        ec = combo_ctrl.GetExpandCollapsePattern()
        if ec:
            ec.Expand()
            expanded = True
            time.sleep(0.12)
    except Exception:
        pass

    for item in _find_popup_list_items(combo_ctrl):
        if _matches_option_text(item.Name, want, case_insensitive=case_insensitive):
            try:
                sp = item.GetSelectionItemPattern()
                if sp:
                    sp.Select()
                    time.sleep(0.08)
                    if expanded:
                        try:
                            combo_ctrl.GetExpandCollapsePattern().Collapse()
                        except Exception:
                            pass
                    return True
            except Exception:
                pass

            try:
                i_rect = item.BoundingRectangle
                if i_rect and (i_rect.right - i_rect.left) > 0 and (i_rect.bottom - i_rect.top) > 0:
                    ix = (i_rect.left + i_rect.right) // 2
                    iy = (i_rect.top + i_rect.bottom) // 2
                    item_hwnd = item.NativeWindowHandle or render_hwnd
                    if item_hwnd and post_mouse_click_bg(item_hwnd, ix, iy, parent_hwnd=parent_hwnd):
                        time.sleep(0.1)
                        if _matches_option_text(get_control_value(combo_ctrl), want, case_insensitive=case_insensitive):
                            return True
            except Exception:
                pass

            if click_uia_fallback(item):
                time.sleep(0.08)
                if expanded:
                    try:
                        combo_ctrl.GetExpandCollapsePattern().Collapse()
                    except Exception:
                        pass
                return True

    if expanded:
        try:
            combo_ctrl.GetExpandCollapsePattern().Collapse()
        except Exception:
            pass

    # 3. Fallback keyboard pada <select> WebView2 yang sudah terfokus di background
    if render_hwnd:
        if cx is not None and cy is not None:
            post_mouse_click_bg(render_hwnd, cx, cy, parent_hwnd=parent_hwnd)
            time.sleep(0.06)

        # 3a. Ketik teks opsi langsung (Chromium <select> mendukung type-ahead saat fokus)
        post_text_chars_bg(render_hwnd, want)
        time.sleep(0.1)
        post_key_bg(render_hwnd, VK_RETURN, send_char=False)
        time.sleep(0.1)
        if _matches_option_text(get_control_value(combo_ctrl), want, case_insensitive=case_insensitive):
            return True

        # 3b. Navigasi dari awal daftar opsi memakai VK_HOME lalu VK_DOWN
        post_key_bg(render_hwnd, VK_HOME, send_char=False)
        time.sleep(0.06)
        if _matches_option_text(get_control_value(combo_ctrl), want, case_insensitive=case_insensitive):
            post_key_bg(render_hwnd, VK_RETURN, send_char=False)
            return True

        seen_values = set()
        for _ in range(25):
            post_key_bg(render_hwnd, VK_DOWN, send_char=False)
            time.sleep(0.06)
            cur = get_control_value(combo_ctrl).strip()
            if _matches_option_text(cur, want, case_insensitive=case_insensitive):
                post_key_bg(render_hwnd, VK_RETURN, send_char=False)
                time.sleep(0.08)
                return True
            if cur in seen_values and len(seen_values) > 1:
                break
            seen_values.add(cur)

        post_key_bg(render_hwnd, VK_ESCAPE, send_char=False)

    # 4. Fallback terakhir via ValuePattern
    try:
        vp = combo_ctrl.GetValuePattern()
        if vp and not vp.IsReadOnly:
            vp.SetValue(want)
            time.sleep(0.08)
            if _matches_option_text(get_control_value(combo_ctrl), want, case_insensitive=case_insensitive):
                return True
    except Exception:
        pass

    return False