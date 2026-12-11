# Verifikasi penutup PR#3 (read-only): metadata dim di DB + uji kosinus runtime vs DB
import json
import os
import sys

sys.path.insert(0, ".")
import pyodbc
from dotenv import load_dotenv

load_dotenv(".env")
from app.core.config import settings
from app.services.embedding_service import embedding_service

conn = pyodbc.connect(
    f"DRIVER={{{os.getenv('DB_DRIVER')}}};SERVER={os.getenv('DB_SERVER')};"
    f"DATABASE={os.getenv('DB_DATABASE')};UID={os.getenv('DB_USER')};"
    f"PWD={os.getenv('DB_PASSWORD')};TrustServerCertificate=yes", timeout=10)
cur = conn.cursor()

print("metadata model/dim tersimpan saat ingest:")
for r in cur.execute(
        "SELECT JSON_VALUE(metadata_json,'$.embedding_model'), "
        "JSON_VALUE(metadata_json,'$.embedding_dim'), COUNT(*) "
        "FROM rag.kb_chunks GROUP BY JSON_VALUE(metadata_json,'$.embedding_model'), "
        "JSON_VALUE(metadata_json,'$.embedding_dim')").fetchall():
    print("   ", r)
print("EMBEDDING_DIM .env:", os.getenv("EMBEDDING_DIM"),
      "| settings.embedding_dim:", settings.embedding_dim,
      "| settings.embedding_model:", settings.embedding_model)

q = "jam besuk rawat inap"
qv = embedding_service.get_query_embedding(q)
print("dim query embedding runtime:", len(qv))


def cos(a, b):
    sa = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return sa / (na * nb) if na and nb else 0.0


best = []
for docid, txt, emb in cur.execute(
        "SELECT document_id, LEFT(chunk_text,50), embedding "
        "FROM rag.kb_chunks WHERE is_active=1").fetchall():
    v = json.loads(emb)
    if len(v) == 1536:
        best.append((cos(qv, v), docid, txt))
best.sort(reverse=True)
print("TOP-3 kosinus (query runtime vs vektor DB):")
for s, d, t in best[:3]:
    print(f"   {s:.4f}  doc{d}  {t!r}")
conn.close()
