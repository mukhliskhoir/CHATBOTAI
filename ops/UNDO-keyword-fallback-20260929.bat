@echo off
rem === UNDO keyword-fallback rag_service.py + retrieval timeout 5s (29 Sep 09:5x) ===
rem Kembalikan rag_service.py dan .env ke backup sebelum perubahan Tahap 2.
cd /d E:\filesharing\AI-RAG-RSMS
copy /Y "backups\rag_service.py.20260929_092521.pre-keyword-fallback.bak" "app\services\rag_service.py"
copy /Y "backups\.env.20260929_092521.pre-retrieval5.bak" ".env"
echo File dipulihkan. Menyalakan ulang DARA via skrip resmi (butuh jendela Admin)...
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\filesharing\AI-RAG-RSMS\ops\restart-dara.ps1"
pause
