# Rollback Instructions

Gunakan dokumen ini jika perlu kembali ke state sebelum perubahan Phase 5/RouterGateway.

## Daftar commit Phase 5 (urut dari lama ke baru)

- `93caefa` fix: align template tests with priority formatters and fix parkir dispatch
- `9dde6fe` feat: improve short query routing and priority answers
- `3af6a94` fix: route short hospital service queries safely
- `4ed8134` test: cover official online registration responses
- `5644d9b` feat: add safe clickable tariff resource links
- `3485eaf` fix: unify and format tariff information responses
- `bbb15d2` feat: separate embedding config from router to allow distinct provider
- `69e22d9` feat: add LLM fallback model with automatic retry on transient errors
- `8a1f2d5` feat: add query embedding cache and separate embedding provider config
- `cf33e33` fix: update rag pipeline tests for query embedding cache and top_k
- `102dae9` chore: ignore backups/ directory to keep it untracked

## Opsi 1: Rollback semua commit Phase 5

```bash
git revert --no-commit 93caefa..HEAD
git commit -m "rollback: revert Phase 5 changes"
```

Perintah ini membuat satu commit baru yang membalik semua perubahan di atas.

## Opsi 2: Rollback sebagian (misal hanya embedding cache)

```bash
git revert --no-commit 8a1f2d5 cf33e33
git commit -m "rollback: revert query embedding cache"
```

## Opsi 3: Reset ke state sebelum Phase 5 (hati-hati: menghapus commit)

```bash
git reset --hard 3485eaf
```

Peringatan: `--hard` menghapus commit setelah `3485eaf` tanpa bisa dikembalikan kecuali ada backup/ref log.

## Setelah rollback

1. Pastikan `.env` masih sesuai dengan versi sebelum Phase 5 (lihat `.env.backup`).
2. Hapus file yang ditambahkan oleh Phase 5 jika dibutuhkan:
   - `docs/EMBEDDING_SETUP.md`
   - `docs/ROLLBACK.md` (file ini)
3. Restart aplikasi:
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
4. Jalankan test untuk memastikan sistem tetap stabil:
   ```bash
   .venv/Scripts/python -m unittest test_rag_pipeline.py test_vector_insert.py -v
   ```
