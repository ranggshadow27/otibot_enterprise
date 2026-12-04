# core/browser_session.py
import time
import uiautomation as auto

from core.win32_uia import (
    find_enterprise_browser_window,
    is_window_minimized,
    wait_for_control,
    safe_set_text,
    safe_click,
    select_tab_bg,
)
from utils.config import (
    BROWSER_WINDOW_KEYWORD,
    URL_OPEN_TICKET,
    TITLE_OPEN_TICKET,
    TITLE_LOGIN,
    TITLE_DASHBOARD,
    PAGE_LOAD_TIMEOUT,
    LOGIN_WAIT_SECONDS,
)

try:
    from utils.config import URL_TICKET_LIST
except ImportError:
    if "/ticket/index" in URL_OPEN_TICKET:
        URL_TICKET_LIST = URL_OPEN_TICKET.replace(
            "/ticket/index", "/ticket_list_snt/index"
        )
    else:
        URL_TICKET_LIST = (
            "https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket_list_snt/index"
        )

OPEN_TICKET_DEFAULT_URL = "https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket/index"
BSS_LOGIN_TITLE = TITLE_LOGIN or "BSS - MAHAGA"
DASHBOARD_DEFAULT_TITLE = TITLE_DASHBOARD or "Dashboard - CBOSS MAHAGA"
TIMEOUT_ROUNDS = 3
TIMEOUT_PER_ROUND = 5.0

LOGIN_BOX_STATIC_TEXTS = {
    "welcome back",
    "please login to acces your account.",
    "please login to access your account.",
    "remember me",
    "forgot password?",
}

LOGIN_ERROR_KEYWORDS = (
    "salah password",
    "password salah",
    "tidak aktif",
    "tidak ditemukan",
    "tidak terdaftar",
    "user tidak",
    "username tidak",
    "kredensial",
    "sisa ",
    "gagal",
)


class EnterpriseBrowserSession:
    def __init__(self, log_callback=None, on_otp_required=None, no_activate_guard=None):
        self.hwnd = None
        self.window = None
        self.log_callback = log_callback
        self.on_otp_required = on_otp_required
        self.no_activate_guard = no_activate_guard

    def _log(self, msg):
        print(msg)
        if self.log_callback:
            self.log_callback(msg)

    def ensure_not_minimized(self):
        if self.hwnd and is_window_minimized(self.hwnd):
            raise RuntimeError(
                "Jendela 'Enterprise Browser' dalam kondisi minimized. "
                "Biarkan jendela terbuka (boleh di latar belakang/samping), jangan di-minimize."
            )

    def lock_browser(self):
        hwnd, title = find_enterprise_browser_window(BROWSER_WINDOW_KEYWORD)
        if not hwnd:
            raise RuntimeError(
                "Jendela 'Enterprise Browser' tidak ditemukan. Pastikan aplikasi Enterprise Browser sudah dibuka."
            )
        if is_window_minimized(hwnd):
            raise RuntimeError(
                "Jendela 'Enterprise Browser' dalam kondisi minimized. Silakan restore/buka jendela browser terlebih dahulu."
            )

        self.hwnd = hwnd
        self.window = auto.ControlFromHandle(hwnd)
        self._log(f"Browser terkunci (background): {title} (HWND: {hwnd})")
        return self.window

    def refresh_window(self, title_substr=None):
        if not self.hwnd:
            return self.lock_browser()
        self.ensure_not_minimized()
        self.window = auto.ControlFromHandle(self.hwnd)
        return self.window

    def is_title_present(self, expected_title):
        """Cek apakah title tab atau DocumentControl mengandung `expected_title` (sama seperti RoboTMO)."""
        if not self.window:
            self.lock_browser()
        self.ensure_not_minimized()

        expected_lower = str(expected_title or "").strip().lower()
        if not expected_lower:
            return False

        try:
            tab = self.window.TabItemControl(SubName=expected_title)
            if tab.Exists(maxSearchSeconds=0.25):
                return True

            for ctrl, _ in auto.WalkControl(self.window, maxDepth=15):
                if ctrl.ControlTypeName == "DocumentControl":
                    doc_name = (ctrl.Name or "").strip()
                    if expected_lower in doc_name.lower():
                        return True
        except Exception:
            pass
        return False

    def activate_target_tab(self):
        """Aktifkan tab Open Ticket / BSS - Mahaga di background jika ada multi-tab."""
        if not self.window:
            return
        try:
            ot_tab = self.window.TabItemControl(SubName=TITLE_OPEN_TICKET)
            bss_tab = self.window.TabItemControl(SubName="BSS - Mahaga")
            if ot_tab.Exists(maxSearchSeconds=0.3):
                if select_tab_bg(ot_tab):
                    self._log(f"  [OK] Tab '{TITLE_OPEN_TICKET}' aktif di background.")
                    time.sleep(0.2)
            elif bss_tab.Exists(maxSearchSeconds=0.3):
                if select_tab_bg(bss_tab):
                    self._log("  [OK] Tab 'BSS - Mahaga' aktif di background.")
                    time.sleep(0.2)
        except Exception:
            pass

    def _collect_tab_and_doc_titles(self):
        if not self.window:
            self.lock_browser()
        self.ensure_not_minimized()

        titles = []

        try:
            for idx in range(1, 10):
                tab_item = self.window.TabItemControl(foundIndex=idx, searchDepth=10)
                if not tab_item.Exists(0, 0):
                    break
                name = (tab_item.Name or "").strip()
                if name and name.lower() != "enterprise browser":
                    titles.append(name)
        except Exception:
            pass

        try:
            for idx in range(1, 6):
                doc = self.window.DocumentControl(foundIndex=idx, searchDepth=20)
                if not doc.Exists(0, 0):
                    break
                name = (doc.Name or "").strip()
                if name and name.lower() != "enterprise browser":
                    titles.append(name)
        except Exception:
            pass

        try:
            def scan_header(ctrl, depth=0):
                if depth > 14:
                    return
                ctype = ctrl.ControlTypeName
                if ctype in ("TabItemControl", "TextControl", "DocumentControl"):
                    val = (ctrl.Name or "").strip()
                    if (
                        val
                        and val.lower() != "enterprise browser"
                        and ("cboss" in val.lower() or "mahaga" in val.lower() or "bss" in val.lower())
                    ):
                        titles.append(val)
                for ch in ctrl.GetChildren():
                    scan_header(ch, depth + 1)

            scan_header(self.window)
        except Exception:
            pass

        seen = set()
        unique_titles = []
        for t in titles:
            if t not in seen:
                seen.add(t)
                unique_titles.append(t)
        return unique_titles

    def get_page_title(self):
        titles = self._collect_tab_and_doc_titles()
        return titles[0] if titles else ""

    def _get_current_url(self):
        if not self.window:
            self.lock_browser()
        txt_url = self.window.EditControl(searchDepth=8, AutomationId="txtUrl")
        if not txt_url.Exists(0, 0):
            return ""
        try:
            vp = txt_url.GetValuePattern()
            if vp and vp.Value:
                return vp.Value.strip()
        except Exception:
            pass
        try:
            lp = txt_url.GetLegacyIAccessiblePattern()
            if lp and lp.Value:
                return lp.Value.strip()
        except Exception:
            pass
        return (txt_url.Name or "").strip()

    def navigate_to(self, url):
        """Arahkan Enterprise Browser ke URL target di background via txtUrl."""
        if not self.window:
            self.lock_browser()
        self.ensure_not_minimized()

        self._log(f"Navigasi ke: {url}")

        url_box = self.window.EditControl(AutomationId="txtUrl", searchDepth=8)
        if not url_box.Exists(0, 0):
            raise RuntimeError(
                "Address bar 'txtUrl' tidak ditemukan. Pastikan jendela yang terkunci adalah Enterprise Browser."
            )

        ok = safe_set_text(
            url_box,
            url,
            clear_first=True,
            parent_hwnd=self.hwnd,
            press_enter=True,
            require_focus_before_enter=True,
        )
        if not ok:
            raise RuntimeError("Gagal mengisi / mengirim URL ke address bar 'txtUrl' di background.")

    def _navigate_url_5x3(self, url, expected_titles):
        """Navigasi ke `url` dengan mekanisme retry 5 detik x 3 percobaan (sama seperti RoboTMO)."""
        if not self.window:
            self.lock_browser()
        self.ensure_not_minimized()

        url_box = self.window.EditControl(AutomationId="txtUrl", searchDepth=8)
        if not url_box.Exists(0, 0):
            raise RuntimeError(
                "Address bar 'txtUrl' tidak ditemukan. Pastikan jendela yang terkunci adalah Enterprise Browser."
            )

        for attempt in range(1, TIMEOUT_ROUNDS + 1):
            self.ensure_not_minimized()
            self._log(f"  > Navigasi URL [{attempt}/{TIMEOUT_ROUNDS}]: {url}")
            ok = safe_set_text(
                url_box,
                url,
                clear_first=True,
                parent_hwnd=self.hwnd,
                press_enter=True,
                require_focus_before_enter=True,
            )
            if not ok:
                self._log(
                    f"  [WARNING] Gagal mengisi/memfokuskan URL pada percobaan {attempt}/{TIMEOUT_ROUNDS}."
                )
                time.sleep(1.0)
                continue

            time.sleep(0.8)
            end_time = time.time() + max(1.0, TIMEOUT_PER_ROUND - 0.8)
            while time.time() < end_time:
                self.ensure_not_minimized()
                for title in expected_titles:
                    if self.is_title_present(title):
                        self._log(
                            f"  [OK] Halaman '{title}' terdeteksi pada percobaan {attempt}/{TIMEOUT_ROUNDS}."
                        )
                        return title
                time.sleep(0.35)

            self._log(
                f"  [WARNING] Halaman belum merespons setelah {TIMEOUT_PER_ROUND:.0f} detik "
                f"(Percobaan {attempt}/{TIMEOUT_ROUNDS})."
            )

        return None

    def _wait_title_5x3(self, expected_title):
        for attempt in range(1, TIMEOUT_ROUNDS + 1):
            self.ensure_not_minimized()
            self._log(
                f"  > Cek title '{expected_title}' [{attempt}/{TIMEOUT_ROUNDS}] "
                f"(timeout {TIMEOUT_PER_ROUND:.0f}s)..."
            )
            end_time = time.time() + TIMEOUT_PER_ROUND
            while time.time() < end_time:
                self.ensure_not_minimized()
                if self.is_title_present(expected_title):
                    self._log(f"  [OK] Title '{expected_title}' terdeteksi!")
                    return True
                time.sleep(0.35)
        return False

    def refresh_open_ticket_page(self, wait_seconds=1.2):
        """Refresh / navigasi ulang ke URL_OPEN_TICKET untuk site_id berikutnya."""
        target_url = URL_OPEN_TICKET or OPEN_TICKET_DEFAULT_URL
        matched = self._navigate_url_5x3(target_url, expected_titles=(TITLE_OPEN_TICKET,))
        if not matched:
            final_title = self.get_page_title()
            raise RuntimeError(
                f"Gagal memuat ulang halaman '{TITLE_OPEN_TICKET}'. Title terbaca: '{final_title or '(kosong)'}'"
            )
        time.sleep(max(0.2, wait_seconds - 0.8))
        return True

    def navigate_to_ticket_list(self, wait_seconds=1.2):
        """Arahkan ke halaman ticket_list_snt/index saat terdeteksi Pending Ticket Available."""
        self.navigate_to(URL_TICKET_LIST)
        time.sleep(wait_seconds)
        return True

    def wait_for_any_title(self, expected_titles, timeout=PAGE_LOAD_TIMEOUT):
        deadline = time.time() + timeout
        expected_lower = [t.lower() for t in expected_titles]
        last_seen = ""

        while time.time() < deadline:
            self.ensure_not_minimized()
            for idx, exp_title in enumerate(expected_titles):
                if self.is_title_present(exp_title):
                    return exp_title, exp_title

            candidates = self._collect_tab_and_doc_titles()
            if candidates:
                last_seen = " | ".join(candidates)
            for cand in candidates:
                cand_lower = cand.lower()
                for idx, exp in enumerate(expected_lower):
                    if exp in cand_lower:
                        return expected_titles[idx], cand
            time.sleep(0.35)

        return None, last_seen

    def ensure_open_ticket_page(self, username, password):
        """
        Saat user klik Start:
        1. Arahkan ke URL Open Ticket: https://cboss.mahaga-pratama.co.id/BB_TICKETING/ticket/index
        2. Hanya jika title tab saat ini terbaca 'BSS - MAHAGA': jalankan logic login,
           pantau error kredensial setiap 0.3s hingga maksimal 10s, lalu jika title berganti
           menjadi 'Dashboard - CBOSS MAHAGA' langsung arahkan ke URL Open Ticket.
        3. Pastikan halaman 'Open Ticket - CBOSS MAHAGA' terbuka.
        """
        self.lock_browser()
        self.activate_target_tab()

        target_url = URL_OPEN_TICKET or OPEN_TICKET_DEFAULT_URL
        self._log(f"[Step 0] Mengarahkan ke URL Open Ticket: {target_url}")

        detected = self._navigate_url_5x3(
            target_url,
            expected_titles=(TITLE_OPEN_TICKET, BSS_LOGIN_TITLE, "BSS - MAHAGA", DASHBOARD_DEFAULT_TITLE),
        )
        if not detected:
            _, fallback_raw = self.wait_for_any_title(
                [TITLE_OPEN_TICKET, BSS_LOGIN_TITLE, "BSS - MAHAGA", DASHBOARD_DEFAULT_TITLE],
                timeout=PAGE_LOAD_TIMEOUT,
            )
            detected = fallback_raw

        # Handle login HANYA berjalan saat title tab saat ini terbaca 'BSS - MAHAGA'
        is_bss_login_tab = (
            self.is_title_present(BSS_LOGIN_TITLE)
            or self.is_title_present("BSS - MAHAGA")
            or ("bss - mahaga" in str(detected or "").lower())
        )

        if is_bss_login_tab:
            self._log("[Step 0] Title tab terbaca 'BSS - MAHAGA', menjalankan logic login...")
            self._perform_login(username, password)
            self.ensure_not_minimized()

            self._log("[Step 0] Mengarahkan kembali ke URL Open Ticket pasca-login...")
            after_login_title = self._navigate_url_5x3(
                target_url,
                expected_titles=(TITLE_OPEN_TICKET,),
            )
            if not after_login_title:
                final_title = self.get_page_title()
                raise RuntimeError(
                    f"Gagal membuka halaman '{TITLE_OPEN_TICKET}' setelah login "
                    f"(Title terbaca: '{final_title or '(kosong)'}')."
                )

        elif (
            detected == DASHBOARD_DEFAULT_TITLE
            or self.is_title_present(DASHBOARD_DEFAULT_TITLE)
            or self.is_title_present("Dashboard - CBOSS MAHAGA")
            or "dashboard" in str(detected or "").lower()
        ):
            self._log("[Step 0] Terdeteksi di Dashboard, mengarahkan ke URL Open Ticket...")
            self._navigate_url_5x3(target_url, expected_titles=(TITLE_OPEN_TICKET,))

        if not self.is_title_present(TITLE_OPEN_TICKET):
            if not self._wait_title_5x3(TITLE_OPEN_TICKET):
                final_match, final_title = self.wait_for_any_title(
                    [TITLE_OPEN_TICKET], timeout=PAGE_LOAD_TIMEOUT
                )
                if not final_match:
                    raise RuntimeError(
                        f"Gagal membuka halaman '{TITLE_OPEN_TICKET}'. "
                        f"Title terbaca: '{final_title or '(kosong)'}'"
                    )

        self._log(f"Halaman siap: {TITLE_OPEN_TICKET}")
        return True

    def _detect_login_error_message(self):
        """
        Cek pesan error login pada GroupControl(AutoId='login-box'), misalnya:
        - 'Salah password ! (sisa 2 kali percobaan)'
        - 'Akun r Akun anda tidak aktif !'
        """
        if not self.window:
            return ""
        try:
            login_box = self.window.GroupControl(AutomationId="login-box", searchDepth=25)
            if not login_box.Exists(0, 0):
                return ""

            for ctrl, _ in auto.WalkControl(login_box, maxDepth=6):
                try:
                    if ctrl.ControlTypeName != "TextControl":
                        continue
                    txt = (ctrl.Name or "").strip()
                    if len(txt) <= 2:
                        continue
                    txt_low = txt.lower()
                    if txt_low in LOGIN_BOX_STATIC_TEXTS:
                        continue
                    if any(kw in txt_low for kw in LOGIN_ERROR_KEYWORDS) or len(txt) >= 5:
                        return txt
                except Exception:
                    continue
        except Exception:
            pass
        return ""

    def _perform_login(self, username, password):
        """
        Isi p_username, p_password, klik Login, lalu cek setiap 0.3s (maks 10s):
        - Jika muncul error salah password / kredensial -> langsung raise RuntimeError (error dialog).
        - Jika title berganti ke 'Dashboard - CBOSS MAHAGA' -> selesai & lanjut ke Open Ticket.
        """
        self.ensure_not_minimized()
        user_ctrl = wait_for_control(
            lambda: self.window.EditControl(AutomationId="p_username", searchDepth=25),
            timeout=4.0,
            require_visible=False,
        )
        pass_ctrl = wait_for_control(
            lambda: self.window.EditControl(AutomationId="p_password", searchDepth=25),
            timeout=2.0,
            require_visible=False,
        )

        if not (user_ctrl and pass_ctrl):
            self._log(
                "  [INFO] Form login tidak muncul pada halaman 'BSS - MAHAGA' (kemungkinan sedang redirect)."
            )
            return

        if not username or not password:
            raise RuntimeError(
                "Halaman login 'BSS - MAHAGA' terdeteksi, tetapi Username atau Password kosong."
            )

        if not safe_set_text(user_ctrl, username, clear_first=True, parent_hwnd=self.hwnd):
            raise RuntimeError("Gagal mengisi Username pada halaman login.")
        time.sleep(0.15)

        if not safe_set_text(pass_ctrl, password, clear_first=True, parent_hwnd=self.hwnd):
            raise RuntimeError("Gagal mengisi Password pada halaman login.")
        time.sleep(0.15)

        btn_submit = self.window.ButtonControl(SubName="Login", searchDepth=25)
        if not btn_submit.Exists(0, 0):
            btn_submit = self.window.ButtonControl(Name="Login", searchDepth=25)
        if not btn_submit.Exists(0, 0):
            btn_submit = self.window.ButtonControl(foundIndex=1, searchDepth=25)

        if not btn_submit.Exists(0, 0):
            raise RuntimeError("Tombol Login tidak ditemukan pada halaman 'BSS - MAHAGA'.")

        if not safe_click(btn_submit, parent_hwnd=self.hwnd):
            if not safe_click(btn_submit, parent_hwnd=self.hwnd, prefer_uia=True):
                raise RuntimeError("Tombol Login gagal diklik.")

        wait_after_login = max(10.0, float(LOGIN_WAIT_SECONDS or 10.0))
        self._log(
            f"  [OK] Tombol Login diklik. Memantau status login tiap 0.3s (maks {wait_after_login:.0f}s)..."
        )

        otp_handled = False
        deadline = time.time() + wait_after_login
        while time.time() < deadline:
            self.ensure_not_minimized()

            # 1. Cek langsung apakah muncul pesan salah password / kredensial pada login-box
            err_msg = self._detect_login_error_message()
            if err_msg:
                self._log(f"  [ERROR] Login ditolak CBOSS: {err_msg}")
                raise RuntimeError(f"Login CBOSS gagal: {err_msg}")

            # 2. Cek jika OTP dibutuhkan
            if not otp_handled:
                otp_box = self.window.EditControl(AutomationId="p_otp", searchDepth=25)
                otp_text = self.window.TextControl(SubName="Enter OTP Login", searchDepth=25)
                if otp_box.Exists(0, 0) or otp_text.Exists(0, 0):
                    otp_handled = True
                    self._log("  [OTP] Halaman 'Enter OTP Login' terdeteksi! Menunggu konfirmasi OTP...")
                    if self.no_activate_guard:
                        self.no_activate_guard.disable()
                    try:
                        if callable(self.on_otp_required):
                            self.on_otp_required()
                    finally:
                        if self.no_activate_guard:
                            self.no_activate_guard.enable()
                    deadline = time.time() + wait_after_login
                    continue

            # 3. Cek apakah title sudah berganti ke Dashboard - CBOSS MAHAGA (atau Open Ticket)
            if (
                self.is_title_present(DASHBOARD_DEFAULT_TITLE)
                or self.is_title_present("Dashboard - CBOSS MAHAGA")
                or self.is_title_present(TITLE_OPEN_TICKET)
            ):
                self._log("  [OK] Login berhasil! Halaman 'Dashboard - CBOSS MAHAGA' terdeteksi.")
                return

            time.sleep(0.3)

        # Pengecekan terakhir setelah 10s habis
        err_msg = self._detect_login_error_message()
        if err_msg:
            self._log(f"  [ERROR] Login ditolak CBOSS: {err_msg}")
            raise RuntimeError(f"Login CBOSS gagal: {err_msg}")

        if (
            self.is_title_present(DASHBOARD_DEFAULT_TITLE)
            or self.is_title_present("Dashboard - CBOSS MAHAGA")
            or self.is_title_present(TITLE_OPEN_TICKET)
        ):
            self._log("  [OK] Login berhasil! Halaman 'Dashboard - CBOSS MAHAGA' terdeteksi.")
            return

        raise RuntimeError(
            f"Login gagal atau timeout: Halaman 'Dashboard - CBOSS MAHAGA' tidak muncul setelah "
            f"{wait_after_login:.0f} detik (cek koneksi atau kredensial akun)."
        )