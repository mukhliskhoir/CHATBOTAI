"""Regression tests for tariff-intent priority in DARA dispatcher."""
import unittest

from app.services.dispatcher_service import DispatcherService, _template_for_chunk


class TariffIntentPriorityTests(unittest.TestCase):
    def setUp(self):
        self.dispatcher = DispatcherService()

    def test_tariff_rawat_jalan_sore_beats_doctor_schedule(self):
        normalized = self.dispatcher._normalize("berapa tarif rawat jalan reguler sore dokter spesialis?")
        self.assertEqual("HARGA_TARIF", self.dispatcher._category_for_question(normalized))

    def test_biaya_rawat_inap_beats_service_hours(self):
        normalized = self.dispatcher._normalize("biaya rawat inap kelas 1 berapa?")
        self.assertEqual("HARGA_TARIF", self.dispatcher._category_for_question(normalized))

    def test_tarif_igd_beats_igd_information(self):
        normalized = self.dispatcher._normalize("tarif IGD berapa?")
        self.assertEqual("HARGA_TARIF", self.dispatcher._category_for_question(normalized))

    def test_schedule_without_tariff_stays_schedule(self):
        normalized = self.dispatcher._normalize("jadwal dokter sore")
        self.assertEqual("JADWAL_DOKTER", self.dispatcher._category_for_question(normalized))

    def test_price_question_fetches_tariff_category(self):
        normalized = self.dispatcher._normalize("harga pemeriksaan dokter spesialis")
        self.assertTrue(self.dispatcher._category_matches("HARGA_TARIF", normalized))

    def test_rawat_jalan_tariff_selects_rawat_jalan_document_not_class_upgrade(self):
        chunks = [
            {"category_code": "HARGA_TARIF", "document_title": "Ringkasan Rute Kenaikan Kelas",
             "source_name": "Upload PDF", "chunk_text": "Rute: KELAS I ke VIP A", "metadata_json": "{}"},
            {"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN",
             "source_name": "Upload PDF", "chunk_text": "Rawat Jalan Reguler Sore Pemeriksaan Rawat Jalan Jumlah Rp160.000", "metadata_json": "{}"},
        ]
        result = self.dispatcher.dispatch("biaya rawat jalan reguler sore", chunks)
        self.assertEqual("TARIF RAWAT JALAN", result["sources"][0]["document_title"])
    def test_tariff_for_unuploaded_service_returns_no_other_tariff_group(self):
        chunks = [
            {"category_code": "HARGA_TARIF", "document_title": "Ringkasan Rute Kenaikan Kelas",
             "source_name": "Upload PDF", "chunk_text": "Rute: KELAS I ke VIP A", "metadata_json": "{}"},
            {"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN",
             "source_name": "Upload PDF", "chunk_text": "Rawat Jalan Reguler Jumlah Rp110.000", "metadata_json": "{}"},
        ]
        result = self.dispatcher.dispatch("tarif IGD", chunks)
        self.assertEqual([], result["sources"])
        self.assertIn("belum tersedia", result["answer"].lower())

    def test_rawat_inap_does_not_use_rawat_jalan_tariff(self):
        chunks = [{"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT INAP",
                   "source_name": "Upload PDF", "chunk_text": "Rawat Inap Kelas 1", "metadata_json": "{}"}]
        result = self.dispatcher.dispatch("biaya rawat inap kelas 1", chunks)
        self.assertIsNotNone(result)
        self.assertEqual("TARIF RAWAT INAP", result["sources"][0]["document_title"])
    def test_rawat_jalan_tariff_returns_focused_total(self):
        chunks = [{"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN",
                   "source_name": "Upload PDF", "metadata_json": "{}", "chunk_text": (
                       "Rawat Jalan Reguler Sore\nPemeriksaan Rawat Jalan\n64.000\n96.000\n160.000\n"
                       "Satuan: per kunjungan/pemeriksaan.")}]
        result = self.dispatcher.dispatch("berapa tarif rawat jalan reguler sore", chunks)
        self.assertIn("Rp160.000", result["answer"])
        self.assertNotIn("Rp110.000", result["answer"])

    def test_rawat_jalan_reguler_has_exact_tariff_fields(self):
        answer = _template_for_chunk({"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN", "chunk_text": "", "metadata_json": "{}"}, "tarif rawat jalan reguler")
        self.assertEqual("Tarif Pemeriksaan Rawat Jalan Reguler:\n- Jasa Sarana: Rp44.000\n- Jasa Pelayanan: Rp66.000\n- Jumlah total: Rp110.000 per kunjungan/pemeriksaan.", answer)

    def test_rawat_jalan_sore_without_type_offers_only_two_valid_choices(self):
        answer = _template_for_chunk({"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN", "chunk_text": "", "metadata_json": "{}"}, "biaya rawat jalan sore")
        self.assertIn("Rp160.000", answer)
        self.assertIn("Rp210.000", answer)
        self.assertNotIn("Rp110.000", answer)
    def test_general_rawat_jalan_tariff_returns_structured_summary(self):
        chunks = [{"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN",
                   "source_name": "Upload PDF", "metadata_json": "{}", "chunk_text": "Rawat Jalan"}]
        result = self.dispatcher.dispatch("tarif rawat jalan", chunks)
        self.assertIsNotNone(result)
        self.assertIn("1. Rawat Jalan Reguler:", result["answer"])
        self.assertIn("Rp110.000", result["answer"])
        self.assertNotIn("KELOMPOK 1: RAWAT JALAN", result["answer"])


if __name__ == "__main__":
    unittest.main()
