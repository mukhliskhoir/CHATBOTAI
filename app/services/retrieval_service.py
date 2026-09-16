import json
from typing import Any
from fastapi import HTTPException

from app.core.config import settings
from app.repositories.database import db_connection


def _rows_to_dicts(cursor) -> list[dict[str, Any]]:
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _parse_metadata(value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return {"raw_metadata": str(value)}


def search_knowledge_base(
    query: str,
    top_k: int = 5,
    query_embedding: list[float] | None = None,
) -> dict[str, Any]:
    if not query.strip():
        raise HTTPException(
            status_code=422, detail="Query pencarian tidak boleh kosong."
        )

    safe_top_k = max(1, min(top_k, 20))

    if query_embedding is None:
        from app.services.embedding_service import embedding_service

        query_embedding = embedding_service.create_embeddings([query])[0]

    query_vector_json = json.dumps(query_embedding, separators=(",", ":"))
    dim = settings.embedding_dim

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
                    CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR({dim})),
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
                CAST(CAST(? AS NVARCHAR(MAX)) AS VECTOR({dim})),
                ch.embedding
            ) ASC,
            ch.document_id ASC,
            ch.chunk_index ASC
    """

    with db_connection() as conn:
        cursor = conn.cursor()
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
        "query": query,
        "top_k": safe_top_k,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dim,
        "result_count": len(results),
        "results": results,
    }