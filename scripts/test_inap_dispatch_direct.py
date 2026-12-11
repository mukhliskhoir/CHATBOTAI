import unittest
from app.services.dispatcher_service import DispatcherService

class TestRawatInapTariffDispatch(unittest.TestCase):
    def setUp(self):
        self.dispatcher = DispatcherService()

    def test_tarif_rawat_inap_routes_to_tarfinap_doc(self):
        chunks = [
            {"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT JALAN", "chunk_text": "jalan"},
            {"category_code": "HARGA_TARIF", "document_title": "TARIF RAWAT INAP", "chunk_text": "Kelas III Tarif: Rp150.000 Kelas II Tarif: Rp300.000 Kelas I Tarif: Rp400.000"}
        ]
        res = self.dispatcher.dispatch("tarif rawat inap", chunks)
        self.assertIsNotNone(res)
        self.assertEqual("TARIF RAWAT INAP", res["sources"][0]["document_title"])
        self.assertIn("Kelas III", res["answer"])

if __name__ == "__main__":
    unittest.main()
