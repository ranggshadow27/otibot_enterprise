# ui/app.py
import os
import queue
import sys
import threading
from datetime import datetime
from tkinter import filedialog, messagebox
import customtkinter as ctk
import requests

from core.logic import OtibotRunner
from utils.secrets_loader import get_secrets


def get_bundled_icon_path(filename="mhg-otibot-app.ico"):
    """Ambil path icon dari bundle PyInstaller (_MEIPASS) atau root project saat dev."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, filename)
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(project_root, filename)


def apply_app_icon(window, filename="mhg-otibot-app.ico"):
    """Pasang icon pada window CustomTkinter dan cegah tertimpa icon default CTk."""
    icon_path = get_bundled_icon_path(filename)
    if not os.path.exists(icon_path):
        return
    try:
        window.iconbitmap(icon_path)
        window.after(250, lambda: window.iconbitmap(icon_path))
    except Exception:
        pass


def is_excel_file_open(file_path):
    """Cek apakah file Excel sedang dibuka oleh Excel/proses lain di Windows."""
    if not file_path or not os.path.exists(file_path):
        return False

    folder = os.path.dirname(os.path.abspath(file_path))
    filename = os.path.basename(file_path)
    lock_file = os.path.join(folder, f"~${filename}")
    if os.path.exists(lock_file):
        return True

    try:
        with open(file_path, "r+b"):
            return False
    except (PermissionError, OSError):
        return True


class OtibotApp:
    def __init__(self, root):
        self.root = root
        self.root.title("OTIBOT App")
        self.root.geometry("340x440")
        self.root.minsize(340, 440)
        self.root.maxsize(340, 440)
        apply_app_icon(self.root)

        self.skip_confirm_var = ctk.BooleanVar(value=False)
        self.skip_queue = queue.Queue()
        self.skip_confirm_var.trace_add("write", self._push_skip_to_queue)

        self._build_ui()
        self.root.update()
        self.start_button.configure(state="disabled")

    def _build_ui(self):
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")

        ctk.CTkLabel(
            self.root, text="◀ OTIBOT ▶", font=("Inter", 14, "bold")
        ).grid(row=0, column=0, columnspan=2, pady=(15, 0))
        ctk.CTkLabel(
            self.root, text=" NOC | Mahaga's Spearhead ", font=("Inter", 12)
        ).grid(row=1, column=0, columnspan=2, pady=(0, 10))

        ctk.CTkLabel(
            self.root, text="Username:", font=("Inter", 12, "bold")
        ).grid(row=2, column=0, padx=(10, 3), sticky="w")
        self.username_entry = ctk.CTkEntry(self.root, width=155)
        self.username_entry.grid(
            row=3, column=0, columnspan=1, padx=(10, 3), sticky="ew"
        )
        self.username_entry.bind("<KeyRelease>", lambda e: self.validate())

        ctk.CTkLabel(
            self.root, text="Password:", font=("Inter", 12, "bold")
        ).grid(row=2, column=1, padx=(3, 10), sticky="w")
        self.password_entry = ctk.CTkEntry(self.root, show="*", width=155)
        self.password_entry.grid(
            row=3, column=1, columnspan=1, padx=(3, 10), sticky="ew"
        )
        self.password_entry.bind("<KeyRelease>", lambda e: self.validate())

        ctk.CTkLabel(
            self.root, text="Insert Excel File :", font=("Inter", 12, "bold")
        ).grid(row=6, column=0, padx=10, pady=(2, 0), sticky="w")
        self.excel_entry = ctk.CTkEntry(self.root, width=220)
        self.excel_entry.grid(
            row=7, column=0, columnspan=2, padx=(10, 3), sticky="w"
        )
        ctk.CTkButton(
            self.root,
            width=90,
            text="Choose",
            font=("Inter", 12, "bold"),
            command=self.select_excel,
        ).grid(row=7, column=1, padx=(3, 10), sticky="e")

        ctk.CTkLabel(
            self.root, text="Select Image Folder:", font=("Inter", 12, "bold")
        ).grid(row=8, column=0, padx=10, pady=(2, 0), sticky="w")
        self.folder_entry = ctk.CTkEntry(self.root, width=220)
        self.folder_entry.grid(
            row=9, column=0, columnspan=2, padx=(10, 3), sticky="w"
        )
        ctk.CTkButton(
            self.root,
            width=90,
            text="Choose",
            font=("Inter", 12, "bold"),
            command=self.select_folder,
        ).grid(row=9, column=1, padx=(3, 10), sticky="e")

        self.skip_check = ctk.CTkCheckBox(
            self.root,
            text="Skip Submit Confirmation",
            variable=self.skip_confirm_var,
            font=("Inter", 12, "bold"),
            checkbox_height=16,
            checkbox_width=16,
            corner_radius=6,
            border_width=2,
        )
        self.skip_check.grid(
            row=10, column=0, columnspan=2, padx=10, pady=(10, 0), sticky="w"
        )

        self.label_copyright = ctk.CTkLabel(
            self.root,
            text="·········     ©ratipray     ·········",
            font=("Inter", 10, "bold"),
            text_color="#505050",
        )
        self.label_copyright.grid(row=11, column=0, columnspan=2, pady=10)

        self.start_button = ctk.CTkButton(
            self.root,
            text="Start Automation",
            font=("Inter", 12, "bold"),
            height=35,
            command=self.start_thread,
            state="disabled",
        )
        self.start_button.grid(
            row=12, column=0, columnspan=2, padx=10, pady=(0, 10), sticky="ew"
        )

        self.log_label = ctk.CTkLabel(
            self.root,
            text="Harap isi semua kolom",
            font=("Inter", 10, "bold"),
            wraplength=320,
        )
        self.log_label.grid(
            row=13, column=0, columnspan=2, padx=10, pady=(10, 0)
        )

    def _push_skip_to_queue(self, *args):
        status = self.skip_confirm_var.get()
        self.skip_queue.put(status)

    def get_skip_confirm_status(self):
        latest = None
        while True:
            try:
                latest = self.skip_queue.get_nowait()
            except queue.Empty:
                break
        if latest is not None:
            return latest
        return self.skip_confirm_var.get()

    def _prompt_otp_from_worker(self):
        done_event = threading.Event()

        def _show():
            try:
                messagebox.showinfo(
                    title="Permintaan OTP Terdeteksi",
                    message=(
                        "Silakan isi kode OTP di Enterprise Browser lalu klik Submit.\n\n"
                        "Setelah halaman masuk ke Dashboard - CBOSS MAHAGA,\n"
                        "klik OK di dialog ini untuk melanjutkan."
                    ),
                )
            finally:
                done_event.set()

        self.root.after(0, _show)
        done_event.wait()

    def _prompt_confirm_submit_from_worker(self, site_id, mode_label="Update Ticket"):
        done_event = threading.Event()
        confirmed = {"value": False}

        def _show():
            try:
                confirmed["value"] = bool(
                    messagebox.askyesno(
                        title=f"Konfirmasi Submit ({mode_label})",
                        message=(
                            f"Form {mode_label} untuk Site ID '{site_id}' sudah selesai diisi.\n\n"
                            "Apakah Anda yakin ingin klik tombol Submit sekarang?"
                        ),
                    )
                )
            finally:
                done_event.set()

        self.root.after(0, _show)
        done_event.wait()
        return confirmed["value"]

    def _prompt_site_step_done_from_worker(self, site_id):
        done_event = threading.Event()

        def _show():
            try:
                messagebox.showinfo(
                    title="Tahap Selesai",
                    message=(
                        f"Site ID '{site_id}' sudah selesai diisi sampai Remarks "
                        "(Ticket Category, Action, Indication, Remarks).\n\n"
                        "Klik OK untuk lanjut ke step/site berikutnya."
                    ),
                )
            finally:
                done_event.set()

        self.root.after(0, _show)
        done_event.wait()

    def select_excel(self):
        path = filedialog.askopenfilename(filetypes=[("Excel", "*.xlsx *.xls")])
        if path:
            self.excel_entry.delete(0, ctk.END)
            self.excel_entry.insert(0, path)
        self.validate()

    def select_folder(self):
        path = filedialog.askdirectory()
        if path:
            self.folder_entry.delete(0, ctk.END)
            self.folder_entry.insert(0, path)
        self.validate()

    def validate(self):
        if all(
            [
                self.username_entry.get(),
                self.password_entry.get(),
                self.excel_entry.get(),
                self.folder_entry.get(),
            ]
        ):
            self.start_button.configure(state="normal")
            self.log_label.configure(text="Siap untuk memulai")
        else:
            self.start_button.configure(state="disabled")
            self.log_label.configure(text="Harap isi semua kolom")

    def update_log(self, msg):
        self.root.after(0, lambda m=msg: self.log_label.configure(text=m))

    def start_thread(self):
        self.start_button.configure(state="disabled")
        threading.Thread(target=self._run_automation, daemon=True).start()

    def _run_automation(self):
        excel_path = self.excel_entry.get().strip()
        folder_path = self.folder_entry.get().strip()
        username = self.username_entry.get().strip()
        password = self.password_entry.get()

        # 1. Validasi kredensial app_token
        self.update_log("Memvalidasi data...")
        try:
            api_url, app_token = get_secrets()
            response = requests.get(api_url, timeout=10)
            response.raise_for_status()
            data = response.json()

            api_token = data.get("token")
            expired_str = data.get("expired")

            if api_token != app_token:
                raise ValueError("Data tidak cocok")
            if not expired_str:
                raise ValueError("Data tidak ditemukan")

            expired_date_str = expired_str.split("T")[0]
            expired_date = datetime.strptime(expired_date_str, "%Y-%m-%d").date()
            if datetime.now().date() > expired_date:
                raise ValueError("Sinkronisasi data gagal")

            self.update_log("Data valid ✓")
        except Exception as e:
            error_msg = f"Invalid Data: {str(e)}"
            self.root.after(
                0,
                lambda: messagebox.showerror(
                    title="Automation Abort",
                    message="Data is currently unrecognize/invalid, Process Halted",
                ),
            )
            self.update_log(error_msg)
            self.root.after(0, lambda: self.start_button.configure(state="normal"))
            return

        # 2. Cek apakah file Excel masih terbuka
        if not os.path.exists(excel_path):
            self.root.after(
                0,
                lambda: messagebox.showerror(
                    title="File Tidak Ditemukan",
                    message=f"File Excel tidak ditemukan:\n{excel_path}",
                ),
            )
            self.update_log("File Excel tidak ditemukan.")
            self.root.after(0, lambda: self.start_button.configure(state="normal"))
            return

        if is_excel_file_open(excel_path):
            self.root.after(
                0,
                lambda: messagebox.showerror(
                    title="Excel Masih Terbuka",
                    message=(
                        f"File Excel masih terbuka:\n{os.path.basename(excel_path)}\n\n"
                        "Silakan tutup file Excel terlebih dahulu lalu klik Start kembali."
                    ),
                ),
            )
            self.update_log("Dibatalkan: File Excel masih terbuka.")
            self.root.after(0, lambda: self.start_button.configure(state="normal"))
            return

        # 3. Jalankan UIAutomation Enterprise Browser
        try:
            runner = OtibotRunner(
                log_callback=self.update_log,
                on_otp_required=self._prompt_otp_from_worker,
                on_confirm_submit=self._prompt_confirm_submit_from_worker,
                on_site_step_done=self._prompt_site_step_done_from_worker,
            )
            runner.run_batch(
                excel_path=excel_path,
                folder_path=folder_path,
                username=username,
                password=password,
                skip_confirm_callback=self.get_skip_confirm_status,
            )
            self.root.after(
                0,
                lambda: messagebox.showinfo(
                    "Selesai",
                    "Proses batch selesai dijalankan.",
                ),
            )
        except Exception as e:
            err_str = str(e)
            self.root.after(
                0,
                lambda msg=err_str: messagebox.showerror(
                    "Error Automation", f"Proses terhenti:\n{msg}"
                ),
            )
            self.update_log(f"ERROR: {err_str}")
        finally:
            self.root.after(0, lambda: self.start_button.configure(state="normal"))