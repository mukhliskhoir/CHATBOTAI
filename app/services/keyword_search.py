"""Local lexical retrieval. Rank all active candidates before applying top_k."""
import json
import re
import unicodedata
from typing import Any

from app.repositories.database import db_connection

_STOPWORDS = set('apa bagaimana siapa kapan dimana berapa mengapa kenapa rsms rsud margono soekarjo prof dr info informasi tentang saya ingin tolong bisa apakah yang ada mengenai untuk dengan dari pada pasien layanan dan di ke itu saja bagi cara melakukan'.split())

# Variasi kata sehari-hari/imbuhan dipetakan ke bentuk yang dipakai di KB.
# Jaga mapping sempit: normalisasi hanya untuk sinonim yang telah diverifikasi.
_TOKEN_SYNONYMS = {
    'besuk': 'kunjung',
    'membesuk': 'kunjung',
    'jenguk': 'kunjung',
    'menjenguk': 'kunjung',
    'menengok': 'kunjung',
    'tilik': 'kunjung',
    'mengunjungi': 'kunjung',
    'kunjungan': 'kunjung',
}


def _tokens(text: str) -> set[str]:
    raw = {t for t in re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', text).casefold())
           if t not in _STOPWORDS}
    return {_TOKEN_SYNONYMS.get(t, t) for t in raw}


def _fields(row):
    text = row[0] or ''
    try:
        metadata = json.loads(row[5] or '{}')
        if not isinstance(metadata, dict):
            metadata = {}
    except (ValueError, TypeError):
        metadata = {}
    def field(label):
        match = re.search(rf'^{label}:\s*(.*)$', text, re.M | re.I)
        return match.group(1) if match else ''
    question = metadata.get('question') or field('Pertanyaan')
    topic = metadata.get('topic') or field('Topik')
    answer = re.split(r'^Jawaban:\s*', text, maxsplit=1, flags=re.M | re.I)
    return str(question), str(topic), answer[-1], metadata


def search_kb_keyword(query: str, top_k: int = 3, max_distance: float | None = None) -> list[dict[str, Any]]:
    """Question > topic > answer. max_distance is compatibility-only, not cosine.

    Scan active records: SQL LIKE cannot safely prefilter Unicode normalization
    or metadata-only terms. No length-based TOP cutoff can hide growing FAQ data.
    """
    tokens = _tokens(query)
    if not tokens or top_k <= 0:
        return []
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute('''
            SELECT ch.chunk_text, d.title AS document_title, s.source_name,
                   ch.chunk_index, LOWER(c.category_code) AS category_code,
                   ch.metadata_json, ch.chunk_id
            FROM rag.kb_chunks ch
            INNER JOIN rag.kb_documents d ON d.document_id = ch.document_id
            INNER JOIN rag.kb_categories c ON c.category_id = d.category_id
            LEFT JOIN rag.kb_sources s ON s.source_id = d.source_id
            WHERE ch.is_active = 1 AND d.is_active = 1
            ORDER BY ch.chunk_id
        ''', [])
        rows = cur.fetchall()
    scored = []
    for row in rows:
        question, topic, answer, metadata = _fields(row)
        qt, tt, at = _tokens(question), _tokens(topic), _tokens(answer)
        matches = tokens & (qt | tt | at)
        # Unsupported qualifiers must not disappear (e.g. BPJS tanpa rujukan).
        # FAQ answer-only overlap is evidence for retrieval, not safe auto-answer.
        # Keep legacy focus rule, but permit short supported synonym queries when
        # they match every query token in the FAQ question itself.
        exact_question_tokens = bool(tokens) and tokens <= qt
        short_visiting_query = tokens <= {'jam', 'kunjung'} and 'kunjung' in tokens
        focused_question = bool(qt) and len(tokens & qt) / len(qt) > 0.5
        if matches != tokens or not (focused_question or (exact_question_tokens and short_visiting_query)):
            continue
        score = sum(5 if t in qt else 2 if t in tt else 1 for t in matches)
        if question and tokens == qt:
            score += 5 * len(tokens)
        if not score:
            continue
        item = dict(zip(('chunk_text', 'document_title', 'source_name', 'chunk_index', 'category_code', 'metadata_json', 'chunk_id'), row))
        item['keyword_score'] = score
        scored.append((score, row[6], item))
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    if not scored:
        return []
    # A near tie between different answers is ambiguity, not a reason to pick
    # whichever row SQL happened to return first. Exact duplicate text is safe.
    best_score, _, best = scored[0]
    for score, _, item in scored[1:]:
        if score < best_score * 0.9:
            break
        if item['chunk_text'].strip() != best['chunk_text'].strip():
            return []
    return [item for score, _, item in scored[:top_k] if score >= best_score * 0.6]
