"""Read-only: cakupan KB di AI_RAG_RSMS — tabel dengan schema, dokumen & chunk per kategori."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pyodbc
from app.core.config import settings

conn = pyodbc.connect(
    f"DRIVER={{{settings.db_driver}}};SERVER={settings.db_server};DATABASE={settings.db_database};"
    f"UID={settings.db_user};PWD={settings.db_password};TrustServerCertificate=yes;",
    timeout=15,
)
cur = conn.cursor()

print("=== TABEL (schema.name) + jumlah baris ===")
cur.execute("""
    SELECT TABLE_SCHEMA + '.' + TABLE_NAME AS t FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_TYPE='BASE TABLE' ORDER BY 1
""")
tables = [r[0] for r in cur.fetchall()]
for t in tables:
    cur.execute(f"SELECT COUNT(*) FROM [{t.replace('.', '].[')}]")
    print(f"  {cur.fetchone()[0]:>6}  {t}")

def q(sql, args=None):
    cur.execute(sql, *(args or []))
    cols = [d[0] for d in cur.description]
    rows = cur.fetchall()
    print("\n| " + " | ".join(cols) + " |")
    for r in rows:
        print("| " + " | ".join(str(v)[:70] for v in r) + " |")
    return rows

print("\n=== kolom kb_sources ===")
q("SELECT TOP 3 * FROM app.kb_sources")

print("\n=== isi kb_sources (cakupan topik) ===")
q("""SELECT category_code, category_name, COUNT(*) AS n
     FROM app.kb_sources GROUP BY category_code, category_name ORDER BY category_code""")

print("\n=== dokumen kb_documents ===")
try:
    q("""SELECT d.id, d.category_code, d.title,
                (SELECT COUNT(*) FROM app.kb_chunks c WHERE c.document_id = d.id) AS chunks
         FROM app.kb_documents d ORDER BY d.category_code, d.id""")
except Exception as e:
    print("  kb_documents err:", e)

conn.close()
