"""Tahap C1: pecah 1 chunk tabel doc-21 menjadi 7 chunk per-rute + 1 chunk metodologi.
Idempoten: kalau chunk index 1..8 sudah ada, tidak duplikat. Simpan state lama utk undo."""
import asyncio, json, os, sys
os.environ["TIMEOUT_EMBEDDING_S"] = "20"
sys.path.insert(0, ".")
import pyodbc
from app.core.config import settings as s
from app.services.embedding_service import embedding_service

DOC_ID = 21
ROUTES = [
    ("II", "I",   81, 137, "Rp 8.745.251",  "Rp 10.267.882", "Rp 973.850",  "5,34 hari"),
    ("II", "VIP A", 29, 44, "Rp 8.642.990",  "Rp 8.814.555",  "Rp 702.455",  "4,34 hari"),
    ("II", "VIP B", 104, 149, "Rp 11.839.402", "Rp 11.779.480", "Rp 1.852.753", "5,37 hari"),
    ("I", "VIP A", 59, 130, "Rp 7.547.284",  "Rp 9.284.467",  "Rp 406.624",  "3,92 hari"),
    ("I", "VIP B", 186, 369, "Rp 11.110.572", "Rp 11.613.483", "Rp 1.410.731", "5,64 hari"),
    ("I", "VVIP A", 146, 341, "Rp 12.094.475", "Rp 11.723.768", "Rp 1.616.441", "5,78 hari"),
    ("I", "VVIP B", 31, 42, "Rp 19.980.785", "Rp 18.817.245", "Rp 3.062.854", "7,36 hari"),
]

ALIAS = {"I": "1", "II": "2"}

def chunk_text(f, t, pj, pk, hrs, cbg, iur, los):
    fa = f"{f} ({ALIAS.get(f, f)})" if f in ALIAS else f
    ta = f"{t} ({ALIAS.get(t, t)})" if t in ALIAS else t
    return (f"Estimasi iur naik kelas {fa} ke {ta} di RSUD Prof. Dr. Margono Soekarjo (data April-Juni 2026).\n"
            f"Rute: KELAS {fa} ke KELAS {ta}\n"
            f"Kombinasi diagnosis: {pj}\nJumlah pasien: {pk}\n"
            f"Rata-rata Biaya RS: {hrs}\nRata-rata Biaya CBG: {cbg}\n"
            f"Rata-rata Total Iur naik kelas: {iur}\nRata-rata LOS: {los}\n"
            f"Catatan: rata-rata tertimbang; ESTIMASI - BUKAN TAGIHAN FINAL.")

META_CHUNK = ("Metodologi Ringkasan Rute Kenaikan Kelas RSUD Margono: rata-rata tertimbang berdasarkan jumlah "
              "pasien pada setiap kombinasi diagnosis-rute kelas; total 636 kombinasi diagnosis-rute kelas, "
              "368 kode diagnosis, 1.212 observasi pasien; data April-Juni 2026. Estimasi bukan tagihan final.")

async def main():
    conn = pyodbc.connect(f"DRIVER={{{s.db_driver}}};SERVER={s.db_server};DATABASE={s.db_database};UID={s.db_user};PWD={s.db_password};TrustServerCertificate=yes;Connection Timeout=8", autocommit=True)
    cur = conn.cursor()
    cur.execute("SELECT chunk_id, chunk_index, chunk_text, metadata_json, is_active FROM rag.kb_chunks WHERE document_id=?", DOC_ID)
    old = cur.fetchall()
    json.dump([{'chunk_id':r[0],'chunk_index':r[1],'is_active':bool(r[4])} for r in old],
              open('backups/chunks-doc21-state.json','w'), indent=1)
    cur.execute("SELECT COUNT(*) FROM rag.kb_chunks WHERE document_id=? AND chunk_index>0", DOC_ID)
    if cur.fetchone()[0]:
        if "--force" in sys.argv:
            cur.execute("DELETE FROM rag.kb_chunks WHERE document_id=? AND chunk_index>0", DOC_ID)
            print("mode --force: chunk rute lama dihapus, rebuild.")
        else:
            print("sudah ada chunk rute — idempoten, keluar (pakai --force untuk rebuild)."); return
    texts = [chunk_text(*r) for r in ROUTES] + [META_CHUNK]
    embs = []
    for i, t in enumerate(texts):
        for attempt in range(3):
            try:
                e = await embedding_service.create_embeddings([t])
                embs.append(e[0]); break
            except Exception as ex:
                print(f"  chunk {i} attempt {attempt+1} gagal: {ex}"); await asyncio.sleep(3)
        else:
            raise SystemExit(f"embedding chunk {i} gagal permanen — DB tidak diubah sebagian? cek kb_chunks doc {DOC_ID}")
    print("embeddings ok:", len(embs))
    meta_tpl = {"embedding_model": s.embedding_model, "embedding_dim": s.embedding_dim}
    for idx, (txt, emb, r) in enumerate(zip(texts, embs, ROUTES + [None]), start=1):
        meta = dict(meta_tpl); meta["chunk_token_count"] = len(txt)//4
        meta["type"] = "tarif_naik_kelas"
        if r: meta["route"] = f"{r[0]}->{r[1]}"
        cur.execute(f"""INSERT INTO rag.kb_chunks (document_id, chunk_index, chunk_text, token_count, embedding, metadata_json, is_active, created_at)
            VALUES (?, ?, ?, ?, CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR({s.embedding_dim})), ?, 1, SYSUTCDATETIME())""",
            (DOC_ID, idx, txt, meta["chunk_token_count"], json.dumps(emb, separators=(",",":")), json.dumps(meta, separators=(",",":"))))
    cur.execute("UPDATE rag.kb_chunks SET is_active=0 WHERE document_id=? AND chunk_index=0", DOC_ID)
    print("C1 selesai: 8 chunk rute+meta aktif, chunk mentah idx0 dinonaktif.")

asyncio.run(main())
