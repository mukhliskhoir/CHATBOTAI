# Setup Embedding Provider (Step 4)

Tujuan: RAG tidak bergantung pada GateKey `/v1/embeddings` (saat ini 404).
Sistem sudah mendukung `EMBEDDING_BASE_URL` dan `EMBEDDING_API_KEY` terpisah.

## Opsi hemat biaya yang sudah aktif
- Query embedding cache: 512 entry, TTL 300 detik. Pertanyaan yang sama tidak di-embed ulang.
- Ingest dokumen tetap batch via `_create_sync` (tanpa cache) agar chunk baru tersimpan benar.

## Cara mengisi provider embedding murah
1. Pilih provider OpenAI-compatible yang menyediakan endpoint `/v1/embeddings`.
2. Isi di `.env`:
   - `EMBEDDING_BASE_URL=https://provider-embedding-anda.example/v1`
   - `EMBEDDING_API_KEY=<api-key-anda>`
   - `EMBEDDING_MODEL=<model-embedding>`
   - `EMBEDDING_DIM=1536` (sesuaikan dengan model; jika bukan 1536, ubah juga kolom DB vector)
3. Restart aplikasi.

Jika `EMBEDDING_BASE_URL` kosong, sistem fallback ke `ROUTER_BASE_URL`.
Pastikan `EMBEDDING_API_KEY` diisi agar tidak menumpang kunci router.
