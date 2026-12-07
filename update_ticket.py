# core/update_ticket.py
import time
import uiautomation as auto

from core.form_filler import OpenTicketFormFiller
from core.win32_uia import (
    wait_for_control,
    safe_click,
    safe_set_text,
    select_combobox_option,
    get_control_value,
    ensure_scrolled_into_view,
)

TICKET_LIST_TITLE = "Ticket List - CBOSS MAHAGA"
UPDATE_TICKET_TITLE = "Update Ticket - CBOSS MAHAGA"


class UpdateTicketFormFiller(OpenTicketFormFiller):
    """Handler khusus alur Ticket List -> Update Ticket - CBOSS MAHAGA di background."""

    def __init__(
        self,
        browser_session,
        log_callback=None,
        on_confirm_submit=None,
    ):
        super().__init__(
            browser_session=browser_session,
            log_callback=log_callback,
            on_site_step_done=None,
        )
        self.on_confirm_submit = on_confirm_submit

    def _find_ticket_list_inquiry_form(self):
        form = self.root.GroupControl(
            AutomationId="form_inquery_ticket_all", searchDepth=25
        )
        if form.Exists(0, 0):
            return form
        return self.root

    def _find_ticket_list_filter1_combobox(self, inquiry_form):
        combos = []
        for ctrl, _ in auto.WalkControl(inquiry_form, maxDepth=10):
            try:
                if ctrl.ControlTypeName != "ComboBoxControl":
                    continue
                if not self._is_dom_box_rendered(ctrl):
                    continue
                aid = (getattr(ctrl, "AutomationId", "") or "").strip()
                cls = (getattr(ctrl, "ClassName", "") or "").strip()
                if aid != "p_qoperator1" and "form-control" in cls:
                    combos.append(ctrl)
            except Exception:
                continue

        if not combos:
            return None

        combos.sort(
            key=lambda c: (c.BoundingRectangle.top, c.BoundingRectangle.left)
        )
        return combos[0]

    def _find_active_update_ticket_link(self, site_id):
        """
        Cari baris pada table_ticket_all yang cocok dengan site_id DAN memiliki
        HyperlinkControl(Name='Update Ticket') (baris Closed hanya punya ikon detail).
        """
        table = self.root.TableControl(
            AutomationId="table_ticket_all", searchDepth=25
        )
        if not table.Exists(0, 0):
            return None, [], False

        target = str(site_id).strip().lower()
        site_found_any_row = False
        last_texts = []

        for row in table.GetChildren():
            try:
                if row.ControlTypeName != "DataItemControl":
                    continue
                texts = self._collect_row_texts(row)
                if not texts:
                    continue

                joined_low = " | ".join(texts).lower()
                if "ticket number" in joined_low and "subscriber" in joined_low:
                    continue

                if any(target == t.lower() or target in t.lower() for t in texts):
                    site_found_any_row = True
                    last_texts = texts

                    update_link = row.HyperlinkControl(
                        Name="Update Ticket", searchDepth=5
                    )
                    if update_link.Exists(0, 0) and self._is_dom_box_rendered(update_link):
                        return update_link, texts, True

                    for sub, _ in auto.WalkControl(row, maxDepth=5):
                        try:
                            if sub.ControlTypeName in ("HyperlinkControl", "ButtonControl"):
                                nm = (getattr(sub, "Name", "") or "").strip().lower()
                                if nm == "update ticket" and self._is_dom_box_rendered(sub):
                                    return sub, texts, True
                        except Exception:
                            continue
            except Exception:
                continue

        return None, last_texts, site_found_any_row

    def _wait_active_update_ticket_link(
        self, site_id, post_search_delay=0.6, timeout=5.0
    ):
        time.sleep(post_search_delay)
        deadline = time.time() + timeout
        last_texts = []
        site_seen = False

        while time.time() < deadline:
            self._check_not_minimized()
            link, texts, seen = self._find_active_update_ticket_link(site_id)
            if texts:
                last_texts = texts
            if seen:
                site_seen = True
            if link is not None:
                return link, last_texts, True
            time.sleep(0.25)

        return None, last_texts, site_seen

    def search_and_open_update_ticket_from_list(self, site_id):
        """Filter Subscriber Number di Ticket List lalu klik tombol Update Ticket."""
        self._check_not_minimized()
        matched_title, raw_title = self.browser.wait_for_any_title(
            [TICKET_LIST_TITLE], timeout=10.0
        )
        if not matched_title:
            raise RuntimeError(
                f"Halaman '{TICKET_LIST_TITLE}' belum terbuka (terbaca: '{raw_title or '-'}')."
            )

        self._scroll_page_to_top_bg()
        time.sleep(0.15)

        inquiry_form = self._find_ticket_list_inquiry_form()

        # 1. Pilih 'Subscriber Number' pada Filter 1
        self._log(
            f"[Update TT] Memilih filter 'Subscriber Number' untuk Site ID '{site_id}'..."
        )
        filter1_combo = wait_for_control(
            lambda: self._find_ticket_list_filter1_combobox(inquiry_form),
            timeout=4.0,
            require_visible=False,
        )
        if not filter1_combo:
            raise RuntimeError(
                "ComboBox Filter 1 pada halaman Ticket List tidak ditemukan."
            )

        if not select_combobox_option(
            filter1_combo,
            "Subscriber Number",
            case_insensitive=True,
            parent_hwnd=self.browser.hwnd,
        ):
            raise RuntimeError(
                "Gagal memilih 'Subscriber Number' pada Filter 1 Ticket List."
            )
        time.sleep(0.1)

        # 2. Isi site_id ke EditControl AutoId='p_qvalue1'
        qvalue1 = wait_for_control(
            lambda: self._find_qvalue1_edit(inquiry_form),
            timeout=3.0,
            require_visible=False,
        )
        if not qvalue1:
            raise RuntimeError(
                "Field input 'p_qvalue1' pada halaman Ticket List tidak ditemukan."
            )

        if not safe_set_text(
            qvalue1,
            site_id,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=True,
        ):
            raise RuntimeError(
                f"Gagal mengisi Site ID '{site_id}' ke 'p_qvalue1' di Ticket List."
            )
        time.sleep(0.1)

        # 3. Klik tombol Search
        search_btn = inquiry_form.ButtonControl(Name="Search", searchDepth=10)
        if not search_btn.Exists(2, 0):
            raise RuntimeError(
                "Tombol Search pada halaman Ticket List tidak ditemukan."
            )
        safe_click(search_btn, parent_hwnd=self.browser.hwnd)

        # 4. Cari baris aktif yang memiliki tombol 'Update Ticket'
        update_link, row_texts, site_seen = self._wait_active_update_ticket_link(
            site_id, post_search_delay=0.6, timeout=5.0
        )
        if not update_link:
            if site_seen:
                self._log(
                    f"[Update TT] Site ID '{site_id}' ditemukan di Ticket List, "
                    "namun tidak ada tombol 'Update Ticket' aktif (kemungkinan sudah Closed)."
                )
                return False, "PENDING TICKET SUDAH CLOSED / TIDAK AKTIF"

            self._log(
                f"[Update TT] Site ID '{site_id}' tidak ditemukan pada tabel Ticket List."
            )
            return False, "PENDING TICKET TIDAK DITEMUKAN DI TICKET LIST"

        self._log(
            f"[Update TT] Tiket aktif ditemukan ({' | '.join(row_texts[:3])}). "
            "Mengklik 'Update Ticket'..."
        )
        ensure_scrolled_into_view(update_link, parent_hwnd=self.browser.hwnd)
        safe_click(update_link, parent_hwnd=self.browser.hwnd)

        # Tunggu redirect ke Update Ticket - CBOSS MAHAGA
        upd_match, upd_title = self.browser.wait_for_any_title(
            [UPDATE_TICKET_TITLE], timeout=2.5
        )
        if not upd_match:
            safe_click(update_link, parent_hwnd=self.browser.hwnd, prefer_uia=True)
            upd_match, upd_title = self.browser.wait_for_any_title(
                [UPDATE_TICKET_TITLE], timeout=8.0
            )

        if not upd_match:
            raise RuntimeError(
                f"Halaman '{UPDATE_TICKET_TITLE}' tidak terbuka setelah klik Update Ticket "
                f"(terbaca: '{upd_title or '-'}')."
            )

        self._log(f"[Update TT] Halaman siap: {upd_title}")
        return True, "OK"

    def _find_update_form_container(self):
        form_grp = self.root.GroupControl(
            AutomationId="form_update_ticket", searchDepth=25
        )
        if form_grp.Exists(2, 0):
            return form_grp
        return self.root

    def _find_submit_button(self, form_update):
        btn = form_update.ButtonControl(Name="Submit", searchDepth=25)
        if btn.Exists(0, 0) and self._is_dom_box_rendered(btn):
            return btn

        for ctrl, _ in auto.WalkControl(form_update, maxDepth=25):
            try:
                if ctrl.ControlTypeName != "ButtonControl":
                    continue
                nm = (getattr(ctrl, "Name", "") or "").strip().lower()
                if nm == "submit" and self._is_dom_box_rendered(ctrl):
                    return ctrl
            except Exception:
                continue
        return None

    def _ask_submit_confirmation(self, site_id):
        callback = self.on_confirm_submit or getattr(
            self.browser, "on_confirm_submit", None
        )
        if not callable(callback):
            return True

        guard = getattr(self.browser, "no_activate_guard", None)
        if guard:
            guard.disable()
        try:
            return bool(callback(site_id, "Update Ticket"))
        finally:
            if guard:
                guard.enable()

    def fill_and_submit_update_ticket(
        self,
        row_data,
        folder_path,
        skip_confirm_callback=None,
    ):
        """
        Isi form Update Ticket (p_ticket_category, Action, Remarks, Attach file 1 & 2,
        Problem Map, Trouble Category, Status opsional), lalu Submit + jeda redirect 3 detik.
        """
        self._check_not_minimized()
        self._scroll_page_to_top_bg()
        time.sleep(0.15)

        site_id = self._clean_excel_str(row_data.get("site_id"))
        trouble_val = self._clean_excel_str(row_data.get("trouble"))
        action_val = self._clean_excel_str(row_data.get("action"))
        remark_val = self._clean_excel_str(row_data.get("remark"))
        problem_map_val = self._clean_excel_str(
            row_data.get("problem_map") or row_data.get("problem map")
        )
        trouble_category_val = self._clean_excel_str(
            row_data.get("trouble_category") or row_data.get("trouble category")
        )
        status_val = self._clean_excel_str(row_data.get("status"))
        nmt_tt_val = self._clean_excel_str(
            row_data.get("nmt_tt")
            or row_data.get("no_ticket_nmt")
            or row_data.get("no ticket nmt")
        )

        form_update = self._find_update_form_container()

        # 1. Ticket Category -> Cek apakah sudah terkunci (TextControl) atau masih ComboBox aktif
        combo_cat = None
        effective_trouble_val = trouble_val
        locked_cat = self._read_locked_ticket_category(form_update)

        combo_probe = form_update.ComboBoxControl(
            AutomationId="p_ticket_category", searchDepth=25
        )
        if self._is_dom_box_rendered(combo_probe):
            if not getattr(combo_probe, "IsEnabled", True):
                cur_disabled_val = get_control_value(combo_probe).strip() or locked_cat
                effective_trouble_val = cur_disabled_val or trouble_val
                self._log(
                    f"[Update TT] Ticket Category ('p_ticket_category') sudah terisi & disabled "
                    f"('{effective_trouble_val}'), skip pengisian."
                )
            elif trouble_val:
                combo_cat = combo_probe
                self._log(
                    f"[Update TT] Mengisi Ticket Category ('p_ticket_category') = '{trouble_val}'..."
                )
                ensure_scrolled_into_view(combo_cat, parent_hwnd=self.browser.hwnd)
                if not select_combobox_option(
                    combo_cat,
                    trouble_val,
                    case_insensitive=True,
                    parent_hwnd=self.browser.hwnd,
                ):
                    list_item = wait_for_control(
                        lambda: form_update.ListItemControl(
                            Name=trouble_val, searchDepth=25
                        ),
                        timeout=1.5,
                        require_visible=False,
                    )
                    if not (list_item and safe_click(list_item, parent_hwnd=self.browser.hwnd)):
                        raise RuntimeError(
                            f"Gagal memilih Ticket Category '{trouble_val}' pada Update Ticket."
                        )

                self._commit_ticket_category_change(combo_cat)
                time.sleep(0.35)
            else:
                self._log("[Update TT] Kolom 'trouble' kosong, melewati Ticket Category.")
        elif locked_cat:
            effective_trouble_val = locked_cat
            self._log(
                f"[Update TT] Ticket Category sudah terisi & terkunci ('{locked_cat}'), "
                "skip pengisian p_ticket_category."
            )
        else:
            self._log(
                "[Update TT] Dropdown 'p_ticket_category' tidak tersedia/terkunci, lanjut ke step berikutnya."
            )

        # 1b. Ticket NMT ('p_trouble') -> tetap diisi jika kategori 'Eksternal' & nmt_tt terisi
        if effective_trouble_val.lower() == "eksternal":
            if nmt_tt_val:
                self._log(
                    f"[Update TT] Ticket Category = 'Eksternal'. Mengisi Ticket NMT = '{nmt_tt_val}'..."
                )
                nmt_edit = wait_for_control(
                    lambda: self._find_no_ticket_nmt_edit(form_update),
                    timeout=2.5,
                    require_visible=False,
                )

                # Re-trigger onchange jika dropdown baru dipilih tapi field belum muncul
                if not nmt_edit and combo_cat is not None:
                    safe_click(combo_cat, parent_hwnd=self.browser.hwnd)
                    time.sleep(0.1)
                    self._commit_ticket_category_change(combo_cat)
                    nmt_edit = wait_for_control(
                        lambda: self._find_no_ticket_nmt_edit(form_update),
                        timeout=3.5,
                        require_visible=False,
                    )

                if not nmt_edit:
                    raise RuntimeError(
                        "EditControl 'Ticket NMT' ('p_trouble') tidak ditemukan pada Update Ticket."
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
                        raise RuntimeError(
                            "Gagal mengisi field 'Ticket NMT' pada Update Ticket."
                        )
                    time.sleep(0.25)
                else:
                    self._log(
                        "[Update TT] Field 'Ticket NMT' dalam keadaan disabled, melewati pengisian."
                    )
            else:
                self._log(
                    "[Update TT] Ticket Category = 'Eksternal', tetapi kolom 'nmt_tt' kosong. Melewati Ticket NMT."
                )

        # 2. Action -> EditControl Name='Action'
        self._log("[Update TT] Mengisi Action dari kolom 'action'...")
        action_edit = wait_for_control(
            lambda: self._find_edit_by_name_or_autoid(form_update, name="Action"),
            timeout=4.0,
            require_visible=False,
        )
        if not action_edit:
            raise RuntimeError(
                "EditControl 'Action' pada Update Ticket tidak ditemukan."
            )
        ensure_scrolled_into_view(action_edit, parent_hwnd=self.browser.hwnd)
        if not safe_set_text(
            action_edit,
            action_val,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=False,
        ):
            raise RuntimeError("Gagal mengisi field 'Action' pada Update Ticket.")
        time.sleep(0.35)

        # 3. Remarks -> EditControl Name='Remarks'
        self._log("[Update TT] Mengisi Remarks dari kolom 'remark'...")
        remarks_edit = wait_for_control(
            lambda: self._find_edit_by_name_or_autoid(form_update, name="Remarks"),
            timeout=4.0,
            require_visible=False,
        )
        if not remarks_edit:
            raise RuntimeError(
                "EditControl 'Remarks' pada Update Ticket tidak ditemukan."
            )
        ensure_scrolled_into_view(remarks_edit, parent_hwnd=self.browser.hwnd)
        if not safe_set_text(
            remarks_edit,
            remark_val,
            clear_first=True,
            parent_hwnd=self.browser.hwnd,
            press_enter=False,
            require_focus_before_enter=False,
        ):
            raise RuntimeError("Gagal mengisi field 'Remarks' pada Update Ticket.")
        time.sleep(0.35)

        # 4. Attach file 1 & Attach file 2 (p_file_1 / p_file_2)
        self.upload_evidence_files(form_update, row_data, folder_path)

        # 5. Problem Map -> GroupControl AutoId='p_problem_map_chosen'
        if problem_map_val:
            self._log(f"[Update TT] Mengisi Problem Map = '{problem_map_val}'...")
            self._select_problem_map_chosen(form_update, problem_map_val)
        else:
            self._log("[Update TT] Kolom 'problem_map' kosong, melewati Problem Map.")

        # 6. Trouble Category -> ComboBoxControl Class='input-xlarge' tanpa AutoId
        if trouble_category_val:
            self._log(
                f"[Update TT] Mengisi Trouble Category = '{trouble_category_val}'..."
            )
            combo_trouble_cat = wait_for_control(
                lambda: self._find_trouble_category_combobox(form_update),
                timeout=4.0,
                require_visible=False,
            )
            if not combo_trouble_cat:
                raise RuntimeError(
                    "ComboBoxControl 'Trouble Category' pada Update Ticket tidak ditemukan."
                )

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
                    lambda: form_update.ListItemControl(
                        Name=trouble_category_val, searchDepth=25
                    ),
                    timeout=1.5,
                    require_visible=False,
                )
                if not (list_item and safe_click(list_item, parent_hwnd=self.browser.hwnd)):
                    raise RuntimeError(
                        f"Gagal memilih Trouble Category '{trouble_category_val}' pada Update Ticket."
                    )
            time.sleep(0.15)
        else:
            self._log(
                "[Update TT] Kolom 'trouble_category' kosong, melewati Trouble Category."
            )

        # 7. Status -> ComboBoxControl AutoId='p_status' (opsional jika kolom 'status' diisi di Excel)
        if status_val:
            self._log(
                f"[Update TT] Mengisi Status ('p_status') = '{status_val}'..."
            )
            combo_status = wait_for_control(
                lambda: form_update.ComboBoxControl(
                    AutomationId="p_status", searchDepth=25
                ),
                timeout=3.0,
                require_visible=False,
            )
            if not combo_status:
                raise RuntimeError(
                    "ComboBoxControl 'p_status' pada Update Ticket tidak ditemukan."
                )
            ensure_scrolled_into_view(combo_status, parent_hwnd=self.browser.hwnd)
            if not select_combobox_option(
                combo_status,
                status_val,
                case_insensitive=True,
                parent_hwnd=self.browser.hwnd,
            ):
                raise RuntimeError(
                    f"Gagal memilih Status '{status_val}' pada Update Ticket."
                )
            time.sleep(0.15)

        # 8. Cari tombol Submit & cek checkbox 'Skip Submit Confirmation'
        submit_btn = wait_for_control(
            lambda: self._find_submit_button(form_update),
            timeout=4.0,
            require_visible=False,
        )
        if not submit_btn:
            raise RuntimeError(
                "Tombol 'Submit' pada halaman Update Ticket tidak ditemukan."
            )

        ensure_scrolled_into_view(submit_btn, parent_hwnd=self.browser.hwnd)
        time.sleep(0.2)

        skip_confirm = (
            bool(skip_confirm_callback()) if callable(skip_confirm_callback) else False
        )
        if not skip_confirm:
            self._log(
                f"[Update TT] Menunggu konfirmasi user sebelum Submit untuk Site ID '{site_id}'..."
            )
            if not self._ask_submit_confirmation(site_id):
                self._log(
                    f"[Update TT] Submit dibatalkan oleh user untuk Site ID '{site_id}'."
                )
                return "UPDATE_TT_CANCELLED"

        # 9. Klik Submit & tunggu jeda redirect 3 detik
        self._log(f"[Update TT] Mengklik tombol Submit untuk Site ID '{site_id}'...")
        if not safe_click(submit_btn, parent_hwnd=self.browser.hwnd):
            if not safe_click(
                submit_btn, parent_hwnd=self.browser.hwnd, prefer_uia=True
            ):
                raise RuntimeError(
                    f"Gagal mengklik tombol Submit pada Update Ticket untuk '{site_id}'."
                )

        self._log(
            "[Update TT] Menunggu jeda redirect 3 detik setelah Submit..."
        )
        time.sleep(3.0)

        # Verifikasi apakah halaman sudah redirect keluar dari Update Ticket
        cur_title = self.browser.get_page_title()
        if UPDATE_TICKET_TITLE.lower() in cur_title.lower():
            self._log(
                "[Update TT] Halaman masih di Update Ticket, mencoba klik ulang Submit..."
            )
            safe_click(submit_btn, parent_hwnd=self.browser.hwnd, prefer_uia=True)
            time.sleep(3.0)

        self._log(
            f"[Update TT] Update Ticket selesai disubmit untuk Site ID '{site_id}'."
        )
        return "SUKSES_UPDATE_TT"