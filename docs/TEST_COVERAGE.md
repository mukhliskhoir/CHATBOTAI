# Peta Cakupan Pengujian DARA (Prioritas 5 — 5.5)

Cara menjalankan semua test (satu perintah):

```bash
PYTHONPATH=. ./.venv/Scripts/python.exe -m unittest discover -s scripts -p "test_*.py"
```

Terakhir dijalankan: 54/54 lulus. Sebagian besar murni lokal (<3 dtk);
suite `test_online_live_coverage` membutuhkan gateway LLM sungguhan (~20 dtk).

| File test | Jumlah | Mencakup | Butuh internet? |
|---|---|---|---|
| `test_selection_regression.py` | 4 | No. 1: ketepatan pilih chunk — jam kunjungan rawat jalan, dokter individual, spesialis tak dikenal → klarifikasi, fallback | Tidak |
| `test_keyword_regression.py` | 8 | No. 2: pemeringkatan keyword — bobot FAQ, pertumbuhan KB (distraktor), varian BPJS, unknown, ambiguitas | Tidak |
| `test_template_regression.py` | 14 | No. 3: template — jam pelayanan 4 kategori, jadwal multi-unit (1 intro + 1 konfirmasi), tail FAQ per topik, dispatch dokumen umum | Tidak |
| `test_circuit_audit_regression.py` | 3 | No. 4: circuit terbuka saat timeout total/exception; audit log non-blocking (`asyncio.to_thread`) | Tidak |
| `test_offline_full_coverage.py` | 19 | 5.2: SEMUA kategori KB via HTTP, circuit dipaksa terbuka, remote RAG/LLM dilarang total — 11 topik FAQ (pertanyaan asli data), jadwal klinik/dokter, jam pelayanan/loket/kunjung/besuk/IGD, lokasi, parkir, unknown→fallback | Tidak |
| `test_circuit_lifecycle.py` | 3 | 5.4: siklus penuh circuit breaker — online→2 gagal→offline (0 panggilan LLM)→cooldown→probe→sukses→tertutup; aturan berturut-turut & reopen | Tidak |
| `test_online_live_coverage.py` | 3 | 5.3: jalur online dengan parafrase/sinonim yang tak cocok keyword; konsistensi label status ↔ isi jawaban (regresi bug SUCCESS-palsu 3.4) | **Ya** (gateway) |

## Bukti yang dihasilkan suite ini
- Mode offline menjawab seluruh kategori KB <0,3 dtk tanpa satu pun token LLM.
- Mode online tetap berfungsi pasca perubahan no. 1–4; degradasi anggun saat gateway lambat (OFFLINE_FALLBACK tepat di timeout total).
- Tidak ada SUCCESS palsu: label status selalu konsisten dengan isi jawaban.

## Catatan runner
- `manual_check_hybrid_http.py` sengaja TIDAK memakai prefix `test_` — dieksekusi manual saja (bukan assertion).
- Suite offline/online me-reset rate limiter global (`rate_limiter._requests`) per test agar tidak kena 429 antar test.
- `test_circuit_lifecycle.py` mengecilkan `COOLDOWN_S` sementara (0,3 dtk) lalu memulihkannya di `tearDown`.

## Celah yang diketahui (di luar cakupan prioritas 1–5)
- Endpoint admin (sync website, impor Excel, upload/ingest PDF) belum punya test otomatis.
- Percakapan multi-turn & input karakter ekstrem belum diuji.
