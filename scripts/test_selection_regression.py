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

if __name__ == '__main__':
    unittest.main(verbosity=2)
