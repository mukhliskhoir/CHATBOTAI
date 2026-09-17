import asyncio
import unittest
from unittest.mock import AsyncMock
from app.services.hybrid_router import answer_question_hybrid
from app.services.offline_detector import force_open, force_closed

class SelectionTests(unittest.TestCase):
    def setUp(self):
        force_open(120)
        self.remote = AsyncMock(side_effect=AssertionError('Remote must not run'))
    def tearDown(self):
        self.remote.assert_not_called()
        force_closed()
    def answer(self, q):
        return asyncio.run(answer_question_hybrid(q, self.remote))
    def test_outpatient_hours(self):
        r = self.answer('jam kunjungan rawat jalan')
        self.assertIn('07.00', r['answer'])
        self.assertNotIn('rujukan', r['answer'].lower())
        self.assertNotIn('perawat di ruangan', r['answer'])
    def test_unknown_specialist(self):
        r = self.answer('jadwal dokter spesialis zzzzz')
        self.assertEqual([], r['sources'])
        self.assertNotIn('Klinik Anak', r['answer'])
    def test_named_doctor(self):
        r = self.answer('kapan jadwal dokter Tiara Nurlita?')
        self.assertIn('TIARA', r['answer'])
        self.assertNotIn('DHIAN', r['answer'])
    def test_specialty(self):
        r = self.answer('jadwal dokter spesialis anak')
        self.assertIn('Klinik Anak', r['answer'])
        self.assertNotIn('Klinik Bedah', r['answer'])

    def test_short_service_queries_route_locally_and_safely(self):
        cases = {
            'asuransi': ('KEYWORD_MATCH', 'FAQ RSMS', 'asuransi'),
            'komplain': ('KEYWORD_MATCH', 'FAQ RSMS', 'pengaduan'),
            'alamat': ('DETERMINISTIC', 'Sejarah, Visi Misi, Lokasi Rumah Sakit', 'Purwokerto'),
            'jam besuk': ('DETERMINISTIC', 'Informasi Jam Besuk Rawat Inap', '16.00'),
            'jadwal dokter': ('KEYWORD_MATCH', 'FAQ RSMS', 'jadwal'),
            'dokter anak': ('DETERMINISTIC', 'Jadwal Dokter RSMS', 'Klinik Anak'),
            'poli anak': ('DETERMINISTIC', 'Jadwal Dokter RSMS', 'Klinik Anak'),
        }
        for query, (status, source, phrase) in cases.items():
            with self.subTest(query=query):
                r = self.answer(query)
                self.assertEqual(status, r['retrieval_status'])
                self.assertEqual(source, r['sources'][0]['document_title'])
                self.assertIn(phrase.casefold(), r['answer'].casefold())

    def test_bare_rujukan_requests_context_not_history(self):
        r = self.answer('rujukan')
        self.assertEqual('ROUTED', r['retrieval_status'])
        self.assertEqual([], r['sources'])
        self.assertIn('rawat jalan atau IGD', r['answer'])
        self.assertNotIn('Nomor 94 Tahun 2008', r['answer'])

    def test_priority_service_answers_are_structured_without_new_facts(self):
        cases = {
            'bpjs': ('Informasi BPJS Kesehatan dapat dilihat', 'https://www.bpjs-kesehatan.go.id/'),
            'lokasi': ('Informasi lokasi dan kontak', 'Pusat'),
            'parkir': ('Informasi parkir pengunjung:', '• Area parkir rumah sakit'),
            'pengaduan': ('Informasi layanan pengaduan:', 'kanal resmi RSMS yang tersedia'),
        }
        for query, phrases in cases.items():
            with self.subTest(query=query):
                r = self.answer(query)
                self.assertNotEqual('OFFLINE_FALLBACK', r['retrieval_status'])
                for phrase in phrases:
                    self.assertIn(phrase.casefold(), r['answer'].casefold())
        self.assertNotIn('kanal resmi RSMS di atas', self.answer('pengaduan')['answer'])

    def test_second_short_query_audit_routes_or_clarifies_safely(self):
        cases = {
            'cashless': ('KEYWORD_MATCH', 'FAQ RSMS', 'non-tunai'),
            'debit': ('KEYWORD_MATCH', 'FAQ RSMS', 'non-tunai'),
            'qris': ('KEYWORD_MATCH', 'FAQ RSMS', 'non-tunai'),
            'batal daftar': ('KEYWORD_MATCH', 'FAQ RSMS', 'tidak dapat dibatalkan'),
            'lupa password': ('KEYWORD_MATCH', 'FAQ RSMS', 'Lupa Kata Sandi'),
            'besuk': ('DETERMINISTIC', 'Informasi Jam Besuk Rawat Inap', '16.00'),
            'jenguk': ('DETERMINISTIC', 'Informasi Jam Besuk Rawat Inap', '16.00'),
            'jam jenguk': ('DETERMINISTIC', 'Informasi Jam Besuk Rawat Inap', '16.00'),
            'igd': ('DETERMINISTIC', 'Informasi IGD', 'IGD'),
            'darurat': ('DETERMINISTIC', 'Informasi IGD', 'IGD'),
            'emergency': ('DETERMINISTIC', 'Informasi IGD', 'IGD'),
            'nomor rumah sakit': ('DETERMINISTIC', 'Sejarah, Visi Misi, Lokasi Rumah Sakit', '(0281) 632708'),
            'telepon': ('DETERMINISTIC', 'Sejarah, Visi Misi, Lokasi Rumah Sakit', '(0281) 632708'),
            'rawat inap': ('KEYWORD_MATCH', 'FAQ RSMS', 'pasien rawat inap dapat masuk'),
            'kelas kamar': ('KEYWORD_MATCH', 'FAQ RSMS', 'kelas ruangan'),
            'bpjs tanpa rujukan': ('KEYWORD_MATCH', 'FAQ RSMS', 'Pasien penjamin Umum'),
            'rujukan igd': ('KEYWORD_MATCH', 'FAQ RSMS', 'SISRUTE'),
            'bayar': ('ROUTED', None, 'pembayaran yang ingin ditanyakan'),
            'kamar': ('ROUTED', None, 'kelas kamar rawat inap'),
        }
        for query, (status, source, phrase) in cases.items():
            with self.subTest(query=query):
                r = self.answer(query)
                self.assertEqual(status, r['retrieval_status'])
                if source:
                    self.assertEqual(source, r['sources'][0]['document_title'])
                else:
                    self.assertEqual([], r['sources'])
                self.assertIn(phrase.casefold(), r['answer'].casefold())

if __name__ == '__main__':
    unittest.main(verbosity=2)
