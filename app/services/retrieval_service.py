import json
from typing import Any

from fastapi import HTTPException

from app.core.config import settings
from app.repositories.database import db_connection
from app.services.embedding_service import embedding_service


def _rows_to_dicts(cursor) -> list[dict[str, Any]]:
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _parse_metadata(value: Any) -> dict[str, Any] | None:
    """Ubah metadata_json menjadi dictionary bila JSON-nya valid."""
    if not value:
        return None

    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {"raw_metadata": str(value)}


def search_knowledge_base(query: str, top_k: int = 5) -> dict[str, Any]:
    """
    Exact vector search menggunakan cosine distance SQL Server 2025.

    Hanya mengambil:
    - chunk aktif;
    - dokumen aktif;
    - embedding yang tersedia.

    Nilai distance lebih kecil = lebih relevan.
    Nilai similarity = 1 - cosine_distance, hanya untuk kemudahan pembacaan.
    """
    normalized_query = query.strip()

    if len(normalized_query) < 3:
        raise HTTPException(
            status_code=422,
            detail="Pertanyaan minimal terdiri dari 3 karakter.",
        )

    safe_top_k = max(1, min(top_k, 20))

    # create_embeddings selalu memvalidasi dimensi hasil = EMBEDDING_DIM.
    query_embedding = embedding_service.create_embeddings([normalized_query])[0]

    if len(query_embedding) != settings.embedding_dim:
        raise RuntimeError(
            f"Embedding query berdimensi {len(query_embedding)}, "
            f"seharusnya {settings.embedding_dim}."
        )

    query_vector_json = json.dumps(query_embedding, separators=(",", ":"))

    # top_k telah dibatasi sebagai integer, sehingga aman digunakan dalam TOP().
    sql = f"""
        SELECT TOP {safe_top_k}
            ch.chunk_id,
            ch.document_id,
            ch.chunk_index,
            ch.chunk_text,
            ch.token_count,
            ch.metadata_json,
            d.title AS document_title,
            d.category_id,
            c.category_name,
            s.source_name,
            s.source_type,
            CAST(
                VECTOR_DISTANCE(
                    'cosine',
                    CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(1536)),
                    ch.embedding
                )
                AS FLOAT
            ) AS cosine_distance
        FROM rag.kb_chunks ch
        INNER JOIN rag.kb_documents d
            ON d.document_id = ch.document_id
        LEFT JOIN rag.kb_categories c
            ON c.category_id = d.category_id
        LEFT JOIN rag.kb_sources s
            ON s.source_id = d.source_id
        WHERE ch.is_active = 1
          AND d.is_active = 1
          AND ch.embedding IS NOT NULL
        ORDER BY
            VECTOR_DISTANCE(
                'cosine',
                CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR(1536)),
                ch.embedding
            ) ASC,
            ch.document_id ASC,
            ch.chunk_index ASC
    """

    with db_connection() as conn:
        cursor = conn.cursor()

        # Parameter vector dikirim dua kali:
        # satu untuk SELECT distance dan satu untuk ORDER BY.
        cursor.execute(
            sql,
            query_vector_json,
            query_vector_json,
        )
        rows = _rows_to_dicts(cursor)

    results: list[dict[str, Any]] = []

    for row in rows:
        distance = float(row.pop("cosine_distance"))
        metadata = _parse_metadata(row.pop("metadata_json", None))

        results.append(
            {
                **row,
                "cosine_distance": round(distance, 8),
                "similarity_score": round(1.0 - distance, 8),
                "metadata": metadata,
            }
        )

    return {
        "query": normalized_query,
        "top_k": safe_top_k,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dim,
        "result_count": len(results),
        "results": results,
    }
