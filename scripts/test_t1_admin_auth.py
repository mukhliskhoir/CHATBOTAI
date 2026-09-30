"""Uji T-1: endpoint /api/admin/* harus 401 tanpa login, 200 dengan sesi admin."""
import json
from fastapi.testclient import TestClient
from app.main import app
from app.core.config import settings

client = TestClient(app)
hasil = {}

# 1. Tanpa sesi → semua endpoint admin wajib 401
for path in ["/api/admin/dashboard", "/api/admin/categories", "/api/admin/documents"]:
    r = client.get(path)
    hasil[f"GET {path} (tanpa login)"] = r.status_code

r = client.post("/api/admin/documents/text", json={"category_code": "INFO_RS", "title": "probe", "content": "probe"})
hasil["POST documents/text (tanpa login)"] = r.status_code

# 2. Login admin → sesi → dashboard 200
r = client.post("/admin/login", data={"username": settings.admin_username, "password": settings.admin_password}, follow_redirects=False)
hasil["POST /admin/login"] = r.status_code
r = client.get("/api/admin/dashboard")
hasil["GET dashboard (sesudah login)"] = r.status_code
hasil["dashboard payload"] = (r.json() if r.status_code == 200 else r.text[:100])

# 3. Chat publik harus TIDAK terpengaruh (tanpa login tetap jalan)
r = client.post("/api/chat", json={"message": "jam besuk"})
hasil["POST /api/chat (publik)"] = r.status_code
try:
    hasil["chat status field"] = r.json().get("retrieval_status")
except Exception as e:
    hasil["chat parse"] = str(e)

# 4. Logout → sesi hilang → 401 lagi
r = client.post("/admin/logout", follow_redirects=False)
r = client.get("/api/admin/dashboard")
hasil["GET dashboard (sesudah logout)"] = r.status_code

print(json.dumps(hasil, indent=1, ensure_ascii=False))
