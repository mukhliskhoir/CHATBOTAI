"""Audit read-only: cari chunk aktif yang dimulai di tengah kata.

Mencocokkan awalan setiap chunk (selain chunk 0) ke raw_text yang sudah
dinormalisasi whitespace. Kandidat hanya dilaporkan bila karakter sebelum
posisi chunk dan karakter pertama chunk sama-sama alfanumerik.
Tidak mengubah database dan tidak me-reingest dokumen.
"""
import re

from app.repositories.database import db_connection


def _normalize(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def audit() -> tuple[int, list[tuple[int, int, str]], list[tuple[int, int, str]]]:
    candidates: list[tuple[int, int, str]] = []
    unresolved: list[tuple[int, int, str]] = []

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT d.document_id, d.raw_text, ch.chunk_index, ch.chunk_text
            FROM rag.kb_documents d
            INNER JOIN rag.kb_chunks ch ON ch.document_id = d.document_id
            WHERE d.is_active = 1 AND ch.is_active = 1
            ORDER BY d.document_id, ch.chunk_index
            """
        )
        rows = cursor.fetchall()

    for document_id, raw_text, chunk_index, chunk_text in rows:
        if chunk_index == 0:
            continue

        raw = _normalize(raw_text)
        chunk = _normalize(chunk_text)
        probe = chunk[: min(100, len(chunk))]
        position = raw.find(probe)
        if position < 0:
            unresolved.append((document_id, chunk_index, probe[:40]))
            continue

        previous = raw[position - 1] if position else " "
        first = chunk[0] if chunk else " "
        if previous.isalnum() and first.isalnum():
            candidates.append((document_id, chunk_index, chunk[:40]))

    return len(rows), candidates, unresolved


if __name__ == "__main__":
    total, candidates, unresolved = audit()
    print(f"Total chunk aktif: {total}")
    print(f"Kandidat mid-word: {len(candidates)}")
    for item in candidates:
        print("MIDWORD", item)
    print(f"Tidak dapat dicocokkan ke raw_text: {len(unresolved)}")
    for item in unresolved:
        print("UNRESOLVED", item)
