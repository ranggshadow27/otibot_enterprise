# core/logic.py
import time
import openpyxl
import uiautomation as auto

from core.browser_session import EnterpriseBrowserSession
from core.form_filler import OpenTicketFormFiller
from core.update_ticket import UpdateTicketFormFiller
from core.win32_uia import WindowNoActivateGuard


class OtibotRunner:
    def __init__(
        self,
        log_callback=None,
        on_otp_required=None,
        on_confirm_submit=None,
        on_site_step_done=None,
    ):
        self.log_callback = log_callback
        self.on_otp_required = on_otp_required
        self.on_confirm_submit = on_confirm_submit
        self.on_site_step_done = on_site_step_done

    def _log(self, msg):
        print(msg)
        if self.log_callback:
            self.log_callback(msg)

    def _navigate_to_open_ticket(self, session, username, password):
        self._log("[Step 0] Mengarahkan ke URL Open Ticket & cek/proses login...")
        if hasattr(session, "ensure_open_ticket_page"):
            session.ensure_open_ticket_page(username, password)
        elif hasattr(session, "navigate_to_open_ticket"):
            session.navigate_to_open_ticket(username, password)
        else:
            raise RuntimeError(
                "Method ensure_open_ticket_page tidak ditemukan di EnterpriseBrowserSession."
            )
        time.sleep(0.5)

    def _write_status(self, wb, ws, excel_path, row_idx, out_col, status_text):
        ws.cell(row=row_idx, column=out_col, value=status_text)
        wb.save(excel_path)

    def _normalize_row_data(self, ws, row_idx, headers):
        row_data = {}
        for h_name, c_idx in headers.items():
            val = ws.cell(row=row_idx, column=c_idx).value
            row_data[h_name] = val
        return row_data

    def run_batch(
        self,
        excel_path,
        folder_path,
        username,
        password,
        skip_confirm_callback=None,
    ):
        self._log(f"Membaca file Excel: {excel_path}")
        wb = openpyxl.load_workbook(excel_path)
        ws = wb.active

        if ws.max_row < 2:
            raise RuntimeError("File Excel kosong atau tidak memiliki baris data.")

        headers = {}
        for col_idx in range(1, ws.max_column + 1):
            val = ws.cell(row=1, column=col_idx).value
            if val is not None:
                key = str(val).strip().lower()
                if key:
                    headers[key] = col_idx

        if "output_process" not in headers:
            out_col = ws.max_column + 1
            ws.cell(row=1, column=out_col, value="output_process")
            headers["output_process"] = out_col
            wb.save(excel_path)

        out_col = headers["output_process"]

        with auto.UIAutomationInitializerInThread():
            session = EnterpriseBrowserSession(
                log_callback=self._log,
                on_otp_required=self.on_otp_required,
            )
            session.on_confirm_submit = self.on_confirm_submit
            session.on_site_step_done = self.on_site_step_done
            session.lock_browser()

            with WindowNoActivateGuard(session.hwnd) as guard:
                session.no_activate_guard = guard
                filler = OpenTicketFormFiller(
                    browser_session=session,
                    log_callback=self._log,
                    on_site_step_done=self.on_site_step_done,
                    on_confirm_submit=self.on_confirm_submit,
                )
                update_filler = UpdateTicketFormFiller(
                    browser_session=session,
                    log_callback=self._log,
                    on_confirm_submit=self.on_confirm_submit,
                )
                self._navigate_to_open_ticket(session, username, password)

                for row_idx in range(2, ws.max_row + 1):
                    row_data = self._normalize_row_data(ws, row_idx, headers)
                    site_id = str(row_data.get("site_id") or "").strip()
                    if not site_id or site_id.lower() == "nan":
                        continue

                    existing_status = str(row_data.get("output_process") or "").strip()
                    if existing_status.upper() in ("SUKSES", "SUKSES (UPDATE TT)"):
                        self._log(
                            f"[Row {row_idx}] Site ID '{site_id}' sudah {existing_status}, dilewati."
                        )
                        continue

                    trouble_label = str(row_data.get("trouble") or "").strip()
                    self._log(
                        f"[Row {row_idx}] Memproses Site ID: {site_id}"
                        + (f" (Trouble: {trouble_label})" if trouble_label else "")
                    )
                    try:
                        filler.run_step_until_subscriber_dialog(
                            ticket_type_value="CUSTOMER"
                        )
                        result_status = filler.search_and_fill_open_ticket(
                            row_data=row_data,
                            folder_path=folder_path,
                            skip_confirm_callback=skip_confirm_callback,
                        )

                        if result_status == "REMARKS_FILLED":
                            self._write_status(
                                wb,
                                ws,
                                excel_path,
                                row_idx,
                                out_col,
                                "STEP_REMARKS_DONE",
                            )
                            self._log(
                                f"[Row {row_idx}] Site ID '{site_id}' selesai sampai Remarks."
                            )
                        elif result_status == "SUKSES":
                            self._write_status(
                                wb, ws, excel_path, row_idx, out_col, "SUKSES"
                            )
                            self._log(f"[Row {row_idx}] Site ID '{site_id}' -> SUKSES")
                            session.refresh_open_ticket_page()
                        elif result_status == "OPEN_TT_CANCELLED":
                            self._write_status(
                                wb,
                                ws,
                                excel_path,
                                row_idx,
                                out_col,
                                "OPEN TT - DIBATALKAN USER",
                            )
                            session.refresh_open_ticket_page()
                        elif result_status == "Site ID tidak ditemukan":
                            self._write_status(
                                wb,
                                ws,
                                excel_path,
                                row_idx,
                                out_col,
                                "Site ID tidak ditemukan",
                            )
                            session.refresh_open_ticket_page()
                        elif result_status == "PENDING_TICKET_REDIRECT_UPDATE_TT":
                            self._log(
                                f"[Row {row_idx}] Pending Ticket terdeteksi untuk '{site_id}', "
                                "dialihkan ke alur Update Ticket..."
                            )
                            session.navigate_to_ticket_list()
                            opened, info_msg = (
                                update_filler.search_and_open_update_ticket_from_list(
                                    site_id
                                )
                            )
                            if not opened:
                                self._write_status(
                                    wb,
                                    ws,
                                    excel_path,
                                    row_idx,
                                    out_col,
                                    info_msg,
                                )
                                session.refresh_open_ticket_page()
                                continue

                            upd_status = update_filler.fill_and_submit_update_ticket(
                                row_data=row_data,
                                folder_path=folder_path,
                                skip_confirm_callback=skip_confirm_callback,
                            )
                            if upd_status == "SUKSES_UPDATE_TT":
                                self._write_status(
                                    wb,
                                    ws,
                                    excel_path,
                                    row_idx,
                                    out_col,
                                    "SUKSES (UPDATE TT)",
                                )
                                self._log(
                                    f"[Row {row_idx}] Site ID '{site_id}' -> SUKSES (UPDATE TT)"
                                )
                            elif upd_status == "UPDATE_TT_CANCELLED":
                                self._write_status(
                                    wb,
                                    ws,
                                    excel_path,
                                    row_idx,
                                    out_col,
                                    "UPDATE TT - DIBATALKAN USER",
                                )

                            session.refresh_open_ticket_page()

                    except Exception as exc:
                        err_msg = f"ERROR : {exc}"
                        self._log(f"[Row {row_idx}] {err_msg}")
                        self._write_status(
                            wb, ws, excel_path, row_idx, out_col, err_msg
                        )
                        try:
                            session.refresh_open_ticket_page()
                        except Exception:
                            pass