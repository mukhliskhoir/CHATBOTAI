import unittest
from app.services.router_service import try_deterministic_kb_route

class InapJalanTariffUpgradeTests(unittest.TestCase):
    def test_rawat_inap_does_not_route_to_rawat_jalan(self):
        route = try_deterministic_kb_route("berapa biaya rawat inap kelas 2?")
        self.assertIsNotNone(route)
        cat, doc = route
        self.assertEqual("HARGA_TARIF", cat)
        self.assertEqual("rawat inap", doc)

    def test_rawat_jalan_strict_does_not_match_inap(self):
        route = try_deterministic_kb_route("tarif rawat jalan poli umum")
        self.assertIsNotNone(route)
        cat, doc = route
        self.assertEqual("HARGA_TARIF", cat)
        self.assertEqual("rawat jalan", doc)

    def test_upgrade_class_routing(self):
        route = try_deterministic_kb_route("biaya naik kelas dari kelas 2 jadi kelas 1")
        self.assertIsNotNone(route)
        cat, doc = route
        self.assertEqual("HARGA_TARIF", cat)
        self.assertEqual("naik kelas", doc)

if __name__ == "__main__":
    unittest.main()
