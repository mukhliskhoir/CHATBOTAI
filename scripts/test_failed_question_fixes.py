"""Regression tests for observed failed-question wording; no remote/API calls."""
import asyncio
import json
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import patch

sys.path.insert(0, "E:/filesharing/AI-RAG-RSMS")

from app.services import keyword_search as ks
from app.services.router_service import try_deterministic_kb_route


def faq(i, question, answer, topic="JAM_PELAYANAN"):
    text = f"Topik: {topic}\nPertanyaan: {question}\nJawaban: {answer}"
    return (text, "FAQ RSMS", "fixture", i, "faq_rsms",
            json.dumps({"type": "faq", "question": question, "topic": topic}), i)


class Cursor:
    def __init__(self, rows):
        self.rows = rows
    def execute(self, sql, params):
        self.selected = self.rows
    def fetchall(self):
        return self.selected


@contextmanager
def database(rows):
    class Connection:
        def cursor(self):
            return Cursor(rows)
    yield Connection()


class FailedQuestionFixes(unittest.TestCase):
    def test_visiting_hour_everyday_synonyms_route_to_visiting_document(self):
        samples = (
            "Informasi menengok pasien jam berapa",
            "Jam membesuk pasien di margono",
            "jam tilik pasien rawat inap",
            "kapan waktu jenguk pasien rawat inap",
        )
        for question in samples:
            with self.subTest(question=question):
                route = try_deterministic_kb_route(question)
                self.assertEqual(("JAM_PELAYANAN", "besuk"), route)

    def test_keyword_retrieval_matches_besuk_synonyms_but_not_unrelated_qualifier(self):
        rows = [faq(1, "Jam kunjung pasien rawat inap", "Jam kunjung 16.00-18.00 WIB")]
        with patch.object(ks, "db_connection", lambda: database(rows)):
            for question in ("jam besuk", "jam membesuk", "jam menengok pasien"):
                with self.subTest(question=question):
                    hits = ks.search_kb_keyword(question)
                    self.assertTrue(hits, f"sinonim perlu menemukan dokumen: {question}")
            self.assertEqual([], ks.search_kb_keyword("jam besuk tarif operasi"))

    def test_exact_question_and_unsupported_qualifier_guard_remain(self):
        rows = [faq(1, "Jam kunjung pasien rawat inap", "Jam kunjung 16.00-18.00 WIB")]
        with patch.object(ks, "db_connection", lambda: database(rows)):
            self.assertTrue(ks.search_kb_keyword("jam kunjung rawat inap"))
            self.assertEqual([], ks.search_kb_keyword("jam kunjung pasien tarif MRI"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
