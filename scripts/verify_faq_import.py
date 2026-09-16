from app.services.faq_import_service import create_template
from fastapi.testclient import TestClient
from app.main import app
from app.repositories.database import db_connection

TITLE = "FAQ DEBUG TEST"
client = TestClient(app, raise_server_exceptions=True)
data = create_template()
response = client.post(
    "/api/admin/faq/import",
    data={"title": TITLE},
    files={"file": ("Template_FAQ_RSMS.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
)
print("endpoint", response.status_code, response.json())
document_id = response.json()["document_id"]
with db_connection() as conn:
    cur = conn.cursor()
    cur.execute("SELECT document_status, category_id FROM rag.kb_documents WHERE document_id=?", (document_id,))
    print("document", cur.fetchone())
    cur.execute("SELECT COUNT(*), MIN(chunk_index), MAX(chunk_index) FROM rag.kb_chunks WHERE document_id=?", (document_id,))
    print("chunks", cur.fetchone())
    cur.execute("SELECT TOP 1 status, progress_percent, total_chunks FROM rag.kb_ingestion_logs WHERE document_id=? ORDER BY ingestion_id DESC", (document_id,))
    print("ingestion", cur.fetchone())
    cur.execute("DELETE FROM rag.kb_chunks WHERE document_id=?", (document_id,))
    cur.execute("DELETE FROM rag.kb_ingestion_logs WHERE document_id=?", (document_id,))
    cur.execute("DELETE FROM rag.kb_documents WHERE document_id=?", (document_id,))
print("cleanup", document_id)
