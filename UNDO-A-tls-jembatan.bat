@echo off
REM UNDO-A-tls-jembatan.bat — batalkan JALUR A (kembali ke uvicorn 0.0.0.0:8001 polos).
REM Double-click + Yes UAC. Memakai backup: backups\tls-jembatan-20260930_153154\
cd /d E:\filesharing\AI-RAG-RSMS
net session >nul 2>&1
if %errorlevel%==0 goto ELEVATED
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:ELEVATED
copy /Y "backups\tls-jembatan-20260930_153154\start-dara.ps1" "ops\start-dara.ps1"
copy /Y "backups\tls-jembatan-20260930_153154\watchdog-dara.ps1" "ops\watchdog-dara.ps1"
copy /Y "backups\tls-jembatan-20260930_153154\restart-dara.ps1" "ops\restart-dara.ps1"
copy /Y "backups\tls-jembatan-20260930_153154\httpd.conf" "E:\xampp\apache\conf\httpd.conf"
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 8002 -State Listen -EA SilentlyContinue | Select-Object -First 1; if ($c) { Stop-Process -Id $c.OwningProcess -Force }"
net stop Apache2.4
timeout /t 3 /nobreak >nul
net start Apache2.4
powershell -NoProfile -ExecutionPolicy Bypass -File "ops\start-dara.ps1"
echo UNDO selesai — uvicorn kembali :8001 semua interface, Apache tanpa vhost 8001.
echo Cek: curl http://127.0.0.1:8001/health
pause
