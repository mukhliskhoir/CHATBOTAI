import asyncio
import unittest
from unittest.mock import patch

from app.services import rag_service


class RagPipelineTests(unittest.TestCase):
    def test_filter_relevant_results_limits_and_drops_score_outliers(self):
        results = [
            {"chunk_id": 1, "document_id": 1, "cosine_distance": 0.10},
            {"chunk_id": 2, "document_id": 2, "cosine_distance": 0.14},
            {"chunk_id": 3, "document_id": 3, "cosine_distance": 0.17},
            {"chunk_id": 4, "document_id": 4, "cosine_distance": 0.19},
            {"chunk_id": 5, "document_id": 5, "cosine_distance": 0.31},
        ]

        filtered = rag_service.filter_relevant_results(
            results,
            max_distance=0.35,
        )

        self.assertEqual([item["chunk_id"] for item in filtered], [1, 2, 3, 4, 5])

    @patch("app.services.rag_service.chat_service.generate_answer", return_value="Jawaban KB")
    @patch("app.services.rag_service.search_knowledge_base")
    @patch("app.services.rag_service.embedding_service.get_query_embedding")
    @patch("app.services.rag_service.classify_intent", return_value="KNOWLEDGE_BASE")
    def test_answer_question_classifies_intent_once(
        self, classify, get_query_embedding, search, generate
    ):
        get_query_embedding.return_value = [0.0] * rag_service.settings.embedding_dim
        search.return_value = {
            "results": [
                {
                    "document_id": 1,
                    "document_title": "Jam Besuk",
                    "chunk_id": 10,
                    "chunk_index": 0,
                    "chunk_text": "Jam besuk pukul 16.00 sampai 18.00 WIB.",
                    "category_name": "Layanan",
                    "source_name": "KB",
                    "cosine_distance": 0.10,
                    "similarity_score": 0.90,
                }
            ]
        }

        result = asyncio.run(rag_service.answer_question("apakah ada layanan canggung?"))

        self.assertEqual(result["answer"], "Jawaban KB")
        self.assertEqual(classify.call_count, 1)
        self.assertEqual(len(result["sources"]), 1)


if __name__ == "__main__":
    unittest.main()
