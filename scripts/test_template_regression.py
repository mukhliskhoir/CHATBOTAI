"""Priority 3 presentation assertions (no remote or KB writes)."""
import unittest
from app.services.hybrid_router import _template_for_chunk
from app.services import response_templates as rt


class TemplateTests(unittest.TestCase):
    def test_typed_schedule_ignores_title_and_focuses_name_without_dr(self):
        chunk = {'document_title': 'Data terbaru', 'category_code': 'INFO_RS',
                 'metadata_json': '{"type":"doctor_schedule"}',
                 'chunk_text': 'Klinik Anak - Unit Abiyasa\n- dr. TIARA NURLITA,Sp.A: Sabtu\n- dr. DHIAN, Sp.A: Senin'}
        answer = _template_for_chunk(chunk, 'kapan jadwal dokter Tiara Nurlita?')
        expected = ('Berikut jadwal praktik dokter yang Anda cari:\n\nKlinik Anak - Unit Abiyasa\n\n'
                    '• dr. TIARA NURLITA,Sp.A — Sabtu\n\n' + rt.SCHEDULE_CONFIRM_TAIL)
        self.assertEqual(expected, answer)

    def test_faq_topic_verbatim_and_no_title_dispatch(self):
        body = 'Biaya BPJS/JKN: lihat https://rs.id/a.\nTidak termasuk layanan lain.'
        chunk = {'category_code': 'INFO_RS', 'document_title': 'Jadwal dokter',
                 'metadata_json': {'type': 'faq', 'topic': 'TARIF PELAYANAN'},
                 'chunk_text': 'Topik: TARIF PELAYANAN\nNomor FAQ: 1\nPertanyaan: Biaya?\nJawaban: ' + body}
        expected_tarif = 'Informasi tarif pelayanan:\n\n' + body + '\n\n' + rt.FAQ_TAILS['TARIF PELAYANAN']
        self.assertEqual(expected_tarif, _template_for_chunk(chunk, 'jam IGD'))
        chunk.update(metadata_json={}, document_title='FAQ RSMS', chunk_text=body)
        self.assertEqual(body, _template_for_chunk(chunk, 'IGD'))

    def test_service_hours_readable_complete_no_closing(self):
        body = ('Jam Operasional IGD :\nLayanan IGD Buka 24 Jam\n\n'
                'Jam Operasional Rawat Jalan:\n* Senin-Kamis 07.00 - 12.30 WIB\n* Minggu LAYANAN TUTUP\n'
                'Pasien dapat menghubungi petugas pendaftaran.')
        expected = ('Berikut informasi jam pelayanan rawat jalan:\n\nJam Operasional Rawat Jalan:\n'
                    '• Senin-Kamis 07.00 - 12.30 WIB\n• Minggu LAYANAN TUTUP')
        chunk = {'category_code': 'JAM_PELAYANAN', 'document_title': 'Jam Pelayanan Rawat Jalan', 'chunk_text': body}
        self.assertEqual(expected, _template_for_chunk(chunk, 'jam rawat jalan'))
        self.assertNotIn('petugas pendaftaran', _template_for_chunk(chunk, 'jam rawat jalan').lower())

    def test_registration_counter_hours_have_own_template(self):
        body = 'Jam Loket Pendaftaran:\nSenin-Kamis 07.00 - 12.00 WIB'
        chunk = {'category_code': 'JAM_PELAYANAN', 'document_title': 'Jam Loket Pendaftaran', 'chunk_text': body}
        self.assertEqual('Berikut informasi jam loket pendaftaran:\n\n' + body, _template_for_chunk(chunk, 'kapan loket pendaftaran buka?'))

    def test_inpatient_visiting_hours_have_own_template_without_nurse_closing(self):
        body = 'Ketentuan waktu Kunjung Pasien Rawat Inap\nSenin - Minggu Pukul : 16.00 – 18.00 WIB'
        chunk = {'category_code': 'JAM_PELAYANAN', 'document_title': 'Informasi Jam Besuk Rawat Inap', 'chunk_text': body}
        answer = _template_for_chunk(chunk, 'jam besuk rawat inap')
        self.assertEqual('Berikut informasi jam kunjung pasien rawat inap:\n\n' + body, answer)
        self.assertNotIn('perawat', answer.lower())

    def test_igd_hours_have_own_template_and_preserve_24_hours(self):
        body = 'Jam Operasional IGD :\nLayanan IGD Buka 24 Jam \nNomor IGD : 0281-641992'
        chunk = {'category_code': 'INFO_RS', 'document_title': 'Informasi IGD', 'chunk_text': body}
        self.assertEqual('Berikut informasi jam layanan IGD:\n\n' + body, _template_for_chunk(chunk, 'jam IGD'))

    def test_generic_word_jam_does_not_choose_hours_template(self):
        body = 'Jawaban faktual tanpa konteks jam layanan.'
        chunk = {'category_code': 'INFO_RS', 'document_title': 'Informasi Umum', 'chunk_text': body}
        self.assertEqual(body, _template_for_chunk(chunk, 'jam berapa sekarang?'))

    def test_deterministic_fetch_preserves_type(self):
        from app.services.rag_service import _fetch_chunks_by_category
        chunks = _fetch_chunks_by_category('JAM_PELAYANAN')
        self.assertTrue(chunks)
        self.assertTrue(all(c.get('category_code') == 'JAM_PELAYANAN' and 'metadata_json' in c for c in chunks))

    def test_generic_location_and_unknown_faq_preserve_facts(self):
        body = 'RSUD Prof. Dr. Margono Soekarjo\nJl. Dr. Angka No. 1–2\nTelp: (0281) 632704\n' + ('Fakta lengkap. ' * 100)
        self.assertEqual(body.strip(), rt.generic_answer(body))
        expected_lokasi = (
            "Informasi lokasi dan kontak RSUD Prof. Dr. Margono Soekarjo:\n"
            "\n"
            "Pusat\n"
            "Jl. Dr. Angka No. 1–2\n"
            "Telp: (0281) 632704\n"
            + ('Fakta lengkap. ' * 100).strip()
        )
        self.assertEqual(expected_lokasi, rt.lokasi('Profil\nKedudukan Rumah Sakit\n' + body))
        self.assertEqual(body.strip(), rt.faq_fallback('Topik: BARU\nJawaban: ' + body, 'BARU'))


    def test_schedule_answers_have_confirm_closing(self):
        chunk = {'category_code': 'INFO_RS', 'document_title': 'Jadwal Dokter',
                  'metadata_json': {'type': 'doctor_schedule'},
                  'chunk_text': 'Klinik Anak - RSUD\n- dr. TIARA NURLITA,Sp.A: Sabtu'}
        answer = _template_for_chunk(chunk, 'jadwal dokter Tiara Nurlita')
        self.assertIn('dapat berubah', answer.lower())
        clinic_answer = rt.jadwal_klinik('Klinik Anak - RSUD\n- dr. TIARA NURLITA,Sp.A: Sabtu')
        self.assertIn('dapat berubah', clinic_answer.lower())

    def test_multi_unit_doctor_schedule_merges_without_duplicate_intro(self):
        from app.services.hybrid_router import answer_question_hybrid
        import asyncio
        from unittest.mock import AsyncMock
        from app.services.offline_detector import force_open, force_closed
        force_open(60)
        try:
            remote = AsyncMock(side_effect=AssertionError('no remote'))
            r = asyncio.run(answer_question_hybrid('jadwal dokter spesialis bedah digestive', remote))
        finally:
            force_closed()
        self.assertEqual(1, r['answer'].count('Berikut jadwal kliniknya'))
        self.assertIn('RSUD Prof. Dr. Margono Soekarjo', r['answer'])
        self.assertIn('Unit Geriatri', r['answer'])


    def test_faq_topic_specific_tails(self):
        def faq(topic, body):
            return f'Topik: {topic}\nNomor FAQ: 1\nPertanyaan: X?\nJawaban: {body}'

        tarif = rt.faq_fallback(faq('TARIF PELAYANAN', 'Rp100.000 per konsultasi.'), 'TARIF PELAYANAN')
        self.assertIn('Rp100.000 per konsultasi.', tarif)
        self.assertIn('dapat berubah', tarif.lower())

        igd = rt.faq_fallback(faq('INSTALASI GAWAT DARURAT (IGD)', 'IGD buka 24 jam.'), 'INSTALASI GAWAT DARURAT (IGD)')
        self.assertIn('IGD buka 24 jam.', igd)
        self.assertIn('Instalasi Gawat Darurat (IGD)', igd)

        pengaduan = rt.faq_fallback(faq('LAYANAN PENGADUAN', 'Hubungi call center 119.'), 'LAYANAN PENGADUAN')
        self.assertIn('Hubungi call center 119.', pengaduan)
        self.assertIn('kanal resmi', pengaduan.lower())

        # Topik tanpa tail khusus (mis. Pendaftaran Online) tidak menambah penutup.
        daftar = rt.faq_fallback(faq('PENDAFTARAN ONLINE', 'Daftar via aplikasi RSMS Online.'), 'PENDAFTARAN ONLINE')
        self.assertEqual('Informasi pendaftaran online:\n\nDaftar via aplikasi RSMS Online.', daftar)

    def test_generic_document_dispatch_by_metadata_not_query_words(self):
        # Query yang tidak menyebut 'parkir'/'lokasi' tetap harus terdispatch
        # via title/metadata dokumen, bukan gagal ke generic tanpa alasan.
        parkir_chunk = {
            'category_code': 'INFO_RS', 'document_title': 'Informasi Parkir Pengunjung',
            'chunk_text': 'Area parkir rumah sakit disediakan bagi pasien, keluarga pasien, dan pengunjung. Ketentuan parkir dapat berubah sesuai kondisi operasional rumah sakit.',
        }
        answer = _template_for_chunk(parkir_chunk, 'dimana saya bisa memarkir kendaraan?')
        expected = (
            'Informasi parkir pengunjung:\n'
            '\n'
            "• Area parkir rumah sakit disediakan bagi pasien, keluarga pasien, dan pengunjung.\n"
            "• Ketentuan parkir dapat berubah sesuai kondisi operasional rumah sakit."
        )
        self.assertEqual(expected, answer)
        # Tidak menambah penutup duplikat karena KB sudah memuat kalimat serupa.
        self.assertEqual(1, answer.lower().count('dapat berubah'))

    def test_generic_long_pdf_chunk_preserved_verbatim_no_truncation(self):
        # Chunk profil PDF panjang tidak dipotong/diringkas paksa; fakta lengkap
        # (termasuk singkatan Prof./Dr./Jl.) harus tetap utuh.
        body = ('RSUD Prof. Dr. Margono Soekarjo berlokasi di Jl. Dr. Gumbreg No.1 Purwokerto. ' * 15)
        chunk = {'category_code': 'INFO_RS', 'document_title': 'Sejarah, Visi Misi, Lokasi Rumah Sakit', 'chunk_text': body}
        answer = _template_for_chunk(chunk, 'ceritakan sejarah rumah sakit')
        self.assertEqual(body.strip(), answer)
        self.assertIn('Prof. Dr.', answer)
        self.assertIn('Jl. Dr.', answer)


if __name__ == '__main__':
    unittest.main()
