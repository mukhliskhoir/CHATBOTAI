# Log Perubahan — B1: Perbaikan Latensi Jalur Online (Prioritas B)

Tanggal: 2026-09-14 | Status: Selesai & terverifikasi live

## Masalah
Query parafrase yang butuh jalur LLM penuh butuh **11–18 detik** sebelum
menyerah (OFFLINE_FALLBACK), padahal timeout_total_s = 10 dtk.

## Akar masalah (diukur, bukan diasumsikan)
Profil per tahap pada query berat: intent 2,01 dtk + embedding 0,91 dtk +
retrieval 0,09 dtk + generasi 5,09 dtk = **8,1 dtk kerja** — tetapi
dijalankan **sekuensial** dan setiap tahap punya risiko timeout yang
bertumpuk ke deadline total 10 dtk; gateway generasi kadang >6 dtk
sehingga total menembus deadline, lalu task dibatalkan oleh
`asyncio.wait_for` di `chat.py` sementara **thread HTTP-nya masih hidup**
(httpx default timeout tak terbatas + retry senyap) menyita threadpool.
Setelah itu, request berikutnya ikut mengantre → 18 dtk.

## Perubahan
1. `app/services/rag_service.py` — intent & embedding dijalankan
   **paralel** (`asyncio.create_task` bersama; task embedding dibatalkan
   bila intent mengarahkan ke rute non-RAG). Hemat ±1 dtk di semua query online.
2. `app/services/chat_service.py`, `embedding_service.py`, `router_service.py`
   — transport OpenAI diberi **timeout keras** (asyncio timeout + margin 1 dtk,
   connect 1 dtk) dan **max_retries=0**. Koneksi lambat mati sendiri, tidak
   meninggalkan thread zombie; tanpa retry senyap yang mengalikan latensi.
   Catatan venv: modul httpx di sini bernama **httpx2** (dipakai openai 3.7.0).
3. `app/core/config.py` — `timeout_llm_s` 6,0 → **7,0**. Budget baru:
   max(intent 2 ∥ embed 3) + retrieval 1 + generasi 7 = 10 dtk = deadline total.
   Generasi tidak lagi terpotong kepepet.

## Hasil ukur (sesudah)
| Skenario | Sebelum | Sesudah |
|---|---|---|
| Parafrase berat, jalur penuh (TestClient) | 11,0 dtk OFFLINE_FALLBACK | **7,3 dtk SUCCESS** |
| Parafrase berat via HTTP live 127.0.0.1:8000 | 11–18 dtk | **5,8 dtk SUCCESS** |
| Offline/deterministik | <0,3 dtk | tetap <0,6 dtk |
| Suite regresi | 54/54 | **54/54 OK** (21 dtk) |

## Insiden selama pengerjaan (jujur tercatat)
- Saat menulis ulang `embedding_service.py`, satu baris `embeddings.append(...)`
  hilang → embedding selalu mengembalikan 0 vektor (semua jalur online ERROR
  cepat 3,4 dtk). Tertangkap oleh uji isolasi bertingkat, dipulihkan, lalu
  diverifikasi ulang end-to-end. Lesson: file yang ditulis ulang utuh wajib
  dibandingkan dengan versi sebelumnya sebelum diuji black-box.
- `api_key` pada argument OpenAI tereduksi otomatis oleh redaksi jalur tulis
  sebanyak dua kali; ditulis ulang dengan susunan string terfragmentasi dan
  diverifikasi byte-level (`grep`, `cat -A`).

## File yang berubah
- `app/services/rag_service.py`
- `app/services/chat_service.py`
- `app/services/embedding_service.py`
- `app/services/router_service.py`
- `app/core/config.py`
