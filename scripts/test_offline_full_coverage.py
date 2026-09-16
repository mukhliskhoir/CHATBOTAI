"""5.2 — Skenario mode offline penuh via HTTP live.

Menguji SEMUA kategori KB melalui endpoint /api/chat yang benar-benar
berjalan (TestClient), dengan circuit breaker dipaksa terbuka dan
callable remote (RAG/LLM) dilarang dipanggil sama sekali. Ini membuktikan
setiap kategori dapat dijawab 100% lokal, bukan hanya sampel yang sudah
diuji di nomor 1-4.
"""
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app
from app.services.offline_detector import force_open, force_closed


class OfflineFullCoverageTests(unittest.TestCase):
    """Satu assertion per kategori KB; remote dilarang total selama test."""

    @classmethod
    def setUpClass(cls):
        force_open(300)
        cls._patcher = patch(
            "app.routers.chat._rag_answer",
            side_effect=AssertionError("Remote RAG/LLM tidak boleh dipanggil di mode offline"),
        )
        cls._patcher.start()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls._patcher.stop()
        force_closed()

    def setUp(self):
        # Rate limiter global in-memory (20 req/60s, satu key IP) menumpuk
        # antar test dalam satu proses — reset agar tiap test independen.
        from app.services.rate_limit_service import rate_limiter
        rate_limiter._requests.clear()

    def _ask(self, question: str) -> dict:
        response = self.client.post("/api/chat", json={"message": question})
        self.assertEqual(200, response.status_code, f"HTTP gagal untuk: {question}")
        return response.json()

    # ---------- 11 topik FAQ (pertanyaan asli dari data aktual) ----------

    def test_faq_pendaftaran_rawat_jalan(self):
        r = self._ask("Apakah RSUD Prof. Dr. Margono Soekarjo melayani pasien BPJS?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))
        self.assertNotIn("gangguan", r["answer"].lower())

    def test_faq_pendaftaran_online(self):
        r = self._ask("Bagaimana cara melakukan pendaftaran online?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_online_registration_variants_use_official_full_answer(self):
        answers = []
        for question in (
            "pendaftaran online",
            "link pendaftaran online",
            "cara daftar online",
            "registrasi online",
        ):
            r = self._ask(question)
            self.assertEqual("DETERMINISTIC", r["retrieval_status"], question)
            self.assertIn("Pendaftaran Online Pasien RSMS", r["answer"], question)
            self.assertIn("https://rsmargono.jatengprov.go.id/registrasi-online", r["answer"], question)
            self.assertIn("Aplikasi RSMS Online", r["answer"], question)
            self.assertIn("081-1293-3433", r["answer"], question)
            answers.append(r["answer"])
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0], answers[2])
        self.assertEqual(answers[0], answers[3])

    def test_faq_jadwal_dokter_topic(self):
        r = self._ask("Dimana pasien bisa melihat jadwal dokter dan poliklinik?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_pelayanan_rawat_jalan(self):
        r = self._ask("Bagaimana alur pelayanan di rawat jalan?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_tarif_pelayanan_has_confirm_tail(self):
        r = self._ask("Dimana saya bisa mengetahui tarif pelayanan RSMS?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))
        self.assertIn("dapat berubah", r["answer"].lower())

    def test_tarif_short_and_price_synonyms_use_same_structured_answer(self):
        answers = []
        for question in ("tarif pelayanan", "tarif", "harga pelayanan"):
            r = self._ask(question)
            self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"), question)
            for url in (
                "https://rsmargono.go.id/informasibiaya",
                "https://rsmargono.go.id/pelayanan/rawatinap",
                "https://rsmargono.go.id/informasibiaya/Estimasi_Biaya_Rawat_Inap_Naik_Kelas_2026.pdf",
                "https://rsmargono.go.id/informasibiaya/Estimasi_Biaya_Rawat_Inap_Per_KSM_2026.pdf",
            ):
                self.assertIn(url, r["answer"], question)
            self.assertIn(
                "https://rsmargono.go.id/informasibiaya\nhttps://rsmargono.go.id/pelayanan/rawatinap",
                r["answer"],
                question,
            )
            self.assertIn("Kelas III\nTarif: Rp150.000", r["answer"], question)
            self.assertIn("Kelas VVIP B\nTarif: Rp1.000.000", r["answer"], question)
            self.assertIn("\n\nICU/ICCU\nFasilitas:", r["answer"], question)
            answers.append(r["answer"])
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(answers[0], answers[2])

    def test_faq_pelayanan_rawat_inap(self):
        r = self._ask("Bagaimana prosedur masuk rawat inap?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_jam_kunjung_pasien(self):
        r = self._ask("Kapan jam besuk pasien rawat inap?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_igd_route_returns_hours_or_emergency_tail(self):
        r = self._ask("Apakah IGD RSMS melayani pasien 24 jam?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))
        answer = r["answer"].lower()
        # Boleh dijawab dari dokumen jam IGD ("buka 24 jam") atau FAQ IGD;
        # yang tidak boleh: jawaban topik lain atau pesan gangguan.
        self.assertTrue(
            "24 jam" in answer or "instalasi gawat darurat" in answer,
            r["answer"],
        )
        self.assertNotIn("mengalami gangguan", answer)

    def test_faq_metode_pembayaran(self):
        r = self._ask("Apakah RSMS menerima pembayaran non-tunai?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_asuransi_kerja_sama(self):
        r = self._ask("Asuransi apa saja yang bekerja sama dengan rumah sakit?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))

    def test_faq_layanan_pengaduan_has_channel_tail(self):
        r = self._ask("Apa itu layanan pengaduan RSMS?")
        self.assertIn(r["retrieval_status"], ("KEYWORD_MATCH", "DETERMINISTIC"))
        self.assertIn("kanal resmi", r["answer"].lower())

    # ---------- Kategori non-FAQ ----------

    def test_jadwal_klinik(self):
        r = self._ask("jadwal klinik anak?")
        self.assertEqual("DETERMINISTIC", r["retrieval_status"])
        self.assertIn("Klinik Anak", r["answer"])
        self.assertIn("dapat berubah", r["answer"].lower())

    def test_jadwal_dokter_individual(self):
        r = self._ask("jadwal dr. TIARA NURLITA?")
        self.assertIn("TIARA", r["answer"])
        self.assertNotIn("DHIAN", r["answer"])

    def test_jam_pelayanan_rawat_jalan(self):
        r = self._ask("jam pelayanan rawat jalan?")
        self.assertIn("07.00", r["answer"])
        self.assertNotIn("perawat", r["answer"].lower())

    def test_jam_besuk_rawat_inap(self):
        r = self._ask("jam besuk pasien rawat inap?")
        self.assertIn("16.00", r["answer"])

    def test_igd_hours(self):
        r = self._ask("jam layanan IGD?")
        self.assertIn("24 Jam", r["answer"])

    def test_lokasi_rumah_sakit(self):
        r = self._ask("dimana lokasi rsms?")
        self.assertIn("Purwokerto", r["answer"])

    def test_parkir(self):
        r = self._ask("dimana saya bisa parkir?")
        self.assertIn("parkir", r["answer"].lower())

    def test_unknown_question_returns_offline_fallback(self):
        r = self._ask("pertanyaan yang sama sekali tidak ada di kb unik777xyz")
        self.assertEqual("OFFLINE_FALLBACK", r["retrieval_status"])
        self.assertIn("belum menemukan", r["answer"].lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
