"""Deterministic keyword regressions; no DB or remote service required."""
import asyncio
import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch, AsyncMock
from app.services import keyword_search as ks
from app.services import hybrid_router as hybrid


def faq(i, question, answer, topic='PENDAFTARAN'):
    return (f'Topik: {topic}\nPertanyaan: {question}\nJawaban: {answer}',
            'FAQ RSMS', 'fixture', i, 'faq_rsms',
            json.dumps({'type': 'faq', 'question': question, 'topic': topic}), i)


class Cursor:
    def __init__(self, rows):
        self.rows = rows
    def execute(self, sql, params):
        # Reproduce the old database's pre-score truncation, not its ranking.
        self.selected = sorted(self.rows, key=lambda r: len(r[0]))[:params[0]] if 'TOP (?)' in sql else self.rows
    def fetchall(self):
        return self.selected


@contextmanager
def database(rows):
    class Connection:
        def cursor(self):
            return Cursor(rows)
    yield Connection()


class KeywordTests(unittest.TestCase):
    def search(self, query, rows, **kwargs):
        with patch.object(ks, 'db_connection', lambda: database(rows)):
            return ks.search_kb_keyword(query, **kwargs)

    def test_question_beats_answer_and_growth(self):
        target = faq(999, 'Apa persyaratan pendaftaran BPJS?', 'Bawa KTP dan rujukan. ' * 40)
        distractors = [faq(i, 'Bagaimana lokasi loket?', 'persyaratan pendaftaran BPJS') for i in range(250)]
        for rows in ([*distractors, target], [target, *reversed(distractors)]):
            self.assertEqual(999, self.search('persyaratan pendaftaran BPJS', rows)[0]['chunk_index'])

    def test_unknown_partial_and_ambiguous_rejected(self):
        rows = [faq(1, 'persyaratan pendaftaran BPJS', 'KTP'),
                faq(2, 'prosedur pendaftaran BPJS', 'Loket')]
        for query in ('pendaftaran BPJS', 'BPJS', 'BPJS teleportasi galaksi', 'BPJS persyaratan teleportasi', 'xyz'):
            with self.subTest(query=query):
                self.assertEqual([], self.search(query, rows))

    def test_broad_topic_is_not_a_specific_question(self):
        rows = [faq(1, 'persyaratan pendaftaran BPJS JKN', 'Kartu')]
        self.assertEqual([], self.search('pendaftaran BPJS', rows))

    def test_bpjs_distinctions(self):
        rows = [faq(1, 'Apakah melayani BPJS?', 'Bisa dengan rujukan'),
                faq(2, 'persyaratan pendaftaran BPJS JKN', 'Bawa kartu'),
                faq(3, 'rawat jalan tanpa surat rujukan', 'Pasien umum')]
        for query, expected in [('melayani BPJS', 1), ('persyaratan pendaftaran BPJS', 2), ('rawat jalan tanpa surat rujukan', 3)]:
            self.assertEqual(expected, self.search(query, rows)[0]['chunk_index'])
        self.assertEqual([], self.search('BPJS tanpa rujukan', rows))

    def test_tokens_metadata_and_query_repetition(self):
        self.assertEqual([], self.search('tarif', [faq(1, 'tarifikasi', 'dokumen')]))
        rows = [faq(1, 'pembayaran non tunai', 'Kartu'), faq(2, 'jam buka', 'Pagi', 'TELEKONSULTASI')]
        self.assertEqual(1, self.search('PEMBAYARAN NON-TUNAI', rows)[0]['chunk_index'])
        self.assertEqual(self.search('pembayaran non tunai', rows), self.search('pembayaran pembayaran non tunai', rows))
        metadata_only = ('Pertanyaan: Bagaimana akses?\nJawaban: Portal', 'FAQ RSMS', 'fixture', 3, 'faq_rsms', json.dumps({'type': 'faq', 'topic': 'TELEKONSULTASI'}), 3)
        self.assertEqual(3, self.search('telekonsultasi akses', [metadata_only])[0]['chunk_index'])

    def test_conflicting_exact_questions_rejected(self):
        self.assertEqual([], self.search('persyaratan BPJS', [faq(1, 'persyaratan BPJS', 'KTP'), faq(2, 'persyaratan BPJS', 'Tidak perlu KTP')]))

    def test_offline_http_rejection_forbids_bound_remote(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.routers import chat
        remote = AsyncMock(side_effect=AssertionError('Remote forbidden'))
        rows = [faq(1, 'persyaratan pendaftaran BPJS', 'KTP'), faq(2, 'prosedur pendaftaran BPJS', 'Loket')]
        with patch.object(ks, 'db_connection', lambda: database(rows)), patch.object(hybrid, 'llm_available', return_value=False), patch.object(chat, '_rag_answer', remote), patch.object(chat, 'write_chat_audit'), patch.object(chat.rate_limiter, 'check'):
            with TestClient(app) as client:
                for query in ('pendaftaran BPJS', 'BPJS teleportasi galaksi'):
                    response = client.post('/api/chat', json={'message': query})
                    self.assertEqual(200, response.status_code)
                    self.assertEqual('OFFLINE_FALLBACK', response.json()['retrieval_status'])
                    self.assertEqual([], response.json()['sources'])
        remote.assert_not_called()

    def test_hybrid_preserves_rank_without_remote(self):
        hits = [{'chunk_text': 'Topik: Administrasi\nPertanyaan: persyaratan BPJS\nJawaban: Benar', 'document_title': 'FAQ RSMS'},
                {'chunk_text': 'persyaratan BPJS\nJawaban: Salah', 'document_title': 'FAQ RSMS'}]
        remote = AsyncMock(side_effect=AssertionError('Remote forbidden'))
        with patch.object(hybrid, 'try_deterministic_kb_route', return_value=None), patch.object(hybrid, 'search_kb_keyword', return_value=hits):
            result = asyncio.run(hybrid.answer_question_hybrid('persyaratan BPJS', remote))
        self.assertEqual('Benar', result['answer'])
        remote.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
