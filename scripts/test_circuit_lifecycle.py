"""5.4 — Siklus transisi mode (circuit breaker lifecycle).

Memvalidasi siklus hidup penuh, bukan potongan kondisi:
  online -> gagal 2x -> offline -> cooldown habis -> probe online ->
  sukses -> tertutup permanen; dan aturan threshold/selingan-success.

Query sengaja dibuat tak dikenal agar pipeline jatuh ke Layer 3 (LLM).
COOLDOWN_S dikecilkan sementara supaya test cepat (bukan menunggu 60 dtk).
"""
import asyncio
import time
import unittest

from app.services import offline_detector
from app.services.hybrid_router import answer_question_hybrid

UNKNOWN_Q = "siklus unik belik zeta 54xxqq"


def _make_rag(succeed: bool, calls: list):
    async def rag_fallback(question):
        calls.append(question)
        if succeed:
            return {"answer": "Jawaban dari LLM.", "sources": [],
                    "intent": "KNOWLEDGE_BASE", "retrieval_status": "SUCCESS"}
        return {"answer": "gateway error", "sources": [],
                "intent": "KNOWLEDGE_BASE", "retrieval_status": "ERROR"}
    return rag_fallback


class CircuitLifecycleTests(unittest.TestCase):
    def setUp(self):
        self._orig_cooldown = offline_detector.COOLDOWN_S
        offline_detector.COOLDOWN_S = 0.3  # cooldown cepat untuk test
        offline_detector.force_closed()

    def tearDown(self):
        offline_detector.COOLDOWN_S = self._orig_cooldown
        offline_detector.force_closed()

    def _ask(self, rag):
        return asyncio.run(answer_question_hybrid(UNKNOWN_Q, rag))

    def test_full_cycle_online_to_offline_to_online(self):
        # --- fase 1: online, LLM sehat -> SUCCESS, circuit tertutup
        calls = []
        r = self._ask(_make_rag(True, calls))
        self.assertEqual("SUCCESS", r["retrieval_status"])
        self.assertTrue(offline_detector.llm_available())
        self.assertEqual(1, len(calls))

        # --- fase 2: gagal 2x berturut -> circuit TERBUKA
        fail_calls = []
        r = self._ask(_make_rag(False, fail_calls))
        self.assertEqual("OFFLINE_FALLBACK", r["retrieval_status"])
        self.assertTrue(offline_detector.llm_available(),
                        "1 kegagalan belum boleh membuka circuit (threshold=2)")
        r = self._ask(_make_rag(False, fail_calls))
        self.assertEqual("OFFLINE_FALLBACK", r["retrieval_status"])
        self.assertFalse(offline_detector.llm_available(),
                         "2 kegagalan berturut harus membuka circuit")

        # --- fase 3: selama terbuka, LLM TIDAK BOLEH dipanggil sama sekali
        during_open = []
        r = self._ask(_make_rag(True, during_open))
        self.assertEqual("OFFLINE_FALLBACK", r["retrieval_status"])
        self.assertEqual(0, len(during_open),
                         "circuit terbuka tapi LLM masih dipanggil")

        # --- fase 4: cooldown habis -> probe online diizinkan
        time.sleep(0.35)
        self.assertTrue(offline_detector.llm_available(),
                        "setelah cooldown, circuit harus menutup kembali")

        # --- fase 5: probe sukses -> circuit tertutup permanen
        probe_calls = []
        r = self._ask(_make_rag(True, probe_calls))
        self.assertEqual("SUCCESS", r["retrieval_status"])
        self.assertEqual(1, len(probe_calls))
        self.assertTrue(offline_detector.llm_available())
        # kegagalan tunggal berikutnya tidak langsung membuka (reset counter)
        r = self._ask(_make_rag(False, []))
        self.assertTrue(offline_detector.llm_available())

    def test_interspersed_success_resets_failure_counter(self):
        # fail, success, fail, success, fail ... -> circuit TIDAK pernah terbuka
        self._ask(_make_rag(False, []))
        self._ask(_make_rag(True, []))
        self._ask(_make_rag(False, []))
        self._ask(_make_rag(True, []))
        self._ask(_make_rag(False, []))
        self.assertTrue(offline_detector.llm_available(),
                        "kegagalan tidak berturut-turut tidak boleh membuka circuit")

    def test_reopens_after_cooldown_with_new_failures(self):
        # buka -> cooldown -> 1 fail (probe diizinkan) -> masih tertutup ->
        # 2nd fail -> buka lagi
        self._ask(_make_rag(False, []))
        self._ask(_make_rag(False, []))
        self.assertFalse(offline_detector.llm_available())
        time.sleep(0.35)
        self._ask(_make_rag(False, []))
        self.assertTrue(offline_detector.llm_available(),
                        "satu kegagalan pasca-cooldown = probe, belum seharusnya buka")
        self._ask(_make_rag(False, []))
        self.assertFalse(offline_detector.llm_available(),
                         "dua kegagalan pasca-cooldown harus membuka lagi")


if __name__ == "__main__":
    unittest.main(verbosity=2)
