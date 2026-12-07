# core/form_filler.py
import ctypes
from ctypes import wintypes
import os
import re
import time
import uiautomation as auto

from core.win32_uia import (
    RECT,
    wait_for_control,
    safe_click,
    safe_set_text,
    select_combobox_option,
    get_control_value,
    ensure_scrolled_into_view,
    find_render_hwnd_for_point,
    keep_behind_active_window,
    post_mouse_click_bg,
    post_key_bg,
    post_text_chars_bg,
    VK_BACK,
    VK_DOWN,
    VK_RETURN,
    VK_TAB,
    VK_CONTROL,
    WM_KEYDOWN,
    WM_KEYUP,
    user32,
)

OPEN_TICKET_TITLE = "Open Ticket - CBOSS MAHAGA"
OPEN_TICKET_URL = "https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket/index"

VK_SPACE = 0x20
VK_HOME = 0x24
VK_DELETE = 0x2E
VK_F5 = 0x74
WM_MOUSEWHEEL = 0x020A
VK_SHIFT = 0x10
VK_ESCAPE = 0x1B
VK_DELETE = 0x2E
WM_ACTIVATE = 0x0006
WA_ACTIVE = 1
WM_SETFOCUS = 0x0007
WM_CHAR = 0x0102

_kernel32 = ctypes.windll.kernel32
_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT

# Konstanta Win32 untuk dialog Open File (#32770) di background
WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
BM_CLICK = 0x00F5
WM_COMMAND = 0x0111
IDOK = 1
FILE_NAME_CTRL_ID = 1148  # 0x047C (Edit / ComboBoxEx32 File name pada #32770)
SMTO_ABORTIFHUNG = 0x0002

SUPPORTED_UPLOAD_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".bmp",
    ".gif",
    ".webp",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".txt",
    ".csv",
    ".zip",
    ".rar",
}

_u32_dlg = ctypes.WinDLL("user32", use_last_error=True)
_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_u32_dlg.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_u32_dlg.EnumWindows.restype = wintypes.BOOL
_u32_dlg.EnumChildWindows.argtypes = [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM]
_u32_dlg.EnumChildWindows.restype = wintypes.BOOL
_u32_dlg.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_u32_dlg.GetClassNameW.restype = ctypes.c_int
_u32_dlg.IsWindowVisible.argtypes = [wintypes.HWND]
_u32_dlg.IsWindowVisible.restype = wintypes.BOOL
_u32_dlg.IsWindow.argtypes = [wintypes.HWND]
_u32_dlg.IsWindow.restype = wintypes.BOOL
_u32_dlg.GetDlgCtrlID.argtypes = [wintypes.HWND]
_u32_dlg.GetDlgCtrlID.restype = ctypes.c_int
_u32_dlg.SendMessageTimeoutW.argtypes = [
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    ctypes.c_void_p,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
_u32_dlg.SendMessageTimeoutW.restype = ctypes.c_ssize_t


class OpenTicketFormFiller:
    def __init__(
        self,
        browser_session,
        log_callback=None,
        on_site_step_done=None,
        on_confirm_submit=None,
    ):
        self.browser = browser_session
        self.log_callback = log_callback
        self.on_site_step_done = on_site_step_done
        self.on_confirm_submit = on_confirm_submit or getattr(
            browser_session, "on_confirm_submit", None
        )

    def _log(self, msg):
        print(msg)
        if self.log_callback:
            self.log_callback(msg)

    @property
    def root(self):
        return self.browser.window

    def _check_not_minimized(self):
        if hasattr(self.browser, "ensure_not_minimized"):
            self.browser.ensure_not_minimized()

    def _get_page_render_target(self):
        """Ambil (render_hwnd, cx, cy) area halaman web di background tanpa mencuri fokus."""
        win = (
            self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
            if hasattr(self.browser, "refresh_window")
            else self.root
        )
        target_ctrl = None
        if win and win.Exists(0, 0):
            doc = win.DocumentControl(searchDepth=20)
            if self._is_dom_box_rendered(doc):
                target_ctrl = doc
            else:
                form_grp = win.GroupControl(AutomationId="form_ticket", searchDepth=25)
                if self._is_dom_box_rendered(form_grp):
                    target_ctrl = form_grp
                elif self._is_dom_box_rendered(win):
                    target_ctrl = win

        if not target_ctrl:
            return None, 0, 0

        rect = target_ctrl.BoundingRectangle
        cx = (rect.left + rect.right) // 2
        cy = min(rect.top + 80, (rect.top + rect.bottom) // 2)
        render_hwnd = find_render_hwnd_for_point(self.browser.hwnd, cx, cy)
        return render_hwnd, cx, cy

    def _scroll_page_to_top_bg(self):
        """Paksa halaman/tab ke paling atas (seperti tekan HOME) di background tanpa mencuri fokus."""
        self._check_not_minimized()
        win = (
            self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
            if hasattr(self.browser, "refresh_window")
            else self.root
        )

        # 1. Reset posisi scroll vertikal via UIA ScrollPattern pada DocumentControl
        if win and win.Exists(0, 0):
            doc = win.DocumentControl(searchDepth=20)
            if doc.Exists(0, 0):
                try:
                    sp = doc.GetScrollPattern()
                    if sp and getattr(sp, "VerticallyScrollable", False):
                        no_scroll = getattr(auto.ScrollPattern, "NoScrollValue", -1.0)
                        sp.SetScrollPercent(no_scroll, 0.0)
                except Exception:
                    pass

        # 2. Kirim WM_MOUSEWHEEL ke atas + tombol VK_HOME ke render_hwnd di background
        render_hwnd, cx, cy = self._get_page_render_target()
        if render_hwnd:
            try:
                wheel_wparam = (120 * 15) << 16
                wheel_lparam = ((cy & 0xFFFF) << 16) | (cx & 0xFFFF)
                user32.PostMessageW(render_hwnd, WM_MOUSEWHEEL, wheel_wparam, wheel_lparam)
                time.sleep(0.04)
                post_key_bg(render_hwnd, VK_HOME, send_char=False)
                time.sleep(0.04)
                post_key_bg(render_hwnd, VK_HOME, send_char=False)
            except Exception:
                pass

    def _navigate_open_ticket_url_bg(self, url=OPEN_TICKET_URL):
        """Arahkan ulang URL Open Ticket di background tanpa mencuri fokus."""
        self._check_not_minimized()
        self._log(f"[Next Site] Mengarahkan ulang URL ke {url} ...")

        # 1. Jika browser_session sudah punya method navigasi URL, langsung pakai
        for method_name in ("open_url", "navigate", "navigate_to", "goto", "go_to_url"):
            fn = getattr(self.browser, method_name, None)
            if callable(fn):
                fn(url)
                return

        # 2. Fallback: isi Address Bar browser di background lalu tekan Enter
        win = (
            self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
            if hasattr(self.browser, "refresh_window")
            else self.root
        )
        if not win or not win.Exists(0, 0):
            raise RuntimeError("Window browser tidak ditemukan saat akan mengarahkan ulang URL.")

        addr_edit = None
        for ctrl, _ in auto.WalkControl(win, maxDepth=15):
            try:
                if ctrl.ControlTypeName != "EditControl":
                    continue
                nm = (getattr(ctrl, "Name", "") or "").lower()
                val = get_control_value(ctrl).strip().lower()
                if (
                    any(k in nm for k in ("address", "alamat", "url", "search or enter"))
                    or val.startswith("http")
                    or "cboss.mahaga-pratama.co.id" in val
                ):
                    addr_edit = ctrl
                    break
            except Exception:
                continue

        if not addr_edit:
            raise RuntimeError("Address bar browser tidak ditemukan untuk mengarahkan ulang URL.")

        rect = addr_edit.BoundingRectangle
        cx = (rect.left + rect.right) // 2
        cy = (rect.top + rect.bottom) // 2

        post_mouse_click_bg(self.browser.hwnd, cx, cy, parent_hwnd=self.browser.hwnd)
        time.sleep(0.05)

        try:
            vp = addr_edit.GetValuePattern()
            if vp:
                vp.SetValue(url)
            else:
                raise RuntimeError("No ValuePattern")
        except Exception:
            safe_set_text(
                addr_edit,
                url,
                clear_first=True,
                parent_hwnd=self.browser.hwnd,
                press_enter=False,
                require_focus_before_enter=False,
            )

        time.sleep(0.05)
        post_key_bg(self.browser.hwnd, VK_RETURN, send_char=False)

    def _has_open_ticket_indicator(self, win, target_title):
        if not win or not win.Exists(0, 0):
            return False, ""

        win_name = (win.Name or "").strip()
        if win_name == target_title or target_title in win_name:
            return True, f"Window.Name='{win_name}'"

        for ctrl_type in ("TabItemControl", "TextControl", "DocumentControl"):
            finder = getattr(win, ctrl_type)(Name=target_title, searchDepth=30)
            if finder.Exists(0, 0):
                return True, f"{ctrl_type}(Name)='{target_title}'"

            sub_finder = getattr(win, ctrl_type)(SubName=target_title, searchDepth=30)
            if sub_finder.Exists(0, 0):
                matched_name = (sub_finder.Name or "").strip()
                return True, f"{ctrl_type}(SubName)='{matched_name}'"

        return False, win_name

    def wait_for_open_ticket_title(self, attempts=3, timeout_per_attempt=5.0):
        last_seen = ""
        for attempt in range(1, attempts + 1):
            self._check_not_minimized()
            self._log(
                f"[Step 1/{attempts}] Cek title/tab '{OPEN_TICKET_TITLE}' "
                f"(percobaan {attempt}/{attempts}, timeout {timeout_per_attempt:.0f}s)..."
            )
            deadline = time.time() + timeout_per_attempt
            while time.time() < deadline:
                self._check_not_minimized()
                win = (
                    self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
                    if hasattr(self.browser, "refresh_window")
                    else self.root
                )
                matched, detail = self._has_open_ticket_indicator(win, OPEN_TICKET_TITLE)
                if detail:
                    last_seen = detail
                if matched:
                    self._log(f"[Step 1] Terdeteksi cocok via {detail} (percobaan {attempt}).")
                    self._scroll_page_to_top_bg()
                    time.sleep(0.1)
                    return True

                time.sleep(0.3)

            self._log(
                f"[Step 1] Percobaan {attempt}/{attempts} belum cocok "
                f"(terakhir terbaca: {last_seen or '-'})."
            )

        raise RuntimeError(
            f"Title/tab '{OPEN_TICKET_TITLE}' tidak terbaca setelah {attempts}x percobaan "
            f"(terakhir terbaca: {last_seen or '-'})."
        )

    def select_ticket_type_customer(self, ticket_type_value="CUSTOMER"):
        """Auto-scroll & pilih opsi ticket_type di background tanpa mencuri fokus."""
        self._check_not_minimized()
        self._scroll_page_to_top_bg()
        self._log("[Step 2] Mencari dropdown ticket_type ('p_ticket_type')...")
        combo_type = wait_for_control(
            lambda: self.root.ComboBoxControl(AutomationId="p_ticket_type", searchDepth=35),
            timeout=5.0,
            require_visible=False,
        )
        if not combo_type:
            raise RuntimeError("Dropdown ticket_type ('p_ticket_type') tidak ditemukan.")

        ensure_scrolled_into_view(combo_type, parent_hwnd=self.browser.hwnd)

        cur_val = get_control_value(combo_type).strip()
        if cur_val.lower() == str(ticket_type_value).strip().lower():
            self._log(f"[Step 2] Ticket type sudah '{ticket_type_value}'.")
            return

        self._log(f"[Step 2] Memilih ticket_type '{ticket_type_value}' di background...")
        if select_combobox_option(
            combo_type,
            ticket_type_value,
            case_insensitive=True,
            parent_hwnd=self.browser.hwnd,
        ):
            time.sleep(0.15)
            self._log(f"[Step 2] Ticket type '{ticket_type_value}' terpilih.")
            return

        try:
            combo_type.Select(ticket_type_value)
            time.sleep(0.15)
            self._log(f"[Step 2] Ticket type '{ticket_type_value}' terpilih via SelectPattern.")
            return
        except Exception:
            pass

        list_item = wait_for_control(
            lambda: self.root.ListItemControl(Name=ticket_type_value, searchDepth=35),
            timeout=1.5,
        )
        if list_item and safe_click(list_item, parent_hwnd=self.browser.hwnd):
            time.sleep(0.15)
            self._log(f"[Step 2] Ticket type '{ticket_type_value}' terpilih via list item.")
            return

        raise RuntimeError(f"Gagal memilih ticket_type '{ticket_type_value}' di background.")

    def _find_subscriber_link_control(self, search_root):
        form_group = search_root.GroupControl(AutomationId="form_ticket", searchDepth=25)
        containers = [form_group] if form_group.Exists(0, 0) else [search_root]
        if search_root not in containers:
            containers.append(search_root)

        for container in containers:
            ctrl = container.HyperlinkControl(
                ClassName="open_list_subscriber",
                searchDepth=35,
            )
            if ctrl.Exists(0, 0):
                return ctrl, "HyperlinkControl(ClassName='open_list_subscriber')"

            ctrl_by_id = container.HyperlinkControl(
                AutomationId="create",
                ClassName="open_list_subscriber",
                searchDepth=35,
            )
            if ctrl_by_id.Exists(0, 0):
                return ctrl_by_id, "HyperlinkControl(AutoId='create', ClassName='open_list_subscriber')"

        return None, ""

    def _is_subscriber_dialog_open(self):
        lbl_exact = self.root.TextControl(Name="Subscriber List", searchDepth=35)
        if lbl_exact.Exists(0, 0):
            return True, "TextControl Name='Subscriber List'"

        lbl_partial = self.root.TextControl(SubName="Subscriber List", searchDepth=35)
        if lbl_partial.Exists(0, 0):
            matched_text = (lbl_partial.Name or "").strip()
            return True, f"TextControl SubName match ('{matched_text}')"

        return False, ""

    def open_subscriber_list_dialog(self, timeout=6.0):
        self._check_not_minimized()
        self._log("[Step 3] Mencari tombol buka Subscriber List ('open_list_subscriber')...")

        btn_open_sub = None
        matched_by = ""
        find_deadline = time.time() + 5.0
        while time.time() < find_deadline:
            self._check_not_minimized()
            win = (
                self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
                if hasattr(self.browser, "refresh_window")
                else self.root
            )
            ctrl, desc = self._find_subscriber_link_control(win)
            if ctrl:
                btn_open_sub = ctrl
                matched_by = desc
                break
            time.sleep(0.3)

        if not btn_open_sub:
            raise RuntimeError(
                "HyperlinkControl 'open_list_subscriber' (AutoId='create') tidak ditemukan."
            )

        ensure_scrolled_into_view(btn_open_sub, parent_hwnd=self.browser.hwnd)
        rect = btn_open_sub.BoundingRectangle
        offscreen = False
        try:
            offscreen = bool(btn_open_sub.IsOffscreen)
        except Exception:
            pass

        self._log(
            f"[Step 3] Ditemukan via {matched_by} "
            f"[rect=({rect.left},{rect.top},{rect.right},{rect.bottom}), offscreen={offscreen}]."
        )

        self._log("[Step 3] Klik 'open_list_subscriber' via PostMessageW / UIA...")
        safe_click(btn_open_sub, parent_hwnd=self.browser.hwnd)
        time.sleep(0.3)

        opened, dialog_info = self._is_subscriber_dialog_open()
        if not opened:
            icon_text = btn_open_sub.TextControl(Name="\uf002", searchDepth=3)
            if icon_text.Exists(0, 0):
                self._log("[Step 3] Coba klik elemen anak TextControl ('') via PostMessageW / UIA...")
                safe_click(icon_text, parent_hwnd=self.browser.hwnd)
                time.sleep(0.3)
                opened, dialog_info = self._is_subscriber_dialog_open()

        if not opened:
            self._log("[Step 3] Fallback InvokePattern / LegacyIAccessible pada 'open_list_subscriber'...")
            safe_click(btn_open_sub, parent_hwnd=self.browser.hwnd, prefer_uia=True)
            time.sleep(0.3)
            opened, dialog_info = self._is_subscriber_dialog_open()

        self._log("[Step 4] Menunggu dialog 'Subscriber List' terbuka...")
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._check_not_minimized()
            opened, dialog_info = self._is_subscriber_dialog_open()
            if opened:
                self._log(f"[Step 4] Dialog 'Subscriber List' terdeteksi ({dialog_info}).")
                return True
            time.sleep(0.3)

        raise RuntimeError(
            f"Dialog 'Subscriber List' tidak muncul dalam {timeout:.0f} detik setelah klik."
        )

    def _find_subscriber_modal_control(self, timeout=5.0):
        """Cari modal Subscriber List via AutoId='list_subscriber_modal' atau fallback via 'Filter 1'."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._check_not_minimized()
            win = (
                self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
                if hasattr(self.browser, "refresh_window")
                else self.root
            )
            modal = win.GroupControl(AutomationId="list_subscriber_modal", searchDepth=25)
            if modal.Exists(0, 0):
                return modal

            for ctrl, _ in auto.WalkControl(win, maxDepth=22):
                try:
                    if (
                        ctrl.ControlTypeName == "TextControl"
                        and "filter 1" in (ctrl.Name or "").strip().lower()
                        and not ctrl.IsOffscreen
                    ):
                        parent = ctrl.GetParentControl()
                        while parent is not None:
                            aid = (getattr(parent, "AutomationId", "") or "").strip()
                            cls = (getattr(parent, "ClassName", "") or "").strip().lower()
                            if aid == "list_subscriber_modal" or "modal" in cls:
                                return parent
                            parent = parent.GetParentControl()
                        return win
                except Exception:
                    continue

            time.sleep(0.25)
        return None

    def _find_filter1_combobox(self, inquiry_form):
        combos = []
        for ctrl, _ in auto.WalkControl(inquiry_form, maxDepth=8):
            if ctrl.ControlTypeName == "ComboBoxControl":
                aid = (ctrl.AutomationId or "").strip()
                cls = (ctrl.ClassName or "").strip()
                if aid != "p_qoperator1" and "form-control" in cls:
                    combos.append(ctrl)
        return combos[0] if combos else None

    def _find_qvalue1_edit(self, container):
        edit = container.EditControl(AutomationId="p_qvalue1", searchDepth=15)
        if edit.Exists(0, 0):
            return edit
        for ctrl, _ in auto.WalkControl(container, maxDepth=15):
            try:
                if (
                    ctrl.ControlTypeName == "EditControl"
                    and (getattr(ctrl, "AutomationId", "") or "").strip() == "p_qvalue1"
                    and not ctrl.IsOffscreen
                ):
                    return ctrl
            except Exception:
                continue
        return None

    def _collect_row_texts(self, row_ctrl):
        texts = []
        for sub, _ in auto.WalkControl(row_ctrl, maxDepth=5):
            try:
                if getattr(sub, "IsOffscreen", False):
                    continue
                nm = (sub.Name or "").strip()
                if nm:
                    texts.append(nm)
            except Exception:
                continue
        return texts

    def _find_matching_subscriber_row(self, modal, site_id):
        table = modal.TableControl(AutomationId="list_cust_table", searchDepth=12)
        if not table.Exists(0, 0):
            return None, []

        target = str(site_id).strip().lower()
        if not target:
            return None, []

        for child in table.GetChildren():
            try:
                if child.ControlTypeName != "DataItemControl":
                    continue
                texts = self._collect_row_texts(child)
                if not texts:
                    continue

                joined_low = " | ".join(texts).lower()
                if "subscriber id" in joined_low and "customer name" in joined_low:
                    continue

                if any(target == t.lower() or target in t.lower() for t in texts):
                    return child, texts
            except Exception:
                continue

        return None, []

    def _wait_search_result_ready(self, modal, site_id, post_search_delay=0.5, wait_timeout=4.0):
        self._log(
            f"[Step 5] Klik Search selesai. Menunggu {int(post_search_delay * 1000)}ms "
            f"sebelum membaca hasil '{site_id}'..."
        )
        time.sleep(post_search_delay)

        deadline = time.time() + wait_timeout
        last_texts = []
        while time.time() < deadline:
            self._check_not_minimized()
            matched_row, texts = self._find_matching_subscriber_row(modal, site_id)
            if matched_row is not None and texts:
                last_texts = texts
                return matched_row, texts
            time.sleep(0.2)

        return None, last_texts

    def _clean_excel_str(self, val):
        if val is None:
            return ""
        s = str(val)
        if s.strip().lower() == "nan":
            return ""
        return s.strip()

    def _find_form_ticket_container(self):
        win = (
            self.browser.refresh_window(title_substr=OPEN_TICKET_TITLE)
            if hasattr(self.browser, "refresh_window")
            else self.root
        )
        form_grp = win.GroupControl(AutomationId="form_ticket", searchDepth=25)
        if form_grp.Exists(2, 0):
            return form_grp
        return win

    def _find_edit_by_name_or_autoid(self, container, autoid=None, name=None):
        if autoid:
            ctrl = container.EditControl(AutomationId=autoid, searchDepth=25)
            if ctrl.Exists(0, 0):
                return ctrl
        if name:
            ctrl = container.EditControl(Name=name, searchDepth=25)
            if ctrl.Exists(0, 0):
                return ctrl
        for c, _ in auto.WalkControl(container, maxDepth=20):
            try:
                if c.ControlTypeName != "EditControl":
                    continue
                c_aid = (getattr(c, "AutomationId", "") or "").strip()
                c_name = (getattr(c, "Name", "") or "").strip()
                if autoid and c_aid == autoid:
                    return c
                if name and c_name == name:
                    return c
            except Exception:
                continue
        return None

    def _find_submit_button(self, form_container):
        scopes = [form_container]
        if self.root and self.root not in scopes:
            scopes.append(self.root)

        for scope in scopes:
            btn = scope.ButtonControl(Name="Submit", searchDepth=25)
            if btn.Exists(0, 0) and self._is_dom_box_rendered(btn):
                return btn

            for ctrl, _ in auto.WalkControl(scope, maxDepth=25):
                try:
                    if ctrl.ControlTypeName != "ButtonControl":
                        continue
                    nm = (getattr(ctrl, "Name", "") or "").strip().lower()
                    if nm == "submit" and self._is_dom_box_rendered(ctrl):
                        return ctrl
                except Exception:
                    continue
        return None

    def _ask_submit_confirmation(self, site_id, mode_label="Open Ticket"):
        callback = self.on_confirm_submit or getattr(
            self.browser, "on_confirm_submit", None
        )
        if not callable(callback):
            return True

        guard = getattr(self.browser, "no_activate_guard", None)
        if guard:
            guard.disable()
        try:
            return bool(callback(site_id, mode_label))
        finally:
            if guard:
                guard.enable()

    def _find_trouble_category_combobox(self, form_ticket):
        """Cari ComboBoxControl Trouble Category (Class='input-xlarge' tanpa AutoId)."""
        lbl_top = None
        lbl = form_ticket.TextControl(Name="Trouble Category", searchDepth=25)
        if lbl.Exists(0, 0):
            try:
                lbl_top = lbl.BoundingRectangle.top
            except Exception:
                lbl_top = None

        candidates = []
        for c, _ in auto.WalkControl(form_ticket, maxDepth=22):
            try:
                if c.ControlTypeName != "ComboBoxControl":
                    continue
                if not self._is_dom_box_rendered(c):
                    continue
                aid = (getattr(c, "AutomationId", "") or "").strip()
                cls = (getattr(c, "ClassName", "") or "").strip()
                if aid == "" and "input-xlarge" in cls:
                    candidates.append(c)
            except Exception:
                continue

        if not candidates:
            return None

        if lbl_top is not None:
            candidates.sort(
                key=lambda ctrl: abs(ctrl.BoundingRectangle.top - lbl_top)
            )
        return candidates[0]

    def _get_chosen_selected_text(self, chosen_grp):
        """Ambil teks terpilih saat ini pada container jQuery Chosen tanpa terblokir IsOffscreen."""
        for c, _ in auto.WalkControl(chosen_grp, maxDepth=3):
            try:
                if c.ControlTypeName == "TextControl" and self._is_dom_box_rendered(c):
                    txt = (c.Name or "").strip()
                    if txt and txt not in ("\uf0d7", "\uf0d8", "\uf002"):
                        return txt
            except Exception:
                continue
        return ""

    def _find_chosen_search_edit(self, chosen_grp):
        """Ambil EditControl search di dalam p_problem_map_chosen yang aktif (bukan left=-9999px)."""
        try:
            c_rect = chosen_grp.BoundingRectangle
        except Exception:
            c_rect = None

        for c, _ in auto.WalkControl(chosen_grp, maxDepth=6):
            try:
                if c.ControlTypeName != "EditControl":
                    continue
                if not self._is_dom_box_rendered(c):
                    continue
                s_rect = c.BoundingRectangle
                if s_rect.left < 0:
                    continue
                if c_rect and abs(s_rect.left - c_rect.left) > 60:
                    continue
                return c
            except Exception:
                continue
        return None

    def _native_snap_control(self, ctrl, focus=False):
        """
        Snap elemen langsung ke viewport via UIA ScrollItemPattern.ScrollIntoView()
        dan SetFocus() native Chromium (seperti saat memilih ComboBox p_ticket_category)
        tanpa mencuri window aktif user.
        """
        if not ctrl:
            return
        fg_before = user32.GetForegroundWindow()
        try:
            sip = ctrl.GetScrollItemPattern()
            if sip:
                sip.ScrollIntoView()
        except Exception:
            pass

        if focus:
            try:
                ctrl.SetFocus()
            except Exception:
                pass

        try:
            ensure_scrolled_into_view(ctrl, parent_hwnd=self.browser.hwnd)
        except Exception:
            pass

        if fg_before and fg_before != self.browser.hwnd:
            keep_behind_active_window(self.browser.hwnd, fg_before, restore_foreground=True)

    def _is_rect_in_window_viewport(self, ctrl, top_pad=55, bottom_pad=110):
        """Cek koordinat BoundingRectangle kontrol benar-benar berada di dalam area layar jendela browser."""
        try:
            rect = ctrl.BoundingRectangle
            if not rect or (rect.right - rect.left) <= 0:
                return False
            w_rect = RECT()
            user32.GetWindowRect(self.browser.hwnd, ctypes.byref(w_rect))
            return rect.top >= (w_rect.top + top_pad) and rect.bottom <= (w_rect.bottom - bottom_pad)
        except Exception:
            return False

    def _snap_problem_map_to_viewport(self, form_container, chosen_grp):
        """
        Snap baris Problem Map ke viewport secara instan (tanpa scroll manual):
        1. Snap & SetFocus() ke kontrol native (<select>/<button>) tepat di bawah Problem Map
           (p_status / Trouble Category / Submit) agar Blink langsung men-snap viewport ke bawah.
        2. Snap langsung ke TextControl(Name='Problem Map') dan p_problem_map_chosen.
        """
        scopes = [form_container]
        if self.root and self.root not in scopes:
            scopes.append(self.root)

        pm_label = None
        lower_native_ctrl = None
        submit_btn = None

        for scope in scopes:
            if pm_label is None:
                lbl = scope.TextControl(Name="Problem Map", searchDepth=25)
                if self._is_dom_box_rendered(lbl):
                    pm_label = lbl

            if lower_native_ctrl is None:
                for finder in (
                    lambda s=scope: s.ComboBoxControl(AutomationId="p_status", searchDepth=25),
                    lambda s=scope: self._find_trouble_category_combobox(s),
                ):
                    try:
                        cand = finder()
                        if cand and self._is_dom_box_rendered(cand):
                            lower_native_ctrl = cand
                            break
                    except Exception:
                        continue

            if submit_btn is None:
                btn = scope.ButtonControl(Name="Submit", searchDepth=25)
                if self._is_dom_box_rendered(btn):
                    submit_btn = btn

        # 1. Paksa Blink snap viewport ke kontrol native (<select> / <button>) tepat di bawah Problem Map
        if lower_native_ctrl is not None:
            self._native_snap_control(lower_native_ctrl, focus=True)
            time.sleep(0.12)
        elif submit_btn is not None:
            self._native_snap_control(submit_btn, focus=True)
            time.sleep(0.12)

        # 2. Snap tepat ke label TextControl Name='Problem Map' & container p_problem_map_chosen
        if pm_label is not None:
            self._native_snap_control(pm_label, focus=False)
            time.sleep(0.08)
        self._native_snap_control(chosen_grp, focus=False)
        time.sleep(0.1)

        # 3. Verifikasi koordinat aktual terhadap layar browser; jika masih di bawah viewport, snap via Submit + Problem Map
        if not self._is_rect_in_window_viewport(chosen_grp, top_pad=55, bottom_pad=90):
            if submit_btn is not None:
                self._native_snap_control(submit_btn, focus=True)
                time.sleep(0.12)
            if pm_label is not None:
                self._native_snap_control(pm_label, focus=False)
                time.sleep(0.08)
            self._native_snap_control(chosen_grp, focus=False)
            time.sleep(0.1)

    def _clear_chosen_search_input(self, search_edit, s_hwnd):
        """Bersihkan total isi input pencarian Chosen sebelum mengetik agar tidak menumpuk saat retry."""
        if s_hwnd:
            user32.PostMessageW(s_hwnd, WM_KEYDOWN, VK_CONTROL, 1)
            user32.PostMessageW(s_hwnd, WM_KEYDOWN, ord("A"), 1)
            user32.PostMessageW(s_hwnd, WM_KEYUP, ord("A"), 1 | (3 << 30))
            user32.PostMessageW(s_hwnd, WM_KEYUP, VK_CONTROL, 1 | (3 << 30))
            time.sleep(0.03)
            post_key_bg(s_hwnd, VK_BACK, send_char=False)
            time.sleep(0.02)
            post_key_bg(s_hwnd, VK_DELETE, send_char=False)
            time.sleep(0.04)

        if search_edit is not None and self._is_dom_box_rendered(search_edit):
            try:
                if get_control_value(search_edit):
                    vp = search_edit.GetValuePattern()
                    if vp and not vp.IsReadOnly:
                        vp.SetValue("")
                        time.sleep(0.04)
            except Exception:
                pass
            if s_hwnd:
                user32.PostMessageW(s_hwnd, WM_KEYDOWN, VK_CONTROL, 1)
                user32.PostMessageW(s_hwnd, WM_KEYDOWN, ord("A"), 1)
                user32.PostMessageW(s_hwnd, WM_KEYUP, ord("A"), 1 | (3 << 30))
                user32.PostMessageW(s_hwnd, WM_KEYUP, VK_CONTROL, 1 | (3 << 30))
                time.sleep(0.02)
                post_key_bg(s_hwnd, VK_BACK, send_char=False)
                time.sleep(0.03)

    def _focus_webview_render_bg(self, render_hwnd):
        """
        Aktifkan fokus internal WebView2 (Chrome_WidgetWin_1 -> Chrome_RenderWidgetHostHWND)
        agar kursor input aktif & event keyup Chosen jalan walau EB tertimpa window lain,
        tanpa mencuri window aktif user.
        """
        if not render_hwnd:
            return
        fg_before = user32.GetForegroundWindow()

        # Kumpulkan rantai HWND dari Chrome_RenderWidgetHostHWND naik ke top-level EB
        chain = []
        cur = render_hwnd
        seen = set()
        while cur and cur not in seen:
            seen.add(cur)
            chain.append(cur)
            if cur == self.browser.hwnd:
                break
            cur = user32.GetParent(cur)
        if self.browser.hwnd and self.browser.hwnd not in seen:
            chain.append(self.browser.hwnd)

        # Kirim WM_ACTIVATE & WM_SETFOCUS dari top-level turun ke render_hwnd
        for h in reversed(chain):
            user32.SendMessageW(h, WM_ACTIVATE, WA_ACTIVE, 0)
            user32.SendMessageW(h, WM_SETFOCUS, 0, 0)

        # Set thread-local focus ke render_hwnd agar Blink mengaktifkan kursor input
        cur_tid = _kernel32.GetCurrentThreadId()
        target_tid = user32.GetWindowThreadProcessId(render_hwnd, None)
        attached = False
        try:
            if target_tid and cur_tid != target_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.SetFocus(render_hwnd)
        except Exception:
            pass
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, target_tid, False)

        user32.SendMessageW(render_hwnd, WM_SETFOCUS, 0, 0)

        if fg_before and fg_before != self.browser.hwnd:
            keep_behind_active_window(self.browser.hwnd, fg_before, restore_foreground=True)

    def _clear_chosen_search_input(self, search_edit, s_hwnd):
        """Bersihkan total isi input pencarian Chosen sebelum mengetik ulang."""
        if s_hwnd:
            self._focus_webview_render_bg(s_hwnd)
            user32.PostMessageW(s_hwnd, WM_KEYDOWN, VK_CONTROL, 1)
            user32.PostMessageW(s_hwnd, WM_KEYDOWN, ord("A"), 1)
            user32.PostMessageW(s_hwnd, WM_KEYUP, ord("A"), 1 | (3 << 30))
            user32.PostMessageW(s_hwnd, WM_KEYUP, VK_CONTROL, 1 | (3 << 30))
            time.sleep(0.03)
            post_key_bg(s_hwnd, VK_BACK, send_char=False)
            time.sleep(0.02)
            post_key_bg(s_hwnd, VK_DELETE, send_char=False)
            time.sleep(0.04)

        if search_edit is not None and self._is_dom_box_rendered(search_edit):
            try:
                if get_control_value(search_edit):
                    vp = search_edit.GetValuePattern()
                    if vp and not vp.IsReadOnly:
                        vp.SetValue("")
                        time.sleep(0.03)
            except Exception:
                pass

    def _type_text_with_keyup_bg(self, hwnd, text, char_delay=0.025):
        """
        Ketik teks karakter demi karakter dengan WM_KEYDOWN + WM_CHAR + WM_KEYUP lengkap
        agar jQuery Chosen menangkap event 'keyup' dan me-refresh item list secara live.
        """
        if not hwnd or not text:
            return False

        for ch in str(text):
            if ch in ("\r", "\n"):
                continue

            vk_scan = user32.VkKeyScanW(ch)
            if vk_scan != -1:
                vk_code = vk_scan & 0xFF
                shift_state = (vk_scan >> 8) & 0xFF
                need_shift = bool(shift_state & 1)
                scan_code = user32.MapVirtualKeyW(vk_code, 0)
                lparam_down = 1 | (scan_code << 16)
                lparam_up = 1 | (scan_code << 16) | (3 << 30)

                if need_shift:
                    shift_sc = user32.MapVirtualKeyW(VK_SHIFT, 0)
                    user32.PostMessageW(hwnd, WM_KEYDOWN, VK_SHIFT, 1 | (shift_sc << 16))

                user32.PostMessageW(hwnd, WM_KEYDOWN, vk_code, lparam_down)
                user32.PostMessageW(hwnd, WM_CHAR, ord(ch), lparam_down)
                time.sleep(0.012)
                user32.PostMessageW(hwnd, WM_KEYUP, vk_code, lparam_up)

                if need_shift:
                    shift_sc = user32.MapVirtualKeyW(VK_SHIFT, 0)
                    user32.PostMessageW(
                        hwnd, WM_KEYUP, VK_SHIFT, 1 | (shift_sc << 16) | (3 << 30)
                    )
            else:
                user32.PostMessageW(hwnd, WM_CHAR, ord(ch), 1)

            time.sleep(char_delay)
        return True

    def _click_chosen_matching_item(self, chosen_grp, target_low, render_hwnd):
        """Klik langsung item hasil filter di dalam .chosen-results jika sudah muncul."""
        try:
            for c, _ in auto.WalkControl(chosen_grp, maxDepth=10):
                if c.ControlTypeName != "ListItemControl":
                    continue
                if not self._is_dom_box_rendered(c):
                    continue
                txt = (getattr(c, "Name", "") or "").strip()
                if not txt:
                    txt = get_control_value(c)
                txt_low = txt.lower()
                if not txt_low or "no results match" in txt_low:
                    continue
                if target_low == txt_low or target_low in txt_low:
                    r = c.BoundingRectangle
                    ix = (r.left + r.right) // 2
                    iy = (r.top + r.bottom) // 2
                    item_hwnd = (
                        find_render_hwnd_for_point(self.browser.hwnd, ix, iy) or render_hwnd
                    )
                    if item_hwnd and post_mouse_click_bg(
                        item_hwnd, ix, iy, parent_hwnd=self.browser.hwnd
                    ):
                        time.sleep(0.15)
                        return True
        except Exception:
            pass
        return False

    def _select_problem_map_chosen(self, form_ticket, problem_map_val):
        """
        Snap Problem Map ke viewport -> aktifkan fokus internal WebView2 di background ->
        klik p_problem_map_chosen -> clear kotak search -> ketik dengan WM_KEYDOWN/CHAR/KEYUP
        agar list Chosen me-refresh -> klik item cocok / Enter.
        """
        chosen_grp = wait_for_control(
            lambda: form_ticket.GroupControl(
                AutomationId="p_problem_map_chosen", searchDepth=25
            ),
            timeout=4.0,
            require_visible=False,
        )
        if not chosen_grp:
            raise RuntimeError("Element Problem Map ('p_problem_map_chosen') tidak ditemukan.")

        target_low = problem_map_val.lower()
        if self._get_chosen_selected_text(chosen_grp).lower() == target_low:
            self._log(f"[Step 7] Problem Map sudah '{problem_map_val}'.")
            return

        for attempt in range(3):
            fg_before = user32.GetForegroundWindow()

            # 1. Snap baris Problem Map ke viewport
            self._snap_problem_map_to_viewport(form_ticket, chosen_grp)

            # 2. Klik trigger p_problem_map_chosen & aktifkan fokus WebView2 di background
            c_rect = chosen_grp.BoundingRectangle
            cx = (c_rect.left + c_rect.right) // 2
            cy = c_rect.top + 14
            render_hwnd = find_render_hwnd_for_point(self.browser.hwnd, cx, cy)
            if render_hwnd:
                self._focus_webview_render_bg(render_hwnd)
                post_mouse_click_bg(render_hwnd, cx, cy, parent_hwnd=self.browser.hwnd)
            else:
                safe_click(chosen_grp, parent_hwnd=self.browser.hwnd)

            time.sleep(0.25)

            search_edit = wait_for_control(
                lambda: self._find_chosen_search_edit(chosen_grp),
                timeout=1.0,
                require_visible=False,
            )
            s_hwnd = render_hwnd
            if search_edit is not None and self._is_dom_box_rendered(search_edit):
                s_rect = search_edit.BoundingRectangle
                sx = (s_rect.left + s_rect.right) // 2
                sy = (s_rect.top + s_rect.bottom) // 2
                s_hwnd = find_render_hwnd_for_point(self.browser.hwnd, sx, sy) or render_hwnd
                if s_hwnd:
                    self._focus_webview_render_bg(s_hwnd)
                    post_mouse_click_bg(s_hwnd, sx, sy, parent_hwnd=self.browser.hwnd)
                else:
                    safe_click(search_edit, parent_hwnd=self.browser.hwnd)
                try:
                    search_edit.SetFocus()
                except Exception:
                    pass
                if s_hwnd:
                    self._focus_webview_render_bg(s_hwnd)

            if fg_before and fg_before != self.browser.hwnd:
                keep_behind_active_window(self.browser.hwnd, fg_before, restore_foreground=True)

            time.sleep(0.2)

            # 3. Clear isi sebelumnya lalu ketik dengan WM_KEYDOWN + WM_CHAR + WM_KEYUP
            self._clear_chosen_search_input(search_edit, s_hwnd)

            if s_hwnd:
                self._focus_webview_render_bg(s_hwnd)
                self._type_text_with_keyup_bg(s_hwnd, problem_map_val, char_delay=0.025)
                time.sleep(0.3)

                # 4. Pilih hasil: coba klik langsung item list Chosen yang terfilter
                if not self._click_chosen_matching_item(chosen_grp, target_low, s_hwnd):
                    # Fallback Enter
                    self._focus_webview_render_bg(s_hwnd)
                    post_key_bg(s_hwnd, VK_RETURN, send_char=False)
                    time.sleep(0.18)

                    # Jika belum terpilih, coba Arrow Down -> Enter
                    cur_mid = self._get_chosen_selected_text(chosen_grp).lower()
                    if not (cur_mid == target_low or target_low in cur_mid):
                        post_key_bg(s_hwnd, VK_DOWN, send_char=False)
                        time.sleep(0.1)
                        post_key_bg(s_hwnd, VK_RETURN, send_char=False)
                        time.sleep(0.18)

                # 5. Nudge Space + Backspace jika Chosen belum me-refresh list pada percobaan ini
                cur_chk = self._get_chosen_selected_text(chosen_grp).lower()
                if not (cur_chk == target_low or target_low in cur_chk):
                    self._focus_webview_render_bg(s_hwnd)
                    post_key_bg(s_hwnd, VK_SPACE, send_char=True)
                    time.sleep(0.15)
                    post_key_bg(s_hwnd, VK_BACK, send_char=False)
                    time.sleep(0.25)
                    if not self._click_chosen_matching_item(chosen_grp, target_low, s_hwnd):
                        post_key_bg(s_hwnd, VK_DOWN, send_char=False)
                        time.sleep(0.1)
                        post_key_bg(s_hwnd, VK_RETURN, send_char=False)
                        time.sleep(0.18)

            if fg_before and fg_before != self.browser.hwnd:
                keep_behind_active_window(self.browser.hwnd, fg_before, restore_foreground=True)

            time.sleep(0.25)

            cur_selected = self._get_chosen_selected_text(chosen_grp).lower()
            if cur_selected == target_low or target_low in cur_selected:
                time.sleep(0.4)  # Beri jeda AJAX CBOSS memuat opsi Trouble Category
                return

            # Tutup dropdown sebelum percobaan berikutnya (percobaan berikut akan clear ulang)
            if s_hwnd:
                post_key_bg(s_hwnd, VK_ESCAPE, send_char=False)
                time.sleep(0.15)

        raise RuntimeError(
            f"Opsi Problem Map '{problem_map_val}' gagal terpilih pada Chosen "
            f"(terbaca saat ini: '{self._get_chosen_selected_text(chosen_grp) or '-'}')."
        )
        
    def _is_dom_box_rendered(self, ctrl):
        """Cek elemen ada di UIA tree & punya ukuran > 0 (aman meski IsOffscreen=True saat window tertimpa)."""
        try:
            if not ctrl or not ctrl.Exists(0, 0):
                return False
            rect = ctrl.BoundingRectangle
            return rect and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0
        except Exception:
            return False

    def _commit_ticket_category_change(self, combo_cat):
        """Pastikan event onchange <select id='p_ticket_category'> terpicu walau EB tertimpa window lain."""
        try:
            rect = combo_cat.BoundingRectangle
            cx = (rect.left + rect.right) // 2
            cy = (rect.top + rect.bottom) // 2
            render_hwnd = find_render_hwnd_for_point(self.browser.hwnd, cx, cy)
            if render_hwnd:
                post_key_bg(render_hwnd, VK_RETURN, send_char=False)
                time.sleep(0.05)
                post_key_bg(render_hwnd, VK_TAB, send_char=False)
                time.sleep(0.15)
        except Exception:
            pass

    def _read_locked_ticket_category(self, form_container):
        """
        Cek apakah Ticket Category sudah terkunci/disabled sebagai TextControl statis
        (mis. TextControl Name='Ticket Category' diikuti TextControl Name='Eksternal').
        Mengembalikan string kategori jika terkunci, atau '' jika masih dropdown aktif.
        """
        lbl = form_container.TextControl(Name="Ticket Category", searchDepth=25)
        if not self._is_dom_box_rendered(lbl):
            return ""

        try:
            lbl_rect = lbl.BoundingRectangle
        except Exception:
            return ""

        candidates = []
        for c, _ in auto.WalkControl(form_container, maxDepth=22):
            try:
                if c.ControlTypeName != "TextControl":
                    continue
                if not self._is_dom_box_rendered(c):
                    continue
                txt = (getattr(c, "Name", "") or "").strip()
                if not txt or txt.lower() == "ticket category":
                    continue
                r = c.BoundingRectangle
                # Sejajar satu baris di sebelah kanan label 'Ticket Category'
                if abs(r.top - lbl_rect.top) <= 15 and r.left >= (lbl_rect.right - 5):
                    candidates.append((r.left, txt))
            except Exception:
                continue

        if candidates:
            candidates.sort(key=lambda item: item[0])
            return candidates[0][1]
        return ""

    def _find_no_ticket_nmt_edit(self, form_ticket):
        """
        Cari EditControl Ticket NMT baik dalam mode:
        - Terkunci/Update Ticket: EditControl AutoId='p_trouble' / Name='Ticket NMT'
        - Dinamis/Open Ticket: GroupControl AutoId='p_trouble' -> EditControl Name='No Ticket NMT'
        """
        # 1. Mode Update Ticket saat Ticket Category sudah terkunci (AutoId='p_trouble' langsung EditControl)
        edit_by_id = form_ticket.EditControl(AutomationId="p_trouble", searchDepth=25)
        if self._is_dom_box_rendered(edit_by_id):
            return edit_by_id

        # 2. Mode dinamis saat p_trouble berupa GroupControl pembungkus
        p_trouble = form_ticket.GroupControl(AutomationId="p_trouble", searchDepth=25)
        if self._is_dom_box_rendered(p_trouble):
            for lbl_name in ("No Ticket NMT", "Ticket NMT"):
                edit = p_trouble.EditControl(Name=lbl_name, searchDepth=10)
                if self._is_dom_box_rendered(edit):
                    return edit

            for c, _ in auto.WalkControl(p_trouble, maxDepth=10):
                try:
                    if c.ControlTypeName == "EditControl" and self._is_dom_box_rendered(c):
                        return c
                except Exception:
                    continue

        # 3. Fallback berdasarkan Name ('Ticket NMT' atau 'No Ticket NMT')
        for lbl_name in ("Ticket NMT", "No Ticket NMT"):
            edit_direct = form_ticket.EditControl(Name=lbl_name, searchDepth=25)
            if self._is_dom_box_rendered(edit_direct):
                return edit_direct

        return None
    
    # -------------------------------------------------------------------------
    # Helper Upload File Evidence ke elemen p_file (p_file_1, p_file_2, dst.)
    # -------------------------------------------------------------------------

    @staticmethod
    def _natural_sort_key(text):
        return [
            int(tok) if tok.isdigit() else tok.lower()
            for tok in re.split(r"(\d+)", str(text))
        ]

    def _resolve_single_file_candidate(self, raw_val, folder_path):
        val = self._clean_excel_str(raw_val)
        if not val:
            return None

        if os.path.isfile(val):
            return os.path.abspath(val)

        if folder_path and os.path.isdir(folder_path):
            joined = os.path.join(folder_path, val)
            if os.path.isfile(joined):
                return os.path.abspath(joined)

            target_low = val.lower()
            for entry in os.listdir(folder_path):
                full_p = os.path.join(folder_path, entry)
                if os.path.isfile(full_p) and entry.lower() == target_low:
                    return os.path.abspath(full_p)

        return None

    def _sort_files_by_newest_mtime(self, file_paths):
        """Urutkan daftar path file berdasarkan Date Modified paling terbaru (descending)."""
        def _mtime_key(p):
            try:
                mtime = os.path.getmtime(p)
            except OSError:
                mtime = 0.0
            return (mtime, self._natural_sort_key(os.path.basename(p)))

        return sorted(file_paths, key=_mtime_key, reverse=True)

    def _resolve_files_for_site(self, row_data, folder_path, site_id):
        """
        Kumpulkan daftar path file evidence untuk site_id:
        1. Cek kolom eksplisit di Excel jika diisi.
        2. Cek root folder_path: cari semua file yang namanya mengandung site_id
           (baik sama dengan site_id maupun mengandung seperti 'p{site_id}',
           '123{site_id}', '{site_id}40'), lalu urutkan berdasarkan Date Modified
           paling terbaru (descending) agar mendukung > 1 attachment.
        """
        resolved = []
        seen = set()

        def _add_path(p):
            if p and os.path.isfile(p):
                norm = os.path.normcase(os.path.abspath(p))
                if norm not in seen:
                    seen.add(norm)
                    resolved.append(os.path.abspath(p))

        # 1. Cek kolom eksplisit di Excel jika ada (mis. file_1, file_2, file, attachment, evidence, foto)
        numbered_keys = (
            "p_file_1",
            "file_1",
            "file 1",
            "p_file_2",
            "file_2",
            "file 2",
            "p_file_3",
            "file_3",
            "file 3",
        )
        for key in numbered_keys:
            if key in row_data:
                found = self._resolve_single_file_candidate(row_data.get(key), folder_path)
                if found:
                    _add_path(found)

        multi_keys = ("p_file", "file", "files", "attachment", "attachments", "evidence", "foto", "gambar")
        for key in multi_keys:
            raw = self._clean_excel_str(row_data.get(key))
            if not raw:
                continue
            parts = [part.strip() for part in re.split(r"[;|,]", raw) if part.strip()]
            for part in parts:
                found = self._resolve_single_file_candidate(part, folder_path)
                if found:
                    _add_path(found)

        if resolved:
            return resolved

        # 2. Scan langsung di root folder_path: ambil semua file yang mengandung site_id
        #    (mis. 'p{site_id}', '123{site_id}', '{site_id}40', atau '{site_id}'),
        #    lalu urutkan berdasarkan Date Modified paling terbaru.
        if not folder_path or not os.path.isdir(folder_path) or not site_id:
            return []

        site_low = site_id.strip().lower()
        root_matches = []

        try:
            entries = os.listdir(folder_path)
        except Exception:
            entries = []

        for entry in entries:
            if entry.startswith("~$") or entry.lower() == "thumbs.db":
                continue
            full_path = os.path.join(folder_path, entry)
            if not os.path.isfile(full_path):
                continue
            stem, ext = os.path.splitext(entry)
            if ext.lower() not in SUPPORTED_UPLOAD_EXTS:
                continue

            stem_low = stem.strip().lower()
            if site_low in stem_low:
                root_matches.append(full_path)

        if root_matches:
            for p in self._sort_files_by_newest_mtime(root_matches):
                _add_path(p)
            return resolved

        # 3. Fallback: cek subfolder dengan nama site_id jika di root folder tidak ada kecocokan
        sub_matches = []
        try:
            for entry in entries:
                sub_dir = os.path.join(folder_path, entry)
                if os.path.isdir(sub_dir) and entry.strip().lower() == site_low:
                    for sub_file in os.listdir(sub_dir):
                        if sub_file.startswith("~$") or sub_file.lower() == "thumbs.db":
                            continue
                        full_sub = os.path.join(sub_dir, sub_file)
                        ext = os.path.splitext(sub_file)[1].lower()
                        if os.path.isfile(full_sub) and ext in SUPPORTED_UPLOAD_EXTS:
                            sub_matches.append(full_sub)
        except Exception:
            pass

        for p in self._sort_files_by_newest_mtime(sub_matches):
            _add_path(p)

        return resolved

    def _find_p_file_buttons(self, form_ticket):
        """Temukan tombol input file p_file / p_file_1 / p_file_2 / dst. secara terurut."""
        found_by_aid = {}
        scopes = [form_ticket]
        if self.root and self.root not in scopes:
            scopes.append(self.root)

        for scope in scopes:
            for ctrl, _ in auto.WalkControl(scope, maxDepth=25):
                try:
                    if ctrl.ControlTypeName not in ("ButtonControl", "EditControl", "GroupControl"):
                        continue
                    aid = (getattr(ctrl, "AutomationId", "") or "").strip()
                    aid_low = aid.lower()
                    if not (aid_low == "p_file" or re.match(r"^p_file_\d+$", aid_low)):
                        continue
                    if not self._is_dom_box_rendered(ctrl):
                        continue
                    if aid_low not in found_by_aid:
                        found_by_aid[aid_low] = (aid, ctrl)
                except Exception:
                    continue
            if found_by_aid:
                break

        def _sort_key(item):
            aid_low = item[0]
            m = re.search(r"(\d+)$", aid_low)
            return int(m.group(1)) if m else 0

        return [val for _, val in sorted(found_by_aid.items(), key=_sort_key)]

    def _list_visible_file_dialogs(self):
        """Ambil daftar HWND dialog standar Windows (#32770) yang sedang tampil."""
        dialogs = []

        def _enum_cb(hwnd, _lparam):
            try:
                if _u32_dlg.IsWindowVisible(hwnd):
                    buf = ctypes.create_unicode_buffer(64)
                    _u32_dlg.GetClassNameW(hwnd, buf, 64)
                    if buf.value == "#32770":
                        dialogs.append(int(hwnd))
            except Exception:
                pass
            return True

        _u32_dlg.EnumWindows(_WNDENUMPROC(_enum_cb), 0)
        return dialogs

    def _wait_new_file_dialog(self, existing_dlgs, timeout=2.5):
        existing_set = set(existing_dlgs)
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._check_not_minimized()
            current = self._list_visible_file_dialogs()
            for hwnd in current:
                if hwnd not in existing_set:
                    return hwnd
            time.sleep(0.15)
        return None

    def _find_file_dialog_children(self, dlg_hwnd):
        """Cari Edit HWND (CtrlID 1148) & tombol Open HWND (CtrlID 1) di dalam dialog #32770."""
        edit_hwnd = None
        fallback_edit = None
        ok_btn_hwnd = None

        def _child_cb(child_hwnd, _lparam):
            nonlocal edit_hwnd, fallback_edit, ok_btn_hwnd
            try:
                buf = ctypes.create_unicode_buffer(64)
                _u32_dlg.GetClassNameW(child_hwnd, buf, 64)
                cls_name = buf.value
                ctrl_id = _u32_dlg.GetDlgCtrlID(child_hwnd)

                if cls_name == "Edit":
                    if ctrl_id == FILE_NAME_CTRL_ID:
                        edit_hwnd = int(child_hwnd)
                    elif fallback_edit is None:
                        fallback_edit = int(child_hwnd)
                elif cls_name == "Button" and ctrl_id == IDOK:
                    ok_btn_hwnd = int(child_hwnd)
            except Exception:
                pass
            return True

        _u32_dlg.EnumChildWindows(wintypes.HWND(dlg_hwnd), _WNDENUMPROC(_child_cb), 0)
        return edit_hwnd or fallback_edit, ok_btn_hwnd

    def _confirm_file_dialog_bg(self, dlg_hwnd, file_path):
        """Isi path file & klik Open pada dialog #32770 di background tanpa mencuri fokus."""
        abs_path = os.path.normpath(os.path.abspath(file_path))
        time.sleep(0.2)

        edit_hwnd, ok_btn_hwnd = self._find_file_dialog_children(dlg_hwnd)
        if not edit_hwnd:
            time.sleep(0.25)
            edit_hwnd, ok_btn_hwnd = self._find_file_dialog_children(dlg_hwnd)

        text_applied = False
        if edit_hwnd:
            res = ctypes.c_size_t(0)
            path_buf = ctypes.c_wchar_p(abs_path)
            ok_send = _u32_dlg.SendMessageTimeoutW(
                wintypes.HWND(edit_hwnd),
                WM_SETTEXT,
                0,
                ctypes.cast(path_buf, ctypes.c_void_p),
                SMTO_ABORTIFHUNG,
                2000,
                ctypes.byref(res),
            )
            if ok_send:
                text_applied = True

        # Fallback UIA jika Edit HWND Win32 tidak terdeteksi langsung
        if not text_applied:
            try:
                dlg_ctrl = auto.ControlFromHandle(dlg_hwnd)
                if dlg_ctrl and dlg_ctrl.Exists(1, 0):
                    uia_edit = dlg_ctrl.EditControl(Name="File name:", searchDepth=8)
                    if not uia_edit.Exists(0, 0):
                        uia_edit = dlg_ctrl.EditControl(searchDepth=8)
                    if uia_edit.Exists(0, 0):
                        vp = uia_edit.GetValuePattern()
                        if vp:
                            vp.SetValue(abs_path)
                            text_applied = True
            except Exception:
                pass

        if not text_applied:
            raise RuntimeError("Gagal mengisi path file ke dialog Open File Windows.")

        time.sleep(0.15)

        # Klik tombol Open (IDOK) di background
        if ok_btn_hwnd:
            res_btn = ctypes.c_size_t(0)
            _u32_dlg.SendMessageTimeoutW(
                wintypes.HWND(ok_btn_hwnd),
                BM_CLICK,
                0,
                None,
                SMTO_ABORTIFHUNG,
                2000,
                ctypes.byref(res_btn),
            )
        else:
            user32.PostMessageW(dlg_hwnd, WM_COMMAND, IDOK, 0)

        # Tunggu dialog #32770 tertutup
        close_deadline = time.time() + 3.5
        retried_enter = False
        while time.time() < close_deadline:
            if not _u32_dlg.IsWindow(wintypes.HWND(dlg_hwnd)) or not _u32_dlg.IsWindowVisible(
                wintypes.HWND(dlg_hwnd)
            ):
                time.sleep(0.3)
                return True

            if not retried_enter and (close_deadline - time.time()) < 2.0:
                retried_enter = True
                if edit_hwnd:
                    post_key_bg(edit_hwnd, VK_RETURN, send_char=False)
                else:
                    user32.PostMessageW(dlg_hwnd, WM_COMMAND, IDOK, 0)

            time.sleep(0.15)

        raise RuntimeError(
            f"Dialog Open File tidak tertutup setelah memilih '{os.path.basename(abs_path)}'."
        )

    def _upload_single_file_to_control(self, file_btn, file_path, slot_label):
        """Klik tombol p_file* dan selesaikan dialog upload Windows di background."""
        ensure_scrolled_into_view(file_btn, parent_hwnd=self.browser.hwnd)
        existing_dlgs = self._list_visible_file_dialogs()

        # Percobaan 1: klik normal background (PostMessageW / UIA)
        safe_click(file_btn, parent_hwnd=self.browser.hwnd)
        dlg_hwnd = self._wait_new_file_dialog(existing_dlgs, timeout=1.8)

        # Percobaan 2: fallback InvokePattern / LegacyIAccessible pada <input type="file">
        if not dlg_hwnd:
            safe_click(file_btn, parent_hwnd=self.browser.hwnd, prefer_uia=True)
            dlg_hwnd = self._wait_new_file_dialog(existing_dlgs, timeout=3.2)

        if not dlg_hwnd:
            raise RuntimeError(
                f"Dialog pemilihan file Windows tidak muncul setelah klik '{slot_label}'."
            )

        self._confirm_file_dialog_bg(dlg_hwnd, file_path)

    def upload_evidence_files(self, form_ticket, row_data, folder_path):
        """
        Upload file evidence berdasarkan site_id ke elemen p_file_1, p_file_2, dst.
        Jika ditemukan > 1 file yang mengandung site_id di root folder, ambil file
        dengan Date Modified paling terbaru sesuai jumlah slot attachment yang tersedia.
        """
        self._check_not_minimized()
        site_id = self._clean_excel_str(row_data.get("site_id"))
        files = self._resolve_files_for_site(row_data, folder_path, site_id)

        if not files:
            self._log(
                f"[Step 7] Tidak ada file evidence untuk Site ID '{site_id}', melewati upload p_file."
            )
            return

        file_buttons = self._find_p_file_buttons(form_ticket)
        if not file_buttons:
            raise RuntimeError("Elemen upload file ('p_file' / 'p_file_1') tidak ditemukan di form.")

        matched_names = ", ".join(os.path.basename(p) for p in files)
        self._log(
            f"[Step 7] Ditemukan {len(files)} file untuk '{site_id}' "
            f"(urut Date Modified terbaru): [{matched_names}]"
        )

        uploaded_count = 0
        for idx, file_path in enumerate(files):
            if idx > 0:
                # Re-query slot p_file berikutnya (tunggu singkat jika slot ke-2 baru aktif setelah upload ke-1)
                wait_slot_deadline = time.time() + 0.8
                while time.time() < wait_slot_deadline:
                    refreshed_buttons = self._find_p_file_buttons(form_ticket)
                    if len(refreshed_buttons) > idx:
                        file_buttons = refreshed_buttons
                        break
                    time.sleep(0.15)

                if idx >= len(file_buttons):
                    self._log(
                        f"[Step 7] Slot attachment pada form hanya tersedia {len(file_buttons)} "
                        f"({uploaded_count} file terbaru sudah terunggah)."
                    )
                    break

            aid_label, target_btn = file_buttons[idx]
            file_name = os.path.basename(file_path)
            self._log(
                f"[Step 7] Mengunggah file terbaru #{idx + 1} "
                f"ke '{aid_label}': {file_name}..."
            )
            self._upload_single_file_to_control(target_btn, file_path, aid_label)
            uploaded_count += 1
            self._log(f"[Step 7] Berhasil memilih file '{file_name}' pada '{aid_label}'.")

    def fill_detail_ticket_category_action_indication_remarks(
        self, row_data, folder_path=None, skip_confirm_callback=None
    ):
        """
        Auto-scroll & isi element pada bagian DETAIL:
        - ComboBoxControl AutoId='p_ticket_category' <- row_data['trouble']
        - EditControl Name='Action' <- row_data['action']
        - EditControl AutoId='p_indication' <- row_data['indication']
        - EditControl Name='Remarks' <- row_data['remark']
        - Problem Map ('p_problem_map_chosen') <- row_data['problem_map']
        - Trouble Category <- row_data['trouble_category']
        - Upload file evidence ke p_file_1 / p_file_2 (jika tersedia di folder_path / Excel)
        - Cek 'Skip Submit Confirmation', klik Submit, & tunggu jeda redirect 3 detik
        """
        self._check_not_minimized()
        site_id = self._clean_excel_str(row_data.get("site_id"))
        trouble_val = self._clean_excel_str(row_data.get("trouble"))
        action_val = self._clean_excel_str(row_data.get("action"))
        indication_val = self._clean_excel_str(row_data.get("indication"))
        remark_val = self._clean_excel_str(row_data.get("remark"))
        problem_map_val = self._clean_excel_str(
            row_data.get("problem_map") or row_data.get("problem map")
        )
        trouble_category_val = self._clean_excel_str(
            row_data.get("trouble_category") or row_data.get("trouble category")
        )
        nmt_tt_val = self._clean_excel_str(
            row_data.get("nmt_tt") or row_data.get("no_ticket_nmt") or row_data.get("no ticket nmt")
        )

        form_ticket = self._find_form_ticket_container()

        # 1. Ticket Category -> Cek apakah sudah terkunci (TextControl) atau masih ComboBox aktif
        combo_cat = None
        effective_trouble_val = trouble_val
        locked_cat = self._read_locked_ticket_category(form_ticket)

        combo_probe = form_ticket.ComboBoxControl(
            AutomationId="p_ticket_category", searchDepth=25
        )
        if self._is_dom_box_rendered(combo_probe):
            if not getattr(combo_probe, "IsEnabled", True):
                cur_disabled_val = get_control_value(combo_probe).strip() or locked_cat
                effective_trouble_val = cur_disabled_val or trouble_val
                self._log(
                    f"[Step 7] Ticket Category ('p_ticket_category') sudah terisi & disabled "
                    f"('{effective_trouble_val}'), skip pengisian."
                )
            elif trouble_val:
                combo_cat = combo_probe
                self._log(
                    f"[Step 7] Mengisi Ticket Category ('p_ticket_category') = '{trouble_val}'..."
                )
                ensure_scrolled_into_view(combo_cat, parent_hwnd=self.browser.hwnd)
                if not select_combobox_option(
                    combo_cat,
                    trouble_val,
                    case_insensitive=True,
                    parent_hwnd=self.browser.hwnd,
                ):
                    list_item = wait_for_control(
                        lambda: form_ticket.ListItemControl(Name=trouble_val, searchDepth=25),
                        timeout=1.5,
                        require_visible=False,
                    )
                    if not (list_item and safe_click(list_item, parent_hwnd=self.browser.hwnd)):
                        raise RuntimeError(f"Gagal memilih Ticket Category '{trouble_val}'.")

                self._commit_ticket_category_change(combo_cat)
                time.sleep(0.35)
            else:
                self._log("[Step 7] Kolom 'trouble' kosong, melewati Ticket Category.")
        elif locked_cat:
            effective_trouble_val = locked_cat
            self._log(
                f"[Step 7] Ticket Category sudah terisi & terkunci ('{locked_cat}'), "
                "skip pengisian p_ticket_category."
            )
        elif trouble_val:
            combo_cat = wait_for_control(
                lambda: form_ticket.ComboBoxControl(
                    AutomationId="p_ticket_category", searchDepth=25
                ),
                timeout=3.0,
                require_visible=False,
            )
            if combo_cat and getattr(combo_cat, "IsEnabled", True):
                ensure_scrolled_into_view(combo_cat, parent_hwnd=self.browser.hwnd)
                if not select_combobox_option(
                    combo_cat,
                    trouble_val,
                    case_insensitive=True,
                    parent_hwnd=self.browser.hwnd,
                ):
                    raise RuntimeError(f"Gagal memilih Ticket Category '{trouble_val}'.")
                self._commit_ticket_category_change(combo_cat)
                time.sleep(0.35)
            else:
                self._log(
                    "[Step 7] Dropdown 'p_ticket_category' tidak aktif/tidak tersedia, lanjut ke step berikutnya."
                )

        # 1b. Isi Ticket NMT ('p_trouble') dari kolom 'nmt_tt' jika kategori == 'Eksternal'
        if effective_trouble_val.lower() == "eksternal":
            if nmt_tt_val:
                self._log(
                    f"[Step 7] Trouble = 'Eksternal'. Mengisi Ticket NMT = '{nmt_tt_val}'..."
                )
                nmt_edit = wait_for_control(
                    lambda: self._find_no_ticket_nmt_edit(form_ticket),
                    timeout=2.5,
                    require_visible=False,
                )

                # Jika belum muncul karena onchange belum terpicu saat tertimpa window, re-trigger lalu tunggu lagi
                if not nmt_edit and combo_cat is not None:
                    safe_click(combo_cat, parent_hwnd=self.browser.hwnd)
                    time.sleep(0.1)
                    self._commit_ticket_category_change(combo_cat)
                    nmt_edit = wait_for_control(
                        lambda: self._find_no_ticket_nmt_edit(form_ticket),
                        timeout=3.5,
                        require_visible=False,
                    )

                if not nmt_edit:
                    raise RuntimeError(
                        "EditControl 'Ticket NMT' / 'p_trouble' tidak muncul/tidak ditemukan."
                    )

                if getattr(nmt_edit, "IsEnabled", True):
                    ensure_scrolled_into_view(nmt_edit, parent_hwnd=self.browser.hwnd)
                    if not safe_set_text(
                        nmt_edit,
                        nmt_tt_val,
                        clear_first=True,
                        parent_hwnd=self.browser.hwnd,
                        press_enter=False,
                        require_focus_before_enter=False,
                    ):
                        raise RuntimeError("Gagal mengisi field 'Ticket NMT'.")
                    time.sleep(0.35)
                else:
                    self._log("[Step 7] Field 'Ticket NMT' dalam keadaan disabled, melewati pengisian.")
            else:
                self._log(
                    "[Step 7] Trouble = 'Eksternal', tetapi kolom 'nmt_tt' kosong. Melewati Ticket NMT."
                )
        else:
            self._log(
                f"[Step 7] Trouble = '{effective_trouble_val or '-'}' (bukan Eksternal), melewati Ticket NMT."
            )

        # 2. Action -> EditControl Name='Action' dari kolom 'action'
        self._log("[Step 7] Mengisi Action dari kolom 'action'...")
        action_edit = wait_for_control(
            lambda: self._find_edit_by_name_or_autoid(form_ticket, name="Action"),
            timeout=4.0,
            require_visible=False,
        )
        if not action_edit:
            raise RuntimeError("EditControl 'Action' tidak ditemukan.")
        ensure_scrolled_into_view(action_edit, parent_hwnd=self.browser.hwnd)
        if not safe_set_text(
            action_edit,
            action_val,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=False,
        ):
            raise RuntimeError("Gagal mengisi field 'Action'.")
        time.sleep(0.35)

        # 3. Indication -> EditControl AutoId='p_indication' dari kolom 'indication'
        self._log("[Step 7] Mengisi Indication ('p_indication') dari kolom 'indication'...")
        indication_edit = wait_for_control(
            lambda: self._find_edit_by_name_or_autoid(
                form_ticket, autoid="p_indication", name="Indication"
            ),
            timeout=4.0,
            require_visible=False,
        )
        if not indication_edit:
            raise RuntimeError("EditControl 'p_indication' tidak ditemukan.")
        ensure_scrolled_into_view(indication_edit, parent_hwnd=self.browser.hwnd)
        if not safe_set_text(
            indication_edit,
            indication_val,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=False,
        ):
            raise RuntimeError("Gagal mengisi field 'Indication'.")
        time.sleep(0.35)

        # 4. Remarks -> EditControl Name='Remarks' dari kolom 'remark'
        self._log("[Step 7] Mengisi Remarks dari kolom 'remark'...")
        remarks_edit = wait_for_control(
            lambda: self._find_edit_by_name_or_autoid(form_ticket, name="Remarks"),
            timeout=4.0,
            require_visible=False,
        )
        if not remarks_edit:
            raise RuntimeError("EditControl 'Remarks' tidak ditemukan.")
        ensure_scrolled_into_view(remarks_edit, parent_hwnd=self.browser.hwnd)
        if not safe_set_text(
            remarks_edit,
            remark_val,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=False,
        ):
            raise RuntimeError("Gagal mengisi field 'Remarks'.")
        time.sleep(0.5)

        # 5. Problem Map -> GroupControl AutoId='p_problem_map_chosen' dari kolom 'problem_map'
        if problem_map_val:
            self._log(f"[Step 7] Mengisi Problem Map = '{problem_map_val}'...")
            self._select_problem_map_chosen(form_ticket, problem_map_val)
        else:
            self._log("[Step 7] Kolom 'problem_map' kosong, melewati Problem Map.")

        # 6. Trouble Category -> ComboBoxControl Class='input-xlarge' (tanpa AutoId) dari kolom 'trouble_category'
        if trouble_category_val:
            self._log(f"[Step 7] Mengisi Trouble Category = '{trouble_category_val}'...")
            combo_trouble_cat = wait_for_control(
                lambda: self._find_trouble_category_combobox(form_ticket),
                timeout=4.0,
                require_visible=False,
            )
            if not combo_trouble_cat:
                raise RuntimeError("ComboBoxControl 'Trouble Category' tidak ditemukan.")

            ensure_scrolled_into_view(combo_trouble_cat, parent_hwnd=self.browser.hwnd)

            selected_tc = False
            tc_deadline = time.time() + 3.5
            while time.time() < tc_deadline:
                if select_combobox_option(
                    combo_trouble_cat,
                    trouble_category_val,
                    case_insensitive=True,
                    parent_hwnd=self.browser.hwnd,
                ):
                    selected_tc = True
                    break
                time.sleep(0.25)

            if not selected_tc:
                list_item = wait_for_control(
                    lambda: form_ticket.ListItemControl(Name=trouble_category_val, searchDepth=25),
                    timeout=1.5,
                    require_visible=False,
                )
                if not (list_item and safe_click(list_item, parent_hwnd=self.browser.hwnd)):
                    raise RuntimeError(f"Gagal memilih Trouble Category '{trouble_category_val}'.")
            time.sleep(0.15)
        else:
            self._log("[Step 7] Kolom 'trouble_category' kosong, melewati Trouble Category.")

        # 7. Upload file evidence ke elemen p_file_1 / p_file_2 (jika tersedia)
        self.upload_evidence_files(form_ticket, row_data, folder_path)

        # 8. Cari tombol Submit & cek checkbox 'Skip Submit Confirmation' (sama dengan Update Ticket)
        submit_btn = wait_for_control(
            lambda: self._find_submit_button(form_ticket),
            timeout=4.0,
            require_visible=False,
        )
        if not submit_btn:
            raise RuntimeError("Tombol 'Submit' pada halaman Open Ticket tidak ditemukan.")

        ensure_scrolled_into_view(submit_btn, parent_hwnd=self.browser.hwnd)
        time.sleep(0.2)

        skip_confirm = (
            bool(skip_confirm_callback()) if callable(skip_confirm_callback) else False
        )
        if not skip_confirm:
            self._log(
                f"[Open TT] Menunggu konfirmasi user sebelum Submit untuk Site ID '{site_id}'..."
            )
            if not self._ask_submit_confirmation(site_id, "Open Ticket"):
                self._log(
                    f"[Open TT] Submit dibatalkan oleh user untuk Site ID '{site_id}'."
                )
                return "OPEN_TT_CANCELLED"

        # 9. Klik Submit & tunggu jeda redirect 3 detik
        self._log(f"[Open TT] Mengklik tombol Submit untuk Site ID '{site_id}'...")
        if not safe_click(submit_btn, parent_hwnd=self.browser.hwnd):
            if not safe_click(
                submit_btn, parent_hwnd=self.browser.hwnd, prefer_uia=True
            ):
                raise RuntimeError(
                    f"Gagal mengklik tombol Submit pada Open Ticket untuk '{site_id}'."
                )

        self._log("[Open TT] Menunggu jeda redirect 3 detik setelah Submit...")
        time.sleep(3.0)

        # Verifikasi apakah halaman sudah redirect keluar dari Open Ticket
        cur_title = (
            self.browser.get_page_title()
            if hasattr(self.browser, "get_page_title")
            else ""
        )
        if OPEN_TICKET_TITLE.lower() in cur_title.lower():
            self._log(
                "[Open TT] Halaman masih di Open Ticket, mencoba klik ulang Submit..."
            )
            safe_click(submit_btn, parent_hwnd=self.browser.hwnd, prefer_uia=True)
            time.sleep(3.0)

        self._log(
            f"[Open TT] Open Ticket selesai disubmit untuk Site ID '{site_id}'."
        )
        return "SUKSES"

    def search_and_fill_open_ticket(
        self,
        row_data,
        folder_path,
        skip_confirm_callback=None,
    ):
        self._check_not_minimized()
        site_id = str(row_data.get("site_id") or "").strip()
        if not site_id or site_id.lower() == "nan":
            raise ValueError("Kolom site_id kosong pada baris Excel.")

        modal = self._find_subscriber_modal_control(timeout=5.0)
        if not modal:
            raise RuntimeError("Modal 'list_subscriber_modal' tidak ditemukan.")

        inquiry_form = modal.GroupControl(AutomationId="form_inquery", searchDepth=15)
        if not inquiry_form.Exists(0, 0):
            inquiry_form = modal

        # 1. Pilih 'subscriber number' pada ComboBoxControl Filter 1
        self._log(f"[Step 5] Memilih filter 'subscriber number' untuk Site ID: {site_id}")
        filter1_combo = self._find_filter1_combobox(inquiry_form)
        if not filter1_combo:
            raise RuntimeError("ComboBox Filter 1 pada Subscriber List tidak ditemukan.")

        if not select_combobox_option(
            filter1_combo, "subscriber number", case_insensitive=True, parent_hwnd=self.browser.hwnd
        ):
            raise RuntimeError("Gagal memilih opsi 'subscriber number' pada Filter 1.")
        time.sleep(0.1)

        # 2. Isi site_id ke EditControl AutoId='p_qvalue1' & klik Search
        qvalue1 = wait_for_control(lambda: self._find_qvalue1_edit(inquiry_form), timeout=3.0)
        if not qvalue1:
            raise RuntimeError("Field input 'p_qvalue1' pada Subscriber List tidak ditemukan.")

        ok_fill = safe_set_text(
            qvalue1,
            site_id,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=True,
        )
        if not ok_fill:
            raise RuntimeError(f"Gagal mengisi Site ID '{site_id}' ke 'p_qvalue1'.")
        time.sleep(0.1)

        search_btn = inquiry_form.ButtonControl(Name="Search", searchDepth=10)
        if not search_btn.Exists(2, 0):
            raise RuntimeError("Tombol Search pada Subscriber List tidak ditemukan.")
        safe_click(search_btn, parent_hwnd=self.browser.hwnd)

        # 3. Tunggu 500ms setelah Search & pastikan site_id terbaca di elemen tabel
        matched_row, row_texts = self._wait_search_result_ready(
            modal,
            site_id,
            post_search_delay=0.5,
            wait_timeout=4.0,
        )
        if not matched_row:
            self._log(f"[Step 5] Site ID '{site_id}' tidak terbaca pada elemen tabel setelah Search.")
            return "Site ID tidak ditemukan"

        self._log(f"[Step 5] Site ID '{site_id}' terbaca pada hasil tabel: {' | '.join(row_texts[:4])}")

        # 4. Pastikan tidak ada teks 'Pending Ticket Available' sebelum klik Choose
        row_texts_low = [t.lower() for t in row_texts]
        if any("pending ticket available" in t for t in row_texts_low):
            self._log(
                f"[Step 5] Terdeteksi 'Pending Ticket Available' untuk Site ID '{site_id}', "
                "tombol Choose tidak diklik."
            )
            return "PENDING_TICKET_REDIRECT_UPDATE_TT"

        choose_btn = None
        for c, _ in auto.WalkControl(matched_row, maxDepth=4):
            try:
                if getattr(c, "IsOffscreen", False):
                    continue
                if c.ControlTypeName == "ButtonControl" and (
                    (c.AutomationId or "").strip().lower() == "dipilih"
                    or (c.Name or "").strip().lower() == "choose"
                ):
                    choose_btn = c
                    break
            except Exception:
                continue

        if not choose_btn:
            raise RuntimeError(
                f"Tombol Choose ('dipilih') untuk Site ID '{site_id}' tidak ditemukan "
                f"(isi baris: {row_texts})."
            )

        self._log(
            f"[Step 6] Site ID '{site_id}' valid & bebas Pending Ticket. "
            "Klik Choose ('dipilih') lalu tunggu 500ms..."
        )
        if not safe_click(choose_btn, parent_hwnd=self.browser.hwnd):
            raise RuntimeError(f"Gagal mengklik tombol Choose ('dipilih') untuk Site ID '{site_id}'.")

        time.sleep(0.5)

        # 5. Isi seluruh form Open Ticket, cek Skip Submit Confirmation, & klik Submit
        return self.fill_detail_ticket_category_action_indication_remarks(
            row_data,
            folder_path=folder_path,
            skip_confirm_callback=skip_confirm_callback,
        )

    def run_step_until_subscriber_dialog(self, ticket_type_value="CUSTOMER"):
        self._check_not_minimized()
        self.wait_for_open_ticket_title(attempts=3, timeout_per_attempt=5.0)
        self.select_ticket_type_customer(ticket_type_value=ticket_type_value)
        self.open_subscriber_list_dialog(timeout=6.0)
        self._log("Tahap 1-4 selesai: Dialog 'Subscriber List' sudah terbuka.")
        return True