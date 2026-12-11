import os, csv, io, json, hmac, hashlib, base64, urllib.request, urllib.error
from datetime import datetime
from fastapi import FastAPI, Request, Form, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None

from app.database import init_db, get_connection
from app.generate_qr import generate_qr_codes

app = FastAPI(title="Siirt EEE Smart Lab System")
init_db()
os.makedirs("static/docs_lab", exist_ok=True)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

SECRET_SALT = b"siirt_eee_lab_faisal_2026_secret"

def ensure_schema():
    conn = get_connection()
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('admin_password', 'siirt')")
    conn.execute("UPDATE settings SET value='12' WHERE key='total_sets' AND value='5'")
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('total_sets', '12')")
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('gemini_api_key', '')")
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('lab_ticker', 'Siirt Üniversitesi Elektrik Devreleri Laboratuvarına Hoş Geldiniz! Devre enerjilendirmeden önce bağlantıları kontrol ediniz.')")
    cols_e = [r[1] for r in conn.execute("PRAGMA table_info(experiments)")]
    if "pdf_path" not in cols_e:
        conn.execute("ALTER TABLE experiments ADD COLUMN pdf_path TEXT")
    cols_d = [r[1] for r in conn.execute("PRAGMA table_info(documents)")]
    if "file_path" not in cols_d:
        conn.execute("ALTER TABLE documents ADD COLUMN file_path TEXT")
    conn.commit()
    conn.close()

ensure_schema()
if os.environ.get("RENDER_EXTERNAL_URL") or not os.path.exists("static/qr_codes/deney_seti_1.png"):
    generate_qr_codes(num_sets=12)
class QuestionPayload(BaseModel):
    question: str
    set_id: int

def get_setting(conn, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row and row["value"] is not None else default

def make_auth_token(password: str) -> str:
    return hmac.new(SECRET_SALT, password.encode("utf-8"), hashlib.sha256).hexdigest()

def is_admin(request: Request) -> bool:
    cookie_val = request.cookies.get("lab_admin_session", "")
    if not cookie_val:
        return False
    conn = get_connection()
    pw = get_setting(conn, "admin_password", "siirt")
    conn.close()
    return hmac.compare_digest(cookie_val, make_auth_token(pw))

def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=303, headers={"Location": "/login"})

@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    return RedirectResponse(url="/admin" if is_admin(request) else "/login")

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, error: int = 0):
    if is_admin(request):
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(request=request, name="login.html", context={"error": error})

@app.post("/login")
def do_login(password: str = Form(...)):
    conn = get_connection()
    real_pw = get_setting(conn, "admin_password", "siirt")
    conn.close()
    if hmac.compare_digest(password.strip(), real_pw):
        resp = RedirectResponse(url="/admin", status_code=303)
        resp.set_cookie("lab_admin_session", make_auth_token(real_pw), httponly=True, samesite="lax", max_age=43200)
        return resp
    return RedirectResponse(url="/login?error=1", status_code=303)

@app.get("/logout")
def do_logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("lab_admin_session")
    return resp

@app.get("/set/{set_id}", response_class=HTMLResponse)
def student_view(request: Request, set_id: int, submitted: int = 0):
    conn = get_connection()
    total_sets = int(get_setting(conn, "total_sets", "12"))
    if set_id < 1 or set_id > total_sets:
        conn.close()
        raise HTTPException(status_code=404, detail="Geçersiz Deney Seti Numarası")

    active_id = int(get_setting(conn, "active_experiment_id", "1"))
    active_exp = conn.execute("SELECT * FROM experiments WHERE id=?", (active_id,)).fetchone() or conn.execute("SELECT * FROM experiments ORDER BY id ASC LIMIT 1").fetchone()
    documents = conn.execute("SELECT * FROM documents ORDER BY id DESC").fetchall()
    set_requests = conn.execute("SELECT * FROM missing_requests WHERE set_id=? ORDER BY id DESC LIMIT 10", (set_id,)).fetchall()
    ticker = get_setting(conn, "lab_ticker", "")
    handover_state = get_setting(conn, f"handover_set_{set_id}", "")
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="student.html",
        context={
            "set_id": set_id,
            "active_exp": active_exp,
            "documents": documents,
            "set_requests": set_requests,
            "submitted": submitted,
            "ticker": ticker,
            "handover_state": handover_state
        }
    )

@app.get("/api/set/{set_id}/requests")
def get_student_requests(set_id: int):
    conn = get_connection()
    rows = conn.execute("SELECT * FROM missing_requests WHERE set_id=? ORDER BY id DESC LIMIT 10", (set_id,)).fetchall()
    ticker = get_setting(conn, "lab_ticker", "")
    handover = get_setting(conn, f"handover_set_{set_id}", "")
    conn.close()
    return {"requests": [dict(r) for r in rows], "ticker": ticker, "handover": handover}

@app.post("/set/{set_id}/request")
def create_missing_request(set_id: int, component_name: str = Form(...), quantity: int = Form(...)):
    conn = get_connection()
    conn.execute(
        "INSERT INTO missing_requests (set_id, component_name, quantity) VALUES (?, ?, ?)",
        (set_id, component_name.strip(), quantity)
    )
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, '')", (f"handover_set_{set_id}",))
    conn.commit()
    conn.close()
    return RedirectResponse(url=f"/set/{set_id}?submitted=1", status_code=303)

@app.post("/api/set/{set_id}/handover")
def submit_handover(set_id: int):
    now_str = datetime.now().strftime("%H:%M")
    conn = get_connection()
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (f"handover_set_{set_id}", f"Hazır ({now_str})"))
    conn.commit()
    conn.close()
    return {"ok": True, "status": f"Hazır ({now_str})"}

@app.post("/admin/reset-handover/{set_id}")
def reset_handover(request: Request, set_id: int):
    require_admin(request)
    conn = get_connection()
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, '')", (f"handover_set_{set_id}",))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/admin/reset-all-handovers")
def reset_all_handovers(request: Request):
    require_admin(request)
    conn = get_connection()
    conn.execute("DELETE FROM settings WHERE key LIKE 'handover_set_%'")
    conn.commit()
    conn.close()
    return {"ok": True}

@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, saved: str = ""):
    if not is_admin(request):
        return RedirectResponse(url="/login", status_code=303)
    conn = get_connection()
    active_id = int(get_setting(conn, "active_experiment_id", "1"))
    total_sets = int(get_setting(conn, "total_sets", "12"))
    gemini_key = get_setting(conn, "gemini_api_key", "")
    ticker = get_setting(conn, "lab_ticker", "")
    experiments = conn.execute("SELECT * FROM experiments ORDER BY id ASC").fetchall()
    requests_list = conn.execute("SELECT * FROM missing_requests ORDER BY id DESC").fetchall()
    documents = conn.execute("SELECT * FROM documents ORDER BY id DESC").fetchall()
    top_rows = conn.execute("SELECT component_name, SUM(quantity) as total_q FROM missing_requests GROUP BY component_name ORDER BY total_q DESC LIMIT 5").fetchall()
    top_component = f"{top_rows[0]['component_name']} ({top_rows[0]['total_q']})" if top_rows else "Henüz Yok"
    handovers = {i: get_setting(conn, f"handover_set_{i}", "") for i in range(1, total_sets + 1)}
    conn.close()

    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "active_exp_id": active_id,
            "total_sets": total_sets,
            "gemini_key": gemini_key,
            "ticker": ticker,
            "experiments": experiments,
            "requests": requests_list,
            "documents": documents,
            "top_rows": [dict(r) for r in top_rows],
            "top_component": top_component,
            "handovers": handovers,
            "saved": saved
        }
    )

@app.get("/api/admin/requests")
def get_admin_requests(request: Request):
    if not is_admin(request):
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    conn = get_connection()
    total_sets = int(get_setting(conn, "total_sets", "12"))
    rows = conn.execute("SELECT * FROM missing_requests ORDER BY id DESC").fetchall()
    top_rows = conn.execute("SELECT component_name, SUM(quantity) as total_q FROM missing_requests GROUP BY component_name ORDER BY total_q DESC LIMIT 5").fetchall()
    handovers = {str(i): get_setting(conn, f"handover_set_{i}", "") for i in range(1, total_sets + 1)}
    conn.close()
    return {
        "requests": [dict(r) for r in rows],
        "handovers": handovers,
        "top_rows": [dict(r) for r in top_rows],
        "total_sets": total_sets
    }

@app.post("/admin/ticker")
def update_ticker(request: Request, ticker_text: str = Form(...)):
    require_admin(request)
    conn = get_connection()
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('lab_ticker', ?)", (ticker_text.strip(),))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin?saved=ticker", status_code=303)

@app.post("/admin/set-experiment")
def set_active_experiment(request: Request, experiment_id: int = Form(...)):
    require_admin(request)
    conn = get_connection()
    conn.execute("UPDATE settings SET value=? WHERE key='active_experiment_id'", (str(experiment_id),))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin?saved=exp", status_code=303)

@app.post("/admin/complete/{req_id}")
def complete_request(request: Request, req_id: int):
    require_admin(request)
    conn = get_connection()
    conn.execute("UPDATE missing_requests SET status='Tamamlandı' WHERE id=?", (req_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/admin/complete-set/{set_id}")
def complete_set_requests(request: Request, set_id: int):
    require_admin(request)
    conn = get_connection()
    conn.execute("UPDATE missing_requests SET status='Tamamlandı' WHERE set_id=? AND status='Beklemede'", (set_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/admin/delete/{req_id}")
def delete_request(request: Request, req_id: int):
    require_admin(request)
    conn = get_connection()
    conn.execute("DELETE FROM missing_requests WHERE id=?", (req_id,))
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/admin/delete-completed")
def delete_all_completed(request: Request):
    require_admin(request)
    conn = get_connection()
    conn.execute("DELETE FROM missing_requests WHERE status != 'Beklemede'")
    conn.commit()
    conn.close()
    return {"ok": True}

@app.post("/admin/add-doc")
def add_document(request: Request, category: str = Form(...), title: str = Form(...), content: str = Form(...)):
    require_admin(request)
    conn = get_connection()
    conn.execute("INSERT INTO documents (category, title, content) VALUES (?, ?, ?)", (category, title.strip(), content.strip()))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin?saved=doc", status_code=303)

@app.post("/admin/upload-pdf")
async def upload_pdf(request: Request, title: str = Form(...), experiment_id: int = Form(0), pdf_file: UploadFile = File(...)):
    require_admin(request)
    safe_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{os.path.basename(pdf_file.filename)}"
    save_path = os.path.join("static", "docs_lab", safe_name)
    raw_bytes = await pdf_file.read()
    with open(save_path, "wb") as f:
        f.write(raw_bytes)

    extracted = ""
    if PdfReader is not None:
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            pages = [p.extract_text() or "" for p in reader.pages[:15]]
            extracted = "\n".join(pages).strip()[:15000]
        except Exception:
            extracted = ""

    if not extracted:
        extracted = f"{title.strip()} adlı PDF deney föyü sisteme yüklendi."

    web_url = f"/static/docs_lab/{safe_name}"
    conn = get_connection()
    conn.execute(
        "INSERT INTO documents (category, title, content, file_path) VALUES (?, ?, ?, ?)",
        ("PDF Deney Föyü", title.strip(), extracted, web_url)
    )
    if experiment_id > 0:
        conn.execute("UPDATE experiments SET pdf_path=? WHERE id=?", (web_url, experiment_id))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin?saved=pdf", status_code=303)

@app.post("/admin/delete-doc/{doc_id}")
def delete_doc(request: Request, doc_id: int):
    require_admin(request)
    conn = get_connection()
    conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/admin?saved=del", status_code=303)

@app.post("/admin/set-count")
def update_set_count(request: Request, total_sets: int = Form(...)):
    require_admin(request)
    conn = get_connection()
    conn.execute("UPDATE settings SET value=? WHERE key='total_sets'", (str(total_sets),))
    conn.commit()
    conn.close()
    generate_qr_codes(num_sets=total_sets)
    return RedirectResponse(url="/admin?saved=qr", status_code=303)

@app.post("/admin/settings")
def save_admin_settings(request: Request, gemini_api_key: str = Form(""), new_password: str = Form("")):
    require_admin(request)
    conn = get_connection()
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('gemini_api_key', ?)", (gemini_api_key.strip(),))
    pw_to_use = get_setting(conn, "admin_password", "siirt")
    if new_password.strip():
        pw_to_use = new_password.strip()
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('admin_password', ?)", (pw_to_use,))
    conn.commit()
    conn.close()
    resp = RedirectResponse(url="/admin?saved=settings", status_code=303)
    resp.set_cookie("lab_admin_session", make_auth_token(pw_to_use), httponly=True, samesite="lax", max_age=43200)
    return resp

@app.get("/admin/print-qr", response_class=HTMLResponse)
def print_qr_page(request: Request):
    if not is_admin(request):
        return RedirectResponse(url="/login", status_code=303)
    conn = get_connection()
    total_sets = int(get_setting(conn, "total_sets", "12"))
    conn.close()
    return templates.TemplateResponse(request=request, name="print_qr.html", context={"total_sets": total_sets})

@app.get("/admin/export-csv")
def export_csv(request: Request):
    if not is_admin(request):
        return RedirectResponse(url="/login", status_code=303)
    conn = get_connection()
    rows = conn.execute("SELECT id, set_id, component_name, quantity, status, created_at FROM missing_requests ORDER BY id DESC").fetchall()
    conn.close()

    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["ID", "Deney Seti", "Malzeme Adi", "Miktar", "Durum", "Tarih/Saat"])
    for r in rows:
        writer.writerow([r["id"], f"Deney Seti {r['set_id']}", r["component_name"], r["quantity"], r["status"], r["created_at"]])

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=siirt_lab_talepler.csv"}
    )

def call_gemini_parts(api_key: str, parts: list) -> str:
    for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            raise
    return ""

@app.post("/api/ask")
def ask_assistant(payload: QuestionPayload):
    conn = get_connection()
    docs = conn.execute("SELECT * FROM documents ORDER BY id DESC").fetchall()
    active_id = int(get_setting(conn, "active_experiment_id", "1"))
    active_exp = conn.execute("SELECT * FROM experiments WHERE id=?", (active_id,)).fetchone() or conn.execute("SELECT * FROM experiments ORDER BY id ASC LIMIT 1").fetchone()
    api_key = get_setting(conn, "gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
    conn.close()

    if api_key:
        context_parts = [f"Aktif Deney: {active_exp['title']} - {active_exp['summary']}"]
        for d in docs[:6]:
            context_parts.append(f"[{d['category']} - {d['title']}]: {d['content'][:3500]}")
        full_prompt = (
            "Sen Siirt Üniversitesi Elektrik-Elektronik Mühendisliği Devre Analizi Laboratuvarı yapay zeka asistanısın. "
            "Öğrenciye Türkçe, net, güvenli ve teknik açıdan doğru şekilde yardımcı ol. "
            "Öncelikle aşağıdaki laboratuvar dokümanlarını ve aktif deney bilgilerini kullan.\n\n"
            + "\n\n".join(context_parts)
            + f"\n\nÖğrenci Sorusu (Deney Seti {payload.set_id}): {payload.question}"
        )
        try:
            ai_reply = call_gemini_parts(api_key, [{"text": full_prompt}])
            if ai_reply:
                return {"answer": ai_reply, "source": "Gemini AI • Laboratuvar Bilgi Sistemi"}
        except Exception:
            pass

    q_words = [w.lower() for w in payload.question.split() if len(w) > 2]
    best_doc = None
    best_score = 0
    for doc in docs:
        text = (doc["title"] + " " + doc["content"]).lower()
        score = sum(1 for w in q_words if w in text)
        if score > best_score:
            best_score = score
            best_doc = doc

    if best_doc and best_score > 0:
        snippet = best_doc["content"][:550] + ("..." if len(best_doc["content"]) > 550 else "")
        return {"answer": snippet, "source": best_doc["title"]}

    exp_text = f"{active_exp['title']} {active_exp['summary']}".lower()
    if any(w in exp_text for w in q_words):
        return {"answer": f"{active_exp['title']}: {active_exp['summary']}", "source": active_exp["title"]}

    return {
        "answer": "Laboratuvar dokümanlarında bu soruyla ilgili yeterli bilgi bulunamadı. Lütfen laboratuvar öğretim elemanına danışınız.",
        "source": "Bilgi Bulunamadı (Öğretim Elemanına Yönlendirildi)"
    }

@app.post("/api/check-circuit")
async def check_circuit_vision(set_id: int = Form(...), notes: str = Form(""), image: UploadFile = File(...)):
    conn = get_connection()
    active_id = int(get_setting(conn, "active_experiment_id", "1"))
    active_exp = conn.execute("SELECT * FROM experiments WHERE id=?", (active_id,)).fetchone() or conn.execute("SELECT * FROM experiments ORDER BY id ASC LIMIT 1").fetchone()
    api_key = get_setting(conn, "gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
    conn.close()

    if not api_key:
        return {
            "ok": False,
            "analysis": "Kamera ile devre analizi (Gemini Vision) için Yönetim Panelinden Google Gemini API anahtarı girilmelidir."
        }

    raw = await image.read()
    b64_img = base64.b64encode(raw).decode("ascii")
    mime = image.content_type or "image/jpeg"

    prompt = (
        f"Sen Siirt Üniversitesi Elektrik-Elektronik Mühendisliği laboratuvar asistanısın. "
        f"Öğrenci (Deney Seti {set_id}) kurduğu devrenin fotoğrafını gönderdi. "
        f"Aktif Deney: {active_exp['title']} ({active_exp['summary']}). "
        f"Öğrenci Notu: {notes or 'Belirtilmedi'}. "
        f"Fotoğraftaki breadboard bağlantılarını, direnç/LED/kondansatör kutuplarını ve kısa devre risklerini kontrol et. "
        f"Kısa, maddeler halinde ve anlaşılır Türkçe geri bildirim ver. Enerji vermeden önce dikkat edilmesi gerekenleri vurgula."
    )

    try:
        reply = call_gemini_parts(api_key, [
            {"text": prompt},
            {"inlineData": {"mimeType": mime, "data": b64_img}}
        ])
        return {"ok": True, "analysis": reply}
    except Exception as e:
        return {"ok": False, "analysis": f"Görsel analiz sırasında hata oluştu: {str(e)}"}
