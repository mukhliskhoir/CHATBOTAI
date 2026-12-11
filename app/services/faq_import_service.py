import hashlib
import io
import json
import re
from typing import Any

from openpyxl import Workbook, load_workbook

from app.core.config import settings
from app.repositories.database import db_connection
from app.services.chunking_service import TextChunk, estimate_token_count
from app.services.embedding_service import embedding_service

REQUIRED_HEADERS = ("TOPIK", "NO", "TANYA", "JAWAB")
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 5000


class FaqImportError(Exception):
    pass


def _clean(value: Any) -> str:
    text = "" if value is None else str(value)
    return re.sub(r"\s+", " ", text).strip().strip("|").strip()


def parse_faq_workbook(content: bytes) -> dict[str, Any]:
    if not content or len(content) > MAX_FILE_BYTES:
        raise FaqImportError("File Excel kosong atau melebihi 10 MB.")
    try:
        # Mode normal diperlukan untuk memvalidasi merged cells. Ukuran file sudah
        # dibatasi 10 MB dan jumlah data dibatasi 5.000 baris.
        workbook = load_workbook(io.BytesIO(content), read_only=False, data_only=True)
    except Exception as exc:
        raise FaqImportError(f"File Excel tidak dapat dibaca: {exc}") from exc
    sheet = workbook.active
    if sheet.merged_cells.ranges:
        raise FaqImportError("Merged cells tidak diperbolehkan. Isi TOPIK pada setiap baris.")
    headers = tuple(_clean(cell.value).upper() for cell in next(sheet.iter_rows(min_row=1, max_row=1)))
    if headers[:4] != REQUIRED_HEADERS:
        raise FaqImportError("Header baris pertama harus persis: TOPIK, NO, TANYA, JAWAB.")

    rows, errors, seen = [], [], set()
    for excel_row, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if excel_row > MAX_ROWS + 1:
            errors.append({"row": excel_row, "error": f"Maksimal {MAX_ROWS} baris data."})
            break
        topic, number, question, answer = (_clean(v) for v in values[:4])
        if not any((topic, number, question, answer)):
            continue
        missing = [name for name, value in zip(REQUIRED_HEADERS, (topic, number, question, answer)) if not value]
        if missing:
            errors.append({"row": excel_row, "error": "Kolom kosong: " + ", ".join(missing)})
            continue
        key_source = f"{topic.casefold()}|{question.casefold()}"
        faq_key = hashlib.sha256(key_source.encode("utf-8")).hexdigest()
        if faq_key in seen:
            errors.append({"row": excel_row, "error": "Duplikat TOPIK + TANYA."})
            continue
        seen.add(faq_key)
        rows.append({"row": excel_row, "topic": topic, "number": number, "question": question, "answer": answer, "faq_key": faq_key})
    workbook.close()
    return {"sheet": sheet.title, "rows": rows, "errors": errors, "total_valid": len(rows), "total_errors": len(errors)}


def _to_chunks(rows: list[dict[str, Any]]) -> tuple[str, list[TextChunk], list[dict[str, Any]]]:
    chunks, metadata, raw_parts = [], [], []
    for index, row in enumerate(rows):
        text = f"Topik: {row['topic']}\nNomor FAQ: {row['number']}\nPertanyaan: {row['question']}\nJawaban: {row['answer']}"
        chunks.append(TextChunk(index, text, estimate_token_count(text)))
        metadata.append({"type": "faq", "topic": row["topic"], "faq_no": row["number"], "question": row["question"], "faq_key": row["faq_key"], "embedding_model": settings.embedding_model, "embedding_dim": settings.embedding_dim})
        raw_parts.append(text)
    return "\n\n".join(raw_parts), chunks, metadata


def _ensure_faq_category() -> int:
    """Ambil, aktifkan kembali, atau buat kategori tunggal FAQ RSMS."""
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT TOP 1 category_id, is_active FROM rag.kb_categories WHERE category_code='FAQ_RSMS' OR category_name='FAQ RSMS' ORDER BY category_id"
        )
        row = cur.fetchone()
        if row:
            category_id = int(row[0])
            if not row[1]:
                cur.execute(
                    "UPDATE rag.kb_categories SET is_active=1, updated_at=SYSUTCDATETIME() WHERE category_id=?",
                    (category_id,),
                )
            return category_id
        cur.execute(
            """
            INSERT INTO rag.kb_categories
                (category_name, category_code, description, sort_order, is_active)
            OUTPUT INSERTED.category_id
            VALUES ('FAQ RSMS', 'FAQ_RSMS',
                    'Frequently Asked Questions RSUD Prof. Dr. Margono Soekarjo',
                    95, 1)
            """
        )
        return int(cur.fetchone()[0])


def import_faq_workbook(content: bytes, filename: str, title: str) -> dict[str, Any]:
    parsed = parse_faq_workbook(content)
    if parsed["errors"]:
        raise FaqImportError(f"Import dibatalkan: terdapat {parsed['total_errors']} baris tidak valid. Perbaiki melalui Preview.")
    if not parsed["rows"]:
        raise FaqImportError("Tidak ada baris FAQ valid untuk diimpor.")
    category_id = _ensure_faq_category()
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT TOP 1 source_id FROM rag.kb_sources WHERE source_type='MANUAL' AND is_active=1 ORDER BY source_id")
        source = cur.fetchone()
        if not source:
            raise FaqImportError("Sumber MANUAL aktif tidak ditemukan.")
        source_id = int(source[0])

    raw_text, chunks, metadata = _to_chunks(parsed["rows"])
    content_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    embeddings = embedding_service._create_sync([chunk.text for chunk in chunks], max_sleep_s=28.0)
    if len(embeddings) != len(chunks):
        raise FaqImportError("Jumlah embedding tidak sesuai jumlah FAQ.")

    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT TOP 1 document_id,content_hash FROM rag.kb_documents WHERE category_id=? AND title=? ORDER BY document_id DESC", (category_id, title.strip()))
        existing = cur.fetchone()
        if existing and (existing[1] or "") == content_hash:
            return {"document_id": int(existing[0]), "action": "SKIPPED", "status": "COMPLETED", "total_chunks": len(chunks), "message": "FAQ tidak berubah; import dilewati."}
        if existing:
            document_id = int(existing[0])
            cur.execute("DELETE FROM rag.kb_chunks WHERE document_id=?", (document_id,))
        else:
            cur.execute("INSERT INTO rag.kb_documents (category_id,source_id,title,raw_text,source_url,content_hash,document_status,is_active) OUTPUT INSERTED.document_id VALUES (?,?,?,?,?,?,'ACTIVE',1)", (category_id, source_id, title.strip(), raw_text, filename, content_hash))
            document_id = int(cur.fetchone()[0])
        for chunk, embedding, meta in zip(chunks, embeddings, metadata):
            cur.execute("INSERT INTO rag.kb_chunks (document_id,chunk_index,chunk_text,token_count,embedding,metadata_json,is_active,created_at) VALUES (?,?,?,?,CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(%d)),?,1,SYSUTCDATETIME())" % settings.embedding_dim, (document_id, chunk.chunk_index, chunk.text, chunk.token_count, json.dumps(embedding, separators=(",", ":")), json.dumps(meta, ensure_ascii=False)))
        cur.execute("UPDATE rag.kb_documents SET category_id=?,source_id=?,raw_text=?,source_url=?,content_hash=?,document_status='ACTIVE',is_active=1,updated_at=SYSUTCDATETIME() WHERE document_id=?", (category_id, source_id, raw_text, filename, content_hash, document_id))
        cur.execute("INSERT INTO rag.kb_ingestion_logs (document_id,ingestion_type,status,progress_percent,total_chunks,processed_chunks,started_at,completed_at,created_by,created_at) VALUES (?,'FAQ_EXCEL','COMPLETED',100,?,?,SYSUTCDATETIME(),SYSUTCDATETIME(),'ADMIN_PORTAL',SYSUTCDATETIME())", (document_id, len(chunks), len(chunks)))
    return {"document_id": document_id, "action": "UPDATED" if existing else "CREATED", "status": "COMPLETED", "total_chunks": len(chunks), "topics": len({r['topic'] for r in parsed['rows']}), "message": f"{len(chunks)} FAQ berhasil disinkronkan ke Knowledge Base."}


def create_template() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "FAQ"
    sheet.append(REQUIRED_HEADERS)
    sheet.append(["PENDAFTARAN RAWAT JALAN", 1, "Apakah RSMS melayani pasien BPJS?", "RSMS melayani pasien dengan jaminan BPJS sesuai ketentuan yang berlaku."])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:D2"
    for cell in sheet[1]:
        cell.font = cell.font.copy(bold=True)
    sheet.column_dimensions["A"].width = 32
    sheet.column_dimensions["B"].width = 10
    sheet.column_dimensions["C"].width = 55
    sheet.column_dimensions["D"].width = 75
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
