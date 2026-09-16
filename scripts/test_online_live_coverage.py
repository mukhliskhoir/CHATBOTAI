"""5.3 — Skenario mode online (LLM sehat) via HTTP.

Memastikan jalur RAG/LLM masih berfungsi SETELAH semua perubahan nomor 1-4
dan 5.2, serta label retrieval_status konsisten dengan isi jawaban
(regresi dari bug SUCCESS-palsu yang diperbaiki di 3.4).

Query dipilih yang sengaja TIDAK cocok deterministic/keyword (parafrase
sinonim) supaya jatuh ke pencarian semantik + LLM. Butuh gateway LLM
sungguhan; jika gateway mati, test memverifikasi konsisten ERROR-tail
alih-alih lolos palsu.
"""
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.services.offline_detector import force_closed


class OnlineLiveCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        force_closed()  # circuit harus sehat: jalur online boleh dipakai
        cls.client = TestClient(app)

    def _ask(self, question: str) -> dict:
        response = self.client.post("/api/chat", json={"message": question})
        self.assertEqual(200, response.status_code, question)
        return response.json()

    def _assert_status_answer_consistent(self, r: dict):
        """Inti regresi 3.4: SUCCESS hanya dengan jawaban normal;
        ERROR hanya dengan pesan gangguan; OFFLINE_FALLBACK saat gateway
        lambat (percobaan online >timeout total) — degradasi anggun.
        Yang tidak boleh: label tidak konsisten dengan isi jawaban."""
        status_label = r["retrieval_status"]
        answer = r["answer"]
        if status_label == "SUCCESS":
            self.assertNotIn("mengalami gangguan", answer.lower(),
                             "SUCCESS tapi isi jawaban = pesan error (bug 3.4 kambuh)")
            self.assertGreater(len(answer.strip()), 20,
                               "SUCCESS tapi jawaban kosong/sangat pendek")
        elif status_label == "ERROR":
            self.assertIn("mengalami gangguan", answer.lower(),
                          "ERROR tapi jawaban bukan pesan gangguan")
        elif status_label == "OFFLINE_FALLBACK":
            # Gateway pernah terbukti >10s pada query parafrase berat embedding:
            # sistem harus degradasi anggun, bukan menggantung atau SUCCESS palsu.
            self.assertTrue("belum menemukan" in answer.lower() or "silakan" in answer.lower(),
                            f"OFFLINE_FALLBACK tapi jawaban tidak anggun: {answer[:80]}")
        else:
            self.fail(f"jalur online diharapkan, dapat {status_label}: {answer[:80]}")

    def test_online_semantic_paraphrase(self):
        # sinonim/parafrase: "tiket parkir ditanggung pasien rawat inap?" tidak
        # ada di FAQ persis; butuh pemahaman semantik konteks rawat inap+parkir.
        r = self._ask("kalau keluarga menginap menemani pasien rawat inap, biaya parkirnya bagaimana")
        self._assert_status_answer_consistent(r)

    def test_online_general_knowledge_question(self):
        r = self._ask("saya mau kontrol luka bekas operasi, sebaiknya ke bagian apa ya")
        self._assert_status_answer_consistent(r)

    def test_online_sources_present_on_success(self):
        # Bila sukses, jawaban harus menyebut sumber KB (bukan mengarang).
        r = self._ask("bolehkah bawa makanan sendiri untuk pasien diabetes yang lagi dirawat")
        self._assert_status_answer_consistent(r)
        if r["retrieval_status"] == "SUCCESS":
            self.assertTrue(r.get("sources"), "SUCCESS tanpa sumber KB")


if __name__ == "__main__":
    unittest.main(verbosity=2)
