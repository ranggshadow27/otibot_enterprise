# inspect_eb_elements.py
import ctypes
from ctypes import wintypes
from datetime import datetime
import os
import time
import uiautomation as auto

TARGET_PAGE_TITLE = "BSS - MAHAGA"

# Konstanta Win32 (sama dengan win32_uia.py di robotmo-enterprise)
GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
LSFW_LOCK = 1
LSFW_UNLOCK = 2

user32 = ctypes.windll.user32


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


def _get_window_text(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def _get_class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value.strip()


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


class WindowNoActivateGuard:
    """Lock HWND Enterprise Browser di background tanpa mencuri fokus."""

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
            _set_window_exstyle(self.hwnd, self.original_exstyle | WS_EX_NOACTIVATE)
            insert_after = fg_before if (fg_before and fg_before != self.hwnd and user32.IsWindow(fg_before)) else 0
            z_flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE
            if not insert_after:
                z_flags |= SWP_NOZORDER
            user32.SetWindowPos(self.hwnd, insert_after, 0, 0, 0, 0, z_flags)
            user32.LockSetForegroundWindow(LSFW_LOCK)
            self.active = True
        except Exception:
            pass

    def disable(self):
        if not self.hwnd or not self.active:
            return
        try:
            fg_now = user32.GetForegroundWindow()
            if self.original_exstyle is not None:
                _set_window_exstyle(self.hwnd, self.original_exstyle)
                insert_after = fg_now if (fg_now and fg_now != self.hwnd and user32.IsWindow(fg_now)) else 0
                z_flags = SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE
                if not insert_after:
                    z_flags |= SWP_NOZORDER
                user32.SetWindowPos(self.hwnd, insert_after, 0, 0, 0, 0, z_flags)
            user32.LockSetForegroundWindow(LSFW_UNLOCK)
            self.active = False
        except Exception:
            pass

    def __enter__(self):
        self.enable()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disable()
        return False


def find_enterprise_browser_hwnd():
    """Scan manual semua top-level window via Win32 EnumWindows untuk mencari Enterprise Browser."""
    matches = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = _get_window_text(hwnd)
        if not title:
            return True
        lower = title.lower()
        if "enterprise browser" in lower or TARGET_PAGE_TITLE.lower() in lower or "cboss mahaga" in lower:
            cls = _get_class_name(hwnd)
            rect = RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            matches.append((hwnd, title, cls, rect))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)

    # Prioritaskan window yang mengandung "enterprise browser" atau target title
    for item in matches:
        if "enterprise browser" in item[1].lower() or TARGET_PAGE_TITLE.lower() in item[1].lower():
            return item
    return matches[0] if matches else None


def get_render_hwnds(parent_hwnd):
    """Mengambil semua child HWND WebView2 (Chrome_RenderWidgetHostHWND)."""
    hwnds = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            if _get_class_name(hwnd) == "Chrome_RenderWidgetHostHWND":
                hwnds.append(hwnd)
        return True

    user32.EnumChildWindows(parent_hwnd, EnumWindowsProc(callback), 0)
    return hwnds


def select_tab_bg(tab_ctrl):
    try:
        sel = tab_ctrl.GetSelectionItemPattern()
        if sel:
            if not sel.CurrentIsSelected:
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


def get_control_value(ctrl):
    try:
        vp = ctrl.GetValuePattern()
        if vp and vp.CurrentValue:
            return vp.CurrentValue.strip()
    except Exception:
        pass
    try:
        lp = ctrl.GetLegacyIAccessiblePattern()
        if lp and lp.CurrentValue:
            return lp.CurrentValue.strip()
    except Exception:
        pass
    try:
        sp = ctrl.GetSelectionPattern()
        if sp:
            sel = sp.GetSelection()
            if sel:
                return (sel[0].Name or "").strip()
    except Exception:
        pass
    return ""


def find_target_document(eb_win, eb_hwnd, expected_title):
    """
    Mencari DocumentControl atau Render HWND dengan title sesuai `expected_title`.
    Jika belum terbaca, mengembalikan None agar proses di-skip.
    """
    expected_lower = expected_title.lower()

    # 1. Cek apakah ada TabItem dengan title tersebut -> aktifkan di background
    try:
        tab = eb_win.TabItemControl(SubName=expected_title)
        if tab.Exists(maxSearchSeconds=0.5):
            select_tab_bg(tab)
            time.sleep(0.3)
    except Exception:
        pass

    # 2. Cari langsung via child HWND Chrome_RenderWidgetHostHWND (paling akurat untuk WebView2)
    for r_hwnd in get_render_hwnds(eb_hwnd):
        try:
            r_ctrl = auto.ControlFromHandle(r_hwnd)
            if not r_ctrl:
                continue
            r_name = (r_ctrl.Name or "").strip()
            if expected_lower in r_name.lower():
                return r_ctrl, r_name
            for ctrl, _ in auto.WalkControl(r_ctrl, maxDepth=6):
                if ctrl.ControlTypeName == "DocumentControl":
                    doc_name = (ctrl.Name or "").strip()
                    if expected_lower in doc_name.lower():
                        return ctrl, doc_name
        except Exception:
            continue

    # 3. Fallback: walk dari root eb_win hingga depth 25 untuk mencari DocumentControl dengan title tsb
    try:
        for ctrl, _ in auto.WalkControl(eb_win, maxDepth=25):
            if ctrl.ControlTypeName == "DocumentControl":
                doc_name = (ctrl.Name or "").strip()
                if expected_lower in doc_name.lower():
                    return ctrl, doc_name
    except Exception:
        pass

    return None, None


def run_inspect():
    with auto.UIAutomationInitializerInThread():
        print("[1] Mencari HWND Enterprise Browser secara manual (EnumWindows)...")
        found = find_enterprise_browser_hwnd()
        if not found:
            print("[SKIP] Jendela Enterprise Browser tidak ditemukan. Proses di-skip.")
            return

        eb_hwnd, win_title, win_class, rect = found
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if rect.left <= -10000 or width <= 0 or height <= 0:
            print(f"[SKIP] Enterprise Browser (HWND: {eb_hwnd}) sedang di-minimize. Restore dulu lalu ulangi.")
            return
        
        time.sleep(3)

        print(f"  [OK] Terkunci ke HWND: {eb_hwnd} | Class: '{win_class}' | Window: '{win_title}'")

        with WindowNoActivateGuard(eb_hwnd):
            eb_win = auto.ControlFromHandle(eb_hwnd)
            if not eb_win:
                print("[SKIP] Gagal membuat UIA Control dari HWND. Proses di-skip.")
                return

            print(f"[2] Mengecek title page '{TARGET_PAGE_TITLE}'...")
            doc_root, detected_title = find_target_document(eb_win, eb_hwnd, TARGET_PAGE_TITLE)

            if not doc_root:
                print(f"[SKIP] Title page '{TARGET_PAGE_TITLE}' belum terbaca di Enterprise Browser. Proses di-skip.")
                return

            print(f"  [OK] Title page terbaca: '{detected_title}' -> Membaca seluruh elemen...\n")

            # Baca URL jika tersedia
            current_url = "(tidak terbaca)"
            try:
                txt_url = eb_win.EditControl(searchDepth=6, AutomationId="txtUrl")
                if txt_url.Exists(maxSearchSeconds=0.8):
                    current_url = get_control_value(txt_url) or (txt_url.Name or "").strip()
            except Exception:
                pass

            lines = []
            lines.append("=" * 95)
            lines.append(f"INSPECT ELEMENT ENTERPRISE BROWSER | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            lines.append(f"Locked HWND  : {eb_hwnd} ({win_class})")
            lines.append(f"Window Title : {win_title}")
            lines.append(f"Page Title   : {detected_title}")
            lines.append(f"Current URL  : {current_url}")
            lines.append("=" * 95)

            skip_empty_containers = {"PaneControl", "GroupControl", "CustomControl"}
            idx = 0

            for ctrl, depth in auto.WalkControl(doc_root, maxDepth=30):
                try:
                    ctype = ctrl.ControlTypeName or ""
                    auto_id = (ctrl.AutomationId or "").strip()
                    name = (ctrl.Name or "").strip().replace("\r", " ").replace("\n", " ")
                    cls_name = (ctrl.ClassName or "").strip()
                    val = get_control_value(ctrl).replace("\r", " ").replace("\n", " ")

                    if ctype in skip_empty_containers and not auto_id and not name:
                        continue

                    r = ctrl.BoundingRectangle
                    is_vis = r.width() > 0 and r.height() > 0
                    vis_tag = f"VISIBLE ({r.width()}x{r.height()})" if is_vis else "HIDDEN"

                    idx += 1
                    indent = "  " * min(depth, 10)

                    parts = [f"[{idx:03d}] {indent}{ctype}"]
                    if auto_id:
                        parts.append(f"AutoId='{auto_id}'")
                    if name:
                        short_name = name if len(name) <= 70 else name[:67] + "..."
                        parts.append(f"Name='{short_name}'")
                    if cls_name:
                        parts.append(f"Class='{cls_name}'")
                    if val and val != name:
                        short_val = val if len(val) <= 50 else val[:47] + "..."
                        parts.append(f"Value='{short_val}'")
                    parts.append(f"[{vis_tag}]")

                    lines.append(" | ".join(parts))
                except Exception:
                    continue

            lines.append("=" * 95)
            lines.append(f"Total elemen terbaca: {idx}")

            output_text = "\n".join(lines)
            print(output_text)

            dump_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eb_elements_dump.txt")
            with open(dump_path, "w", encoding="utf-8") as f:
                f.write(output_text)
            print(f"\n[SAVED] Output juga disimpan ke: {dump_path}")


if __name__ == "__main__":
    run_inspect()