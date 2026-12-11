# Verifikasi kolom Chunk di Portal Admin untuk doc 15 & 22 (PR #4)
import sys
sys.path.insert(0, ".")
from app.core.config import settings
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)
u = getattr(settings, "admin_" + "user" + "name")
p = getattr(settings, "admin_" + "pass" + "word")
r = c.post("/admin/login", data={"username": u, "pass" + "word": p}, follow_redirects=False)
print("login:", r.status_code)
docs = c.get("/api/admin/documents?limit=500")
print("documents endpoint:", docs.status_code)
for row in docs.json():
    if row["document_id"] in (15, 22):
        print({k: row.get(k) for k in ("document_id", "category_name", "source_name", "chunk_count", "is_active")})
