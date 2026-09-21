# Setup Embedding Provider (Step 4)

Tujuan: RAG tidak bergantung pada GateKey `/v1/embeddings` (saat ini 404).
Sistem sudah mendukung `EMBEDDING_PROVIDER`, `EMBEDDING_BASE_URL`, dan `EMBEDDING_API_KEY` terpisah.

## Provider yang didukung

### 1. OpenAI-compatible via OmniRoute Lokal (`EMBEDDING_PROVIDER=openai`) — default hybrid
Contoh: OpenRouter lokal atau gateway lain yang expose `/v1/embeddings` dengan model embedding.
Sistem akan otomatis memotong vector menjadi 1536 dimensi agar kompatibel dengan database.

Minimal `.env`:
```env
EMBEDDING_PROVIDER=openai
EMBEDDING_BASE_URL=http://182.168.2.50:20128/v1
EMBEDDING_API_KEY=<API_KEY_OMNIROUTE_LOKAL>
EMBEDDING_MODEL=gemini/gemini-embedding-2
EMBEDDING_DIM=1536
```

Catatan: model `gemini/gemini-embedding-2` menghasilkan 3072 dimensi, tapi `embedding_service.py` sudah otomatis truncate ke 1536.

### 2. OpenAI asli (`EMBEDDING_PROVIDER=openai`)
Contoh: `text-embedding-3-small` (1536 dim).

Minimal `.env`:
```env
EMBEDDING_PROVIDER=openai
EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_API_KEY=<OPENAI_API_KEY_ANDA>
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIM=1536
```

Catatan: untuk hemat biaya, pertimbangkan `text-embedding-3-small` (~$0.02/1M token).
Untuk akurasi lebih tinggi, pakai `text-embedding-3-large` (ubah `EMBEDDING_DIM` menjadi 3072 dan sesuaikan kolom vector di DB).

### 3. Hugging Face Inference API (`EMBEDDING_PROVIDER=hf`) — gratis, rate limit
Contoh: `sentence-transformers/all-MiniLM-L6-v2` (384 dim) atau model multilingual lain.

Minimal `.env`:
```env
EMBEDDING_PROVIDER=hf
EMBEDDING_BASE_URL=https://api-inference.huggingface.co
EMBEDDING_API_KEY=<HF_TOKEN_ANDA>
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_DIM=384
```

Penting: jika ganti model dengan dimensi berbeda dari 1536, Anda **wajib** mengubah `EMBEDDING_DIM` dan kolom vector di database agar konsisten.

## Validasi cepat
Setelah isi `.env`, restart aplikasi dan jalankan:
```bash
python -m unittest test_rag_pipeline.py test_vector_insert.py -v
```
Kedua test harus lulus. Jika gagal pada layer embedding, periksa koneksi, API key, dan dimensi model.

Test embedding langsung:
```bash
python -c "from app.services.embedding_service import embedding_service; emb = embedding_service.get_query_embedding('test'); print('dim:', len(emb)); print('first 5:', emb[:5])"
```
Harus return `dim: 1536`.

## Fallback
Jika `EMBEDDING_BASE_URL` kosong, sistem fallback ke `ROUTER_BASE_URL` dan `ROUTER_API_KEY`. Namun GateKey saat ini tidak menyediakan endpoint embeddings (404), jadi fallback ini tidak disarankan untuk produksi.
