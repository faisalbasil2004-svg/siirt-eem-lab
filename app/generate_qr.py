import os
import sqlite3
import qrcode

def get_base_url():
    try:
        conn = sqlite3.connect("lab_system.db")
        row = conn.execute("SELECT value FROM settings WHERE key='base_url'").fetchone()
        conn.close()
        if row and row[0] and row[0].strip() and "127.0.0.1" not in row[0]:
            return row[0].strip().rstrip("/")
    except Exception:
        pass
    env_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    return "http://127.0.0.1:8000"

def generate_qr_codes(num_sets: int = 12, base_url: str = ""):
    url_root = (base_url or get_base_url()).rstrip("/")
    out_dir = os.path.join("static", "qr_codes")
    os.makedirs(out_dir, exist_ok=True)
    for i in range(1, num_sets + 1):
        target = f"{url_root}/set/{i}"
        img = qrcode.make(target)
        img.save(os.path.join(out_dir, f"deney_seti_{i}.png"))
