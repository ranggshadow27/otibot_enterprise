# build_exe.py
import importlib.util
import os
import secrets
import shutil
import subprocess
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(ROOT_DIR, ".env")
COMPILED_SECRETS_FILE = os.path.join(ROOT_DIR, "utils", "_compiled_secrets.py")
OBF_DIR = os.path.join(ROOT_DIR, "build", "obf")
STAGE_CORE_DIR = os.path.join(ROOT_DIR, "build", "stage_core")
ICON_FILE = os.path.join(ROOT_DIR, "mhg-otibot-app.ico")

# File yang melebihi batas ukuran bytecode PyArmor Trial (~32 KB)
TRIAL_BYPASS_CORE_FILES = {"form_filler.py"}

THIRD_PARTY_MODULES = [
    "uiautomation",
    "comtypes",
    "pandas",
    "openpyxl",
    "requests",
    "customtkinter",
    "dotenv",
    "win32api",
    "win32con",
    "win32gui",
    "win32process",
    "pywintypes",
    "PIL",
]


def read_env():
    vals = {}
    if not os.path.exists(ENV_FILE):
        raise FileNotFoundError(
            ".env tidak ditemukan! Buat file .env dengan OTIBOT_API_URL dan OTIBOT_APP_TOKEN."
        )
    with open(ENV_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals["OTIBOT_API_URL"], vals["OTIBOT_APP_TOKEN"]


def xor_bytes(text, key):
    raw = text.encode("utf-8")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(raw))


def generate_compiled_secrets(api_url, app_token):
    key = secrets.token_bytes(32)
    enc_url = xor_bytes(api_url, key)
    enc_token = xor_bytes(app_token, key)

    content = (
        "# Auto-generated during build_exe.py\n"
        f"XOR_KEY = {repr(key)}\n"
        f"ENC_API_URL = {repr(enc_url)}\n"
        f"ENC_APP_TOKEN = {repr(enc_token)}\n"
    )
    with open(COMPILED_SECRETS_FILE, "w", encoding="utf-8") as f:
        f.write(content)


def prepare_staged_core():
    """Pisahkan file core yang lolos batas PyArmor Trial dari file besar."""
    if os.path.exists(STAGE_CORE_DIR):
        shutil.rmtree(STAGE_CORE_DIR)
    os.makedirs(STAGE_CORE_DIR, exist_ok=True)

    src_core = os.path.join(ROOT_DIR, "core")
    staged = []
    bypassed = []
    for entry in sorted(os.listdir(src_core)):
        src_path = os.path.join(src_core, entry)
        if not os.path.isfile(src_path) or not entry.endswith(".py"):
            continue
        if entry in TRIAL_BYPASS_CORE_FILES:
            bypassed.append(entry)
        else:
            shutil.copy2(src_path, os.path.join(STAGE_CORE_DIR, entry))
            staged.append(entry)
    return staged, bypassed


def collect_obf_hidden_imports(obf_dir):
    """Kumpulkan semua paket & submodul di build/obf agar terbaca PyInstaller."""
    modules = set()
    for root, dirs, files in os.walk(obf_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        rel_root = os.path.relpath(root, obf_dir)
        pkg_prefix = "" if rel_root == "." else rel_root.replace(os.sep, ".")

        if pkg_prefix:
            modules.add(pkg_prefix)

        for fname in files:
            if fname == "main.py" and not pkg_prefix:
                continue
            if fname.endswith(".py"):
                stem = fname[:-3]
                if stem == "__init__":
                    if pkg_prefix:
                        modules.add(pkg_prefix)
                else:
                    full_mod = f"{pkg_prefix}.{stem}" if pkg_prefix else stem
                    modules.add(full_mod)
            elif fname.endswith(".pyd") and pkg_prefix:
                stem = fname.split(".")[0]
                modules.add(f"{pkg_prefix}.{stem}")

    return sorted(modules)


def build():
    if not os.path.exists(ICON_FILE):
        raise FileNotFoundError(
            f"File icon tidak ditemukan: {ICON_FILE}. Pastikan 'mhg-otibot-app.ico' ada di root project."
        )

    api_url, app_token = read_env()
    generate_compiled_secrets(api_url, app_token)

    try:
        if os.path.exists(OBF_DIR):
            shutil.rmtree(OBF_DIR)
        os.makedirs(OBF_DIR, exist_ok=True)

        staged_core, bypassed_core = prepare_staged_core()

        # 1. Obfuscate main.py, ui, utils dengan PyArmor
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pyarmor.cli",
                "gen",
                "-O",
                OBF_DIR,
                "main.py",
                "ui",
                "utils",
            ],
            cwd=ROOT_DIR,
            check=True,
        )

        # 2. Obfuscate file core (<32 KB) langsung ke build/obf/core/
        obf_core_dir = os.path.join(OBF_DIR, "core")
        os.makedirs(obf_core_dir, exist_ok=True)
        if staged_core:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pyarmor.cli",
                    "gen",
                    "-O",
                    obf_core_dir,
                    *[os.path.join(STAGE_CORE_DIR, f) for f in staged_core],
                ],
                cwd=ROOT_DIR,
                check=True,
            )
            # Hapus duplikat pyarmor_runtime_* di dalam core/ (sudah ada di root OBF_DIR)
            for entry in os.listdir(obf_core_dir):
                if entry.startswith("pyarmor_runtime_"):
                    shutil.rmtree(os.path.join(obf_core_dir, entry), ignore_errors=True)

        # Salin file core yang di-bypass agar dikompilasi menjadi .pyc oleh PyInstaller
        for fname in bypassed_core:
            shutil.copy2(
                os.path.join(ROOT_DIR, "core", fname),
                os.path.join(obf_core_dir, fname),
            )

        # Pastikan setiap folder paket memiliki __init__.py
        for pkg_name in ("core", "ui", "utils"):
            pkg_dir = os.path.join(OBF_DIR, pkg_name)
            init_file = os.path.join(pkg_dir, "__init__.py")
            if os.path.isdir(pkg_dir) and not os.path.exists(init_file):
                with open(init_file, "w", encoding="utf-8"):
                    pass

        # 3. Kumpulkan semua hidden-import lokal (terenkripsi) & pihak ketiga
        hidden_imports = collect_obf_hidden_imports(OBF_DIR)
        for mod in THIRD_PARTY_MODULES:
            if importlib.util.find_spec(mod) is not None:
                hidden_imports.append(mod)

        # 4. Bundle 1 file (.exe) dengan PyInstaller
        pyinstaller_cmd = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--windowed",
            "--name=OTIBOT",
            f"--paths={OBF_DIR}",
            f"--icon={ICON_FILE}",
            f"--add-data={ICON_FILE};.",
            "--collect-all=customtkinter",
            "--collect-submodules=comtypes",
        ]
        for mod in hidden_imports:
            pyinstaller_cmd.append(f"--hidden-import={mod}")

        pyinstaller_cmd.append(os.path.join(OBF_DIR, "main.py"))

        subprocess.run(pyinstaller_cmd, cwd=ROOT_DIR, check=True)
        print("\n[SUKSES] Build 1 file selesai -> dist/OTIBOT.exe")
    finally:
        if os.path.exists(COMPILED_SECRETS_FILE):
            os.remove(COMPILED_SECRETS_FILE)
        if os.path.exists(OBF_DIR):
            shutil.rmtree(OBF_DIR, ignore_errors=True)
        if os.path.exists(STAGE_CORE_DIR):
            shutil.rmtree(STAGE_CORE_DIR, ignore_errors=True)


if __name__ == "__main__":
    build()