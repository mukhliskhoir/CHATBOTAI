"""
Re-chunk dokumen #27 (TARIF TINDAKAN MEDIK) berdasarkan kelompok logis.

Masalah: chunking otomatis (1600 char + 250 overlap) memotong di tengah
entri tarif, menghasilkan chunk yang dimulai dengan angka tanpa konteks
("2.250.000") dan duplikasi antar chunk.

Solusi: sisipkan pemisah paragraf (\n\n) di batas kelompok agar chunk_text
memotong di batas yang benar. Lalu re-ingest lewat ingestion_service.

Kelompok:
  1. Header + Operatif Anestesi Lokal (Sederhana A-E, Kecil A-D, Sedang A-E)
  2. Operatif Anestesi Umum (Kecil A-C, Sedang A-B, Besar A-D, Khusus A-K)
  3. Non Operatif (Sederhana A-J, CRRT)
  4. Invasive (Kecil A-C, Sedang A-C, Besar A-C, Khusus A-E)
  5. Catatan + Sumber

Pendekatan: bagi raw_text manual jadi 5 chunk, bypass chunking_service,
embed langsung, simpan ke DB. Nonaktifkan chunk lama.
"""
import json
import sys
import time

import pyodbc

from app.core.config import settings
from app.services.embedding_service import embedding_service
from app.services.text_normalizer import normalize_text
from app.services.chunking_service import estimate_token_count


def _conn():
    return pyodbc.connect(
        f"DRIVER={{{settings.db_driver}}};"
        f"SERVER={settings.db_server};"
        f"DATABASE={settings.db_database};"
        f"UID={settings.db_user};"
        f"PWD={settings.db_password};"
        f"TrustServerCertificate={settings.db_trust_server_certificate};"
    )


def build_logical_chunks(raw_text: str) -> list[dict]:
    """Bagi raw_text doc #27 jadi 5 chunk berdasarkan kelompok logis.

    Setiap chunk utuh — tidak terpotong di tengah entri tarif.
    """
    lines = raw_text.split("\n")

    # Identifikasi batas kelompok berdasarkan kata kunci di baris
    # (bukan berdasarkan jumlah karakter).
    sections = []
    current_lines = []
    current_label = "HEADER"

    def flush():
        if current_lines:
            text = "\n".join(current_lines).strip()
            if text:
                sections.append({
                    "label": current_label,
                    "text": text,
                })

    for line in lines:
        stripped = line.strip()

        # Batas kelompok: baris yang persis berisi nama kelompok
        if stripped == "Tindakan Medik Operatif - dengan Anestesi Lokal":
            flush()
            current_lines = [line]
            current_label = "OPERATIF_LOKAL"
        elif stripped == "Tindakan Medik Operatif - dengan Anestesi Umum":
            flush()
            current_lines = [line]
            current_label = "OPERATIF_UMUM"
        elif stripped == "Tindakan Medik Non Operatif":
            flush()
            current_lines = [line]
            current_label = "NON_OPERATIF"
        elif stripped == "Tindakan Invasive":
            flush()
            current_lines = [line]
            current_label = "INVASIVE"
        elif stripped == "Catatan":
            flush()
            current_lines = [line]
            current_label = "CATATAN"
        elif stripped.startswith("Tarif RSUD") and "Hal. 2" in stripped:
            # Halaman 2 — lanjutan Operatif Umum (Khusus E-K)
            # Jangan potong di sini; biarkan mengalir ke chunk Operatif Umum
            current_lines.append(line)
        elif stripped.startswith("Tarif RSUD") and "Hal. 3" in stripped:
            # Halaman 3 — lanjutan Invasive (Khusus D-E)
            current_lines.append(line)
        else:
            current_lines.append(line)

    flush()

    # Gabungkan HEADER ke OPERATIF_LOKAL (header terlalu pendek sendiri)
    if len(sections) >= 2 and sections[0]["label"] == "HEADER":
        sections[1]["text"] = sections[0]["text"] + "\n" + sections[1]["text"]
        sections.pop(0)

    # Gabungkan CATATAN ke chunk terakhir sebelumnya jika terlalu pendek
    # (catatan penting untuk konteks — tetap chunk sendiri jika cukup panjang)

    return sections


def main():
    print("=" * 70)
    print("RE-CHUNK DOC #27: TARIF TINDAKAN MEDIK")
    print("=" * 70)

    # 1. Ambil raw_text
    with _conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT document_id, title, raw_text FROM rag.kb_documents WHERE document_id = 27")
        row = cur.fetchone()
        if not row:
            print("ERROR: dokumen #27 tidak ditemukan!")
            sys.exit(1)
        doc_id, title, raw_text = row.document_id, row.title, row.raw_text

    print(f"Dokumen: #{doc_id} | {title}")
    print(f"raw_text: {len(raw_text)} chars")

    # 2. Backup chunk lama
    with _conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT chunk_id, chunk_index, LEN(chunk_text) as text_len, token_count
            FROM rag.kb_chunks WHERE document_id = 27 AND is_active = 1
            ORDER BY chunk_index
        """)
        old_chunks = cur.fetchall()
    print(f"\nChunk LAMA: {len(old_chunks)} chunk aktif")
    for r in old_chunks:
        print(f"  chunk_id={r.chunk_id} idx={r.chunk_index} len={r.text_len} tokens={r.token_count}")

    # 3. Bangun chunk baru
    sections = build_logical_chunks(raw_text)
    print(f"\nChunk BARU: {len(sections)} chunk logis")
    for s in sections:
        tc = estimate_token_count(s["text"])
        print(f"  {s['label']}: {len(s['text'])} chars, ~{tc} tokens")
        # Preview 100 char
        preview = s["text"][:100].replace("\n", " | ")
        print(f"    -> {preview}...")

    # 4. Normalisasi teks setiap chunk
    new_chunks = []
    for i, s in enumerate(sections):
        normalized = normalize_text(s["text"])
        new_chunks.append({
            "chunk_index": i,
            "text": normalized,
            "token_count": estimate_token_count(normalized),
            "label": s["label"],
        })
        print(f"  Chunk {i} ({s['label']}): normalized {len(normalized)} chars, {new_chunks[-1]['token_count']} tokens")

    # 5. Embed
    print(f"\nEmbedding {len(new_chunks)} chunk...")
    try:
        embeddings = embedding_service._create_sync(
            [c["text"] for c in new_chunks],
            max_sleep_s=28.0,
        )
    except Exception as exc:
        print(f"ERROR embedding: {exc}")
        sys.exit(1)

    if len(embeddings) != len(new_chunks):
        print(f"ERROR: jumlah embedding ({len(embeddings)}) != jumlah chunk ({len(new_chunks)})")
        sys.exit(1)

    print(f"Embedding OK: {len(embeddings)} vektor, dim={len(embeddings[0])}")

    # 6. Simpan ke DB: nonaktifkan chunk lama, insert chunk baru
    with _conn() as conn:
        cur = conn.cursor()

        # Nonaktifkan chunk lama (soft delete — jangan hapus, untuk safety)
        cur.execute("UPDATE rag.kb_chunks SET is_active = 0 WHERE document_id = 27")
        old_deactivated = cur.rowcount
        print(f"\nChunk lama dinonaktifkan: {old_deactivated} baris")

        # Insert chunk baru
        metadata_template = {
            "embedding_model": settings.embedding_model,
            "embedding_dim": settings.embedding_dim,
        }
        saved = 0
        for chunk, embedding in zip(new_chunks, embeddings):
            meta = dict(metadata_template)
            meta["chunk_token_count"] = chunk["token_count"]
            meta["chunk_label"] = chunk["label"]
            meta_json = json.dumps(meta, separators=(",", ":"))
            embedding_json = json.dumps(embedding, separators=(",", ":"))
            cur.execute(
                """
                INSERT INTO rag.kb_chunks
                    (document_id, chunk_index, chunk_text, token_count,
                     embedding, metadata_json, is_active, created_at)
                VALUES (?, ?, ?, ?, CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(%d)), ?, 1, SYSUTCDATETIME())
                """ % settings.embedding_dim,
                (
                    doc_id,
                    chunk["chunk_index"],
                    chunk["text"],
                    chunk["token_count"],
                    embedding_json,
                    meta_json,
                ),
            )
            saved += 1
        conn.commit()
        print(f"Chunk baru disimpan: {saved} chunk")

    # 7. Verifikasi
    with _conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            SELECT chunk_id, chunk_index, LEN(chunk_text) as text_len, token_count, is_active
            FROM rag.kb_chunks WHERE document_id = 27
            ORDER BY chunk_index, is_active DESC
        """)
        rows = cur.fetchall()
    print(f"\nVERIFIKASI DB:")
    for r in rows:
        print(f"  chunk_id={r.chunk_id} idx={r.chunk_index} len={r.text_len} tokens={r.token_count} active={r.is_active}")

    active = [r for r in rows if r.is_active]
    inactive = [r for r in rows if not r.is_active]
    print(f"\nAktif: {len(active)} | Nonaktif: {len(inactive)}")

    print("\nSELESAI.")


if __name__ == "__main__":
    main()