from pathlib import Path
from fastapi import FastAPI, Form, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core.config import settings
from app.repositories.database import get_connection
from app.routers.admin_kb import router as admin_kb_router
from app.routers.admin_chat import router as admin_chat_router
from app.routers.chat import router as chat_router

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="AI RAG RSMS",
    version="1.0.0",
)


@app.on_event("startup")
async def _warmup() -> None:
    """Panaskan koneksi agar pasien pertama tidak membayar cold-start.

    Terukur: embedding panggilan pertama setelah idle butuh ~3,1 dtk vs 0,6 dtk
    saat panas (DNS/TCP/TLS + pemanasan gateway). DB remote pun butuh koneksi
    baru. Jalan sebagai task latar — startup tidak pernah tertahan bila
    gateway/DB sedang mati, dan kegagalan warm-up hanya dicatat.
    """
    import asyncio, logging

    log = logging.getLogger("dara.warmup")

    async def _run():
        try:
            await asyncio.to_thread(
                __import__("app.services.embedding_service",
                            fromlist=["embedding_service"]).embedding_service
                .get_query_embedding, "warmup"
            )
            await asyncio.to_thread(get_connection)
            log.info("WARMUP selesai (embedding+DB panas)")
        except Exception as exc:
            log.warning("WARMUP gagal (tidak fatal): %s: %s",
                        type(exc).__name__, str(exc)[:120])

    asyncio.create_task(_run())

# Proxy headers middleware untuk mendeteksi IP asli client dibalik Caddy/reverse proxy
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

# Middleware untuk sesi
app.add_middleware(
    SessionMiddleware,
    secret_key="Tc2Dv9Igh9s_BW-u0SRhZsqmnk9fkHC490CJgcahN7QQU4D8zWngn06v_ChXo0bC",
    same_site="lax",
    https_only=False,  # Ubah ke True setelah menggunakan HTTPS.
)

# Mount Static Files
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# Template Loader
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# Include Routers
app.include_router(admin_kb_router)
app.include_router(admin_chat_router)
app.include_router(chat_router)

@app.get("/", response_class=HTMLResponse)
def root_page(request: Request):
    """Root langsung menampilkan halaman chatbot."""
    return templates.TemplateResponse(
        request,
        "chat.html",
        {},
    )

@app.get("/health")
def health_check():
    """Cek status aplikasi dan koneksi database."""
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT
                @@SERVERNAME AS server_name,
                CAST(SERVERPROPERTY('ProductVersion') AS VARCHAR(50)) AS product_version,
                DB_NAME() AS database_name
            """
        )
        row = cursor.fetchone()
        cursor.close()
        connection.close()

        return {
            "status": "ok",
            "application": "AI RAG RSMS",
            "database": "connected",
            "server_name": row.server_name,
            "sql_server_version": row.product_version,
            "database_name": row.database_name,
        }
    except Exception as exc:
        return {
            "status": "error",
            "application": "AI RAG RSMS",
            "database": "disconnected",
            "detail": str(exc),
        }

@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    """Halaman Login Admin."""
    if request.session.get("admin_authenticated"):
        return RedirectResponse("/admin", status_code=303)

    return templates.TemplateResponse(
        request,
        "login.html",
        {"error": None},
    )

@app.post("/admin/login", response_class=HTMLResponse)
def admin_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    """Proses Login Admin."""
    # Dummy validator: Ganti dengan implementasi nyata.
    def credentials_are_valid(user, pwd):
        return user == settings.admin_username and pwd == settings.admin_password

    if not credentials_are_valid(username, password):
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Username atau password salah."},
            status_code=401,
        )

    request.session["admin_authenticated"] = True
    request.session["admin_username"] = username
    return RedirectResponse("/admin", status_code=303)

@app.post("/admin/logout")
def admin_logout(request: Request):
    """Proses Logout Admin."""
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)

@app.get("/admin", response_class=HTMLResponse)
def admin_portal(request: Request):
    """Portal Admin setelah Login."""
    if not request.session.get("admin_authenticated"):
        return RedirectResponse("/admin/login", status_code=303)

    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "admin_username": request.session.get("admin_username", "Admin"),
        },
    )

@app.get("/chat", response_class=RedirectResponse)
def chat_root(request: Request):
    """Alias konsisten /chat -> /chatbot/."""
    return RedirectResponse(url="/chatbot/", status_code=307)

@app.get("/chatbot", response_class=RedirectResponse)
def chatbot_root(request: Request):
    """Alias publik /chatbot -> /chatbot/."""
    return RedirectResponse(url="/chatbot/", status_code=307)

@app.get("/chatbot/", response_class=HTMLResponse)
def chatbot_page(request: Request):
    """Alias publik /chatbot/ yang langsung menampilkan halaman chat."""
    return templates.TemplateResponse(
        request,
        "chat.html",
        {},
    )


app.add_exception_handler(RequestValidationError, lambda request, exc: JSONResponse(
    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
    content={
        "answer": "Pesan terdeteksi tidak valid. Silakan tulis pertanyaan lebih jelas.",
        "sources": [],
        "intent": "INVALID_INPUT",
        "retrieval_status": "VALIDATION_ERROR",
        "retrieved_chunks": 0,
    },
))