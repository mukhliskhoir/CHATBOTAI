@echo off
REM Restart-A-tls.bat — JEMBATAN TLS DARA (Jalur A), langkah 5.
REM Double-click, pilih Yes saat UAC. Sekali jalan per perubahan konfigurasi.
REM Urutan: stop uvicorn lama(:8001) -> restart Apache (bind 8001 TLS + proxy 8002) -> uvicorn baru (127.0.0.1:8002).
cd /d E:\filesharing\AI-RAG-RSMS
net session >nul 2>&1
if %errorlevel%==0 goto ELEVATED
echo Meminta hak admin (UAC)...
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:ELEVATED
echo [1/4] Matikan uvicorn lama di port 8001...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c = Get-NetTCPConnection -LocalPort 8001 -State Listen -EA SilentlyContinue | Select-Object -First 1; if ($c) { $pn=(Get-Process -Id $c.OwningProcess -EA SilentlyContinue).ProcessName; if ($pn -match 'python') { Stop-Process -Id $c.OwningProcess -Force; Write-Host ('  PID '+$c.OwningProcess+' ('+$pn+') dimatikan') } else { Write-Host ('  LEWAT: PID '+$c.OwningProcess+' = '+$pn+' (bukan python)') } } else { Write-Host '  port 8001 kosong' }"

echo [2/4] Restart Apache (terminal TLS :8001)...
net stop Apache2.4
timeout /t 3 /nobreak >nul
net start Apache2.4

echo [3/4] Nyalakan uvicorn baru (127.0.0.1:8002)...
powershell -NoProfile -ExecutionPolicy Bypass -File "E:\filesharing\AI-RAG-RSMS\ops\start-dara.ps1"

echo [4/4] Verifikasi...
timeout /t 5 /nobreak >nul
echo -- http uvicorn lokal:
curl -s -m 8 http://127.0.0.1:8002/health
echo.
echo -- https lewat Apache (self-signed, -k):
curl -sk -m 8 -o NUL -w "  https://127.0.0.1:8001/chatbot/ -> HTTP %%{http_code}\n" https://127.0.0.1:8001/chatbot/
echo -- https lewat URL publik (NAT 7171):
curl -sk -m 12 -o NUL -w "  https://asik.rsmargono.go.id:7171/chatbot/ -> HTTP %%{http_code}\n" https://asik.rsmargono.go.id:7171/chatbot/
echo -- http lama HARUS mati/redirect (uvicorn tak lagi 0.0.0.0):
curl -s -m 8 -o NUL -w "  http://asik.rsmargono.go.id:7171/chatbot/ -> HTTP %%{http_code} (expect 000/gagal = jalur plaintext hilang)\n" http://asik.rsmargono.go.id:7171/chatbot/
echo.
echo Selesai. Hasil disimpan ke logs\verify-a-tls.txt
powershell -NoProfile -Command "(Get-Date)+([Environment]::NewLine)+(curl.exe -sk -m 8 https://127.0.0.1:8001/health)+([Environment]::NewLine)+(curl.exe -sk -I -m 8 https://127.0.0.1:8001/chatbot/) | Set-Content -Encoding UTF8 'E:\filesharing\AI-RAG-RSMS\logs\verify-a-tls.txt'"
pause
