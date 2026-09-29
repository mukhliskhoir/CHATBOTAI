@echo off
rem === UNDO perubahan timeout .env DARA (29 Sep 2026) -> kembali ke .env.bak-20260929_081949 ===
cd /d E:\filesharing\AI-RAG-RSMS
copy /Y "backups\.env.bak-20260929_081949" ".env"
echo .env dipulihkan ke versi sebelum perubahan timeout.
echo Menyalakan ulang DARA via skrip resmi (butuh jendela Admin)...
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\filesharing\AI-RAG-RSMS\ops\restart-dara.ps1"
pause
