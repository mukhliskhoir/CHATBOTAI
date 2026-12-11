import hashlib
import html as html_lib
import json
import logging
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from app.core.config import settings
from app.repositories.database import db_connection
from app.services.chunking_service import TextChunk, estimate_token_count
from app.services.embedding_service import embedding_service
from app.services.ingestion_service import ingestion_service

logger = logging.getLogger(__name__)
MAX_SCRAPE_CHARS = 500_000


class WebsiteSyncError(Exception):
    pass


def _fetch_url(url: str, timeout: int = 30) -> str:
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; RSMSBot/1.0)", "Accept": "text/html"})
        with urlopen(req, timeout=timeout) as response:
            raw = response.read(MAX_SCRAPE_CHARS)
            return raw.decode("utf-8", errors="replace")
    except (URLError, OSError) as exc:
        raise WebsiteSyncError(f"Gagal mengakses {url}: {exc}") from exc


def _clean(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html_lib.unescape(value)).strip()


def _strip_html(page_html: str) -> str:
    page_html = re.sub(r"<(script|style|nav|footer)[^>]*>.*?</\1>", " ", page_html, flags=re.I | re.S)
    text = _clean(page_html)
    for marker in ("Pencarian Berita", "Arsip Berita", "Arsip"):
        pos = text.find(marker)
        if pos >= 0:
            text = text[:pos]
    return text


def _doctor_page_urls(url: str) -> list[str]:
    base = url.split("?", 1)[0].rstrip("/") + "/"
    return [base] + [f"{base}?start={start}" for start in range(5, 45, 5)]


def _parse_doctor_schedules(url: str) -> list[dict]:
    days_set = {"Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"}
    clinics = []
    fetched = 0
    for page_url in _doctor_page_urls(url):
        page_html = _fetch_url(page_url)
        start = page_html.find('<div id="listdr">')
        if start < 0:
            raise WebsiteSyncError(f"Kontainer jadwal tidak ditemukan: {page_url}")
        segment = page_html[start:]
        markers = list(re.finditer(
            r'<p\s+class="klinik-badge-medico"[^>]*>(.*?)</p>|<b\s+class="dokter-name-text"[^>]*>(.*?)</b>',
            segment, flags=re.I | re.S,
        ))
        current = None
        for index, match in enumerate(markers):
            if match.group(1) is not None:
                current = {"clinic": _clean(match.group(1)), "doctors": [], "source_url": page_url}
                clinics.append(current)
                continue
            if current is None:
                continue
            end = markers[index + 1].start() if index + 1 < len(markers) else len(segment)
            block = segment[match.end():end]
            schedule = re.search(r'<div\s+class="jadwal-horizontal-medico"[^>]*>(.*?)</div>', block, flags=re.I | re.S)
            days = [] if not schedule else [_clean(x) for x in re.findall(r"<span[^>]*>(.*?)</span>", schedule.group(1), flags=re.I | re.S)]
            current["doctors"].append({"name": _clean(match.group(2)), "days": [d for d in days if d in days_set]})
        fetched += 1

    seen = set()
    result = []
    for clinic in clinics:
        doctors = []
        for doctor in clinic["doctors"]:
            key = (clinic["clinic"].casefold(), doctor["name"].casefold(), tuple(doctor["days"]))
            if key not in seen:
                seen.add(key)
                doctors.append(doctor)
        if doctors:
            result.append({**clinic, "doctors": doctors})
    if fetched != 9 or not result:
        raise WebsiteSyncError(f"Parsing jadwal tidak lengkap: halaman={fetched}, klinik={len(result)}")
    return result


def _structured_chunks(clinics: list[dict]) -> tuple[str, list[TextChunk]]:
    texts = []
    chunks = []
    for index, clinic in enumerate(clinics):
        lines = [clinic["clinic"]]
        for doctor in clinic["doctors"]:
            schedule = ", ".join(doctor["days"]) if doctor["days"] else "Jadwal tidak tersedia"
            lines.append(f"- {doctor['name']}: {schedule}")
        text = "\n".join(lines)
        texts.append(text)
        chunks.append(TextChunk(index, text, estimate_token_count(text)))
    return "\n\n".join(texts), chunks


def _find_existing_document(source_id: int) -> tuple[int | None, str | None]:
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT TOP 1 document_id, content_hash FROM rag.kb_documents WHERE source_id=? ORDER BY document_id DESC", (source_id,))
        row = cur.fetchone()
        return (int(row[0]), row[1] or "") if row else (None, None)


def _save_structured(document_id: int, chunks: list[TextChunk], embeddings: list[list[float]], raw_text: str, content_hash: str, url: str) -> None:
    if len(chunks) != len(embeddings):
        raise WebsiteSyncError("Jumlah chunk dan embedding berbeda.")
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("DELETE FROM rag.kb_chunks WHERE document_id=?", (document_id,))
        for chunk, embedding in zip(chunks, embeddings):
            metadata = json.dumps({"type": "doctor_schedule", "clinic": chunk.text.splitlines()[0], "embedding_model": settings.embedding_model, "embedding_dim": settings.embedding_dim}, ensure_ascii=False)
            cur.execute(
                "INSERT INTO rag.kb_chunks (document_id,chunk_index,chunk_text,token_count,embedding,metadata_json,is_active,created_at) VALUES (?,?,?,?,CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(%d)),?,1,SYSUTCDATETIME())" % settings.embedding_dim,
                (document_id, chunk.chunk_index, chunk.text, chunk.token_count, json.dumps(embedding, separators=(",", ":")), metadata),
            )
        cur.execute("UPDATE rag.kb_documents SET raw_text=?,content_hash=?,source_url=?,document_status='ACTIVE',is_active=1,updated_at=SYSUTCDATETIME() WHERE document_id=?", (raw_text, content_hash, url, document_id))
        cur.execute("INSERT INTO rag.kb_ingestion_logs (document_id,ingestion_type,status,progress_percent,total_chunks,processed_chunks,started_at,completed_at,created_by,created_at) VALUES (?,'WEBSITE_SYNC','COMPLETED',100,?,?,SYSUTCDATETIME(),SYSUTCDATETIME(),'ADMIN_PORTAL',SYSUTCDATETIME())", (document_id, len(chunks), len(chunks)))


def sync_website_source(source_id: int) -> dict:
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT source_id,source_name,source_type,source_location FROM rag.kb_sources WHERE source_id=? AND is_active=1", (source_id,))
        row = cur.fetchone()
        if not row:
            raise WebsiteSyncError(f"Sumber id={source_id} tidak ditemukan atau tidak aktif.")
        source = dict(zip([column[0] for column in cur.description], row))
    if source["source_type"] != "WEBSITE" or not source["source_location"]:
        raise WebsiteSyncError("Sumber harus WEBSITE dan memiliki URL.")

    url = source["source_location"]
    existing_id, existing_hash = _find_existing_document(source_id)
    is_doctor_schedule = "daftardokterspesialis" in url.lower() or "jadwal dokter" in source["source_name"].lower()
    if is_doctor_schedule:
        clinics = _parse_doctor_schedules(url)
        raw_text, chunks = _structured_chunks(clinics)
        content_hash = hashlib.sha256(raw_text.encode()).hexdigest()
        if existing_id and existing_hash == content_hash:
            return {"source_id": source_id, "document_id": existing_id, "action": "SKIPPED", "status": "COMPLETED", "total_chunks": len(chunks), "message": "Jadwal tidak berubah."}
        embeddings = embedding_service._create_sync([chunk.text for chunk in chunks], max_sleep_s=28.0)
        if existing_id is None:
            with db_connection() as conn:
                cur = conn.cursor()
                cur.execute("INSERT INTO rag.kb_documents (category_id,source_id,title,raw_text,source_url,content_hash,document_status,is_active) OUTPUT INSERTED.document_id VALUES (1,?,?,?,?,?,'PROCESSING',1)", (source_id, source["source_name"], raw_text, url, content_hash))
                existing_id = int(cur.fetchone()[0])
        _save_structured(existing_id, chunks, embeddings, raw_text, content_hash, url)
        return {"source_id": source_id, "document_id": existing_id, "action": "UPDATED", "status": "COMPLETED", "pages": 9, "clinics": len(clinics), "total_chunks": len(chunks), "doctor_records": sum(len(c["doctors"]) for c in clinics), "message": f"{len(chunks)} chunk klinik terstruktur siap dipakai chatbot."}

    page_html = _fetch_url(url)
    text = _strip_html(page_html)
    content_hash = hashlib.sha256(text.encode()).hexdigest()
    if existing_id and existing_hash == content_hash:
        return {"source_id": source_id, "document_id": existing_id, "action": "SKIPPED", "status": "COMPLETED", "message": "Konten tidak berubah."}
    if existing_id is None:
        with db_connection() as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO rag.kb_documents (category_id,source_id,title,raw_text,source_url,content_hash,document_status,is_active) OUTPUT INSERTED.document_id VALUES (1,?,?,?,?,?,'ACTIVE',1)", (source_id, source["source_name"], text, url, content_hash))
            existing_id = int(cur.fetchone()[0])
    else:
        with db_connection() as conn:
            conn.cursor().execute("UPDATE rag.kb_documents SET raw_text=?,content_hash=?,source_url=? WHERE document_id=?", (text, content_hash, url, existing_id))
    ingestion = ingestion_service.ingest_document(existing_id, reingest=True)
    return {"source_id": source_id, "document_id": existing_id, "action": "UPDATED", "status": "COMPLETED", "ingestion": ingestion}
