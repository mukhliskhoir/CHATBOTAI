from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import settings
from app.repositories.database import get_connection
from app.routers.admin_kb import router as admin_kb_router
from app.routers.chat import router as chat_router
from app.services.auth_service import credentials_are_valid


BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="AI RAG RSMS",
    version="0.6.0",
)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    same_site="lax",
    https_only=False,  # Ubah True setelah HTTPS aktif.
)

app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app.include_router(admin_kb_router)
app.include_router(chat_router)


@app.get("/health")
def health_check():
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
            "server": row.server_name,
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



@app.get("/chat", response_class=HTMLResponse)
def chatbot_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="chat.html",
        context={},
    )

@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    if request.session.get("admin_authenticated"):
        return RedirectResponse("/admin", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None},
    )


@app.post("/admin/login", response_class=HTMLResponse)
def admin_login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    if not credentials_are_valid(username, password):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"error": "Username atau password salah."},
            status_code=401,
        )

    request.session["admin_authenticated"] = True
    request.session["admin_username"] = username
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/logout")
def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)


@app.get("/admin", response_class=HTMLResponse)
def admin_portal(request: Request):
    if not request.session.get("admin_authenticated"):
        return RedirectResponse("/admin/login", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="admin.html",
        context={
            "admin_username": request.session.get("admin_username", "Admin"),
        },
    )

