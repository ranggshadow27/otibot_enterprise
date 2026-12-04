# OTIBOT — OPEN/UPDATE Ticket Automation

Aplikasi desktop berbasis **Python** dan **CustomTkinter** untuk mengotomatiskan proses _Open Ticket_ serta pengisian data tiket dan lampiran (_evidence_) secara _batch_ dari file Excel ke **Enterprise Browser** di latar belakang (_background execution_).

---

## Fitur Utama

- **Background UI Automation**: Berjalan di latar belakang menggunakan Win32 API & Windows UI Automation tanpa mencuri fokus jendela aktif pengguna.
- **Smart Login & Error Detection**: Mendeteksi otomatis status halaman login, validasi kesalahan kredensial/akun tidak aktif secara cepat (_fail-fast_), serta dukungan jeda konfirmasi OTP.
- **Batch Processing dari Excel**: Membaca daftar `site_id` beserta detail tiket (`trouble`, `nmt_tt`, `action`, `indication`, `remark`, `problem_map`, `trouble_category`) secara berurutan.
- **Deteksi Otomatis Multi-Attachment**: Memindai folder _evidence_ berdasarkan kecocokan `site_id` dan mengurutkan berdasarkan _Date Modified_ terbaru untuk diunggah ke slot lampiran yang tersedia.
- **Standalone Build (Single `.exe`)**: Mendukung kompilasi menggunakan **PyArmor** dan **PyInstaller** menjadi satu file executable mandiri beserta aset ikon aplikasi.

---

## Struktur Direktori

```text
otibot/
├── core/
│   ├── browser_session.py    # Manajemen sesi & login Enterprise Browser
│   ├── form_filler.py        # Otomasi pengisian form Open Ticket & upload file
│   ├── logic.py              # Orkestrasi eksekusi batch dari Excel
│   └── win32_uia.py          # Helper Win32 API & UIAutomation background
├── ui/
│   └── app.py                # Antarmuka pengguna (CustomTkinter)
├── utils/
│   ├── config.py             # Konstanta konfigurasi aplikasi
│   └── secrets_loader.py     # Loader konfigurasi runtime
├── build_exe.py              # Script obfuscation & build single-file .exe
├── main.py                   # Entry point aplikasi
├── mhg-otibot-app.ico        # Ikon aplikasi
└── requirements.txt          # Daftar dependensi Python
```

---

## Prasyarat Sistem

- **Sistem Operasi**: Windows 10 / Windows 11
- **Python**: Versi 3.10 atau lebih baru
- **Browser Target**: Enterprise Browser (dalam kondisi terbuka / tidak _minimized_)

---

## Instalasi & Menjalankan (Mode Development)

1. **Clone atau salin repositori** ke direktori lokal.
2. **Buat dan aktifkan virtual environment** (opsional namun disarankan):
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```
3. **Install dependensi**:
   ```bash
   pip install -r requirements.txt
   ```
4. **Siapkan konfigurasi environment**:
   Buat file `.env` pada root folder proyek sesuai kebutuhan konfigurasi internal aplikasi (lihat panduan administrator tim).
5. **Jalankan aplikasi**:
   ```bash
   python main.py
   ```

---

## Panduan Penggunaan

1. Buka **Enterprise Browser** dan pastikan jendela tidak dalam keadaan _minimized_.
2. Jalankan **OTIBOT App**.
3. Masukkan **Username** dan **Password** akun.
4. Klik **Choose** pada _Insert Excel File_ untuk memilih file data tiket (`.xlsx` / `.xls`). Pastikan file Excel dalam kondisi tertutup sebelum memulai.
5. Klik **Choose** pada _Select Image Folder_ untuk memilih folder penyimpanan file lampiran/_evidence_.
6. Atur opsi **Skip Submit Confirmation** sesuai kebutuhan.
7. Klik **Start Automation** untuk memulai proses.

---

## Build Standalone Executable (`.exe`)

Untuk mengemas aplikasi menjadi satu file `OTIBOT.exe` mandiri (termasuk ikon dan aset UI):

```bash
python build_exe.py
```

Hasil kompilasi akan tersedia di `dist/OTIBOT.exe` dan dapat dijalankan langsung tanpa perlu menyertakan file `.ico` atau kode sumber secara terpisah.
