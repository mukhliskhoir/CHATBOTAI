"""Read-only KB verification; HTTP probes may create normal chat audit rows.
Run with --http to probe the existing server (never starts/restarts it).
"""
import asyncio
import json
import sys
import time
import urllib.request
from unittest.mock import AsyncMock, patch
from app.repositories.database import db_connection
from app.services.keyword_search import search_kb_keyword
from app.services import hybrid_router


def main():
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT ch.chunk_id,ch.metadata_json,ch.chunk_text FROM rag.kb_chunks ch JOIN rag.kb_documents d ON d.document_id=ch.document_id JOIN rag.kb_categories c ON c.category_id=d.category_id WHERE ch.is_active=1 AND d.is_active=1 AND c.category_code='FAQ_RSMS'")
        rows = cur.fetchall()
    results = []
    for chunk_id, metadata, text in rows:
        query = json.loads(metadata)['question']
        start = time.perf_counter()
        hits = search_kb_keyword(query)
        results.append({'query': query, 'expected': chunk_id, 'actual': hits[0]['chunk_id'] if hits else None, 'ms': round((time.perf_counter()-start)*1000, 2)})
    failures = [r for r in results if r['actual'] != r['expected']]
    print(json.dumps({'db_exact_total': len(results), 'passed': len(results)-len(failures), 'failures': failures, 'max_ms': max(r['ms'] for r in results)}, ensure_ascii=True))
    remote = AsyncMock(side_effect=AssertionError('Remote forbidden'))
    probes = [('persyaratan pendaftaran BPJS', 'kartu'), ('melayani pasien BPJS', 'BPJS'), ('rawat jalan tanpa surat rujukan', 'Umum'), ('BPJS teleportasi galaksi', None), ('pendaftaran BPJS', None)]
    for query, expected in probes:
        with patch.object(hybrid_router, 'llm_available', return_value=False):
            result = asyncio.run(hybrid_router.answer_question_hybrid(query, remote))
        ok = expected.lower() in result['answer'].lower() if expected else not result['sources']
        print(json.dumps({'offline_query': query, 'passed': ok, 'status': result['retrieval_status']}, ensure_ascii=True))
        assert ok, query
    remote.assert_not_called()
    if '--http' in sys.argv:
        # Only known local matches: do not force unknown queries into paid RAG.
        for query, expected in probes[:3]:
            request = urllib.request.Request('http://localhost:8000/api/chat', data=json.dumps({'message': query}).encode(), headers={'Content-Type': 'application/json'})
            start = time.perf_counter()
            with urllib.request.urlopen(request, timeout=15) as response:
                result = json.load(response)
                ok = response.status == 200 and result['retrieval_status'] == 'KEYWORD_MATCH' and expected.lower() in result['answer'].lower()
                print(json.dumps({'http_query': query, 'passed': ok, 'status': result.get('retrieval_status'), 'ms': round((time.perf_counter()-start)*1000, 2), 'answer': result['answer']}, ensure_ascii=True))
                assert ok, query
    assert not failures, 'Exact FAQ retrieval failures'


if __name__ == '__main__':
    main()
