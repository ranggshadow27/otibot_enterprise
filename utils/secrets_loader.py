# utils/secrets_loader.py
import os

_FALLBACK_API_URL = (
    "https://script.google.com/macros/s/"
    "AKfycbyGv08iyugoWolQlg2AGZzZxooQy3nqd_S1x7n5GOTH0mwlqz-FpbldIuMPp-HJMwKI/"
    "exec?app_type=ticket_autom"
)
_FALLBACK_APP_TOKEN = "APP_otibotMHGCBOSS@ratiPRAY"


def _xor_decode(enc_bytes, key_bytes):
    return bytes(
        b ^ key_bytes[i % len(key_bytes)] for i, b in enumerate(enc_bytes)
    ).decode("utf-8")


def _load_dotenv_file(env_path):
    values = {}
    if not os.path.exists(env_path):
        return values
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def get_secrets():
    # 1. Mode compiled (.exe) via _compiled_secrets.py
    try:
        from utils import _compiled_secrets as cs  # type: ignore

        api_url = _xor_decode(cs.ENC_API_URL, cs.XOR_KEY)
        app_token = _xor_decode(cs.ENC_APP_TOKEN, cs.XOR_KEY)
        return api_url, app_token
    except Exception:
        pass

    # 2. Mode development (.env di root proyek)
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env_vals = _load_dotenv_file(os.path.join(root_dir, ".env"))

    api_url = os.environ.get("OTIBOT_API_URL") or env_vals.get(
        "OTIBOT_API_URL", _FALLBACK_API_URL
    )
    app_token = os.environ.get("OTIBOT_APP_TOKEN") or env_vals.get(
        "OTIBOT_APP_TOKEN", _FALLBACK_APP_TOKEN
    )
    return api_url, app_token