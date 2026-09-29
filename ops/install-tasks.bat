@echo off
REM =========================================================================
REM install-tasks.bat - daftarkan 3 task Windows untuk chatbot DARA
REM   DARA-Chatbot-Boot      : start uvicorn saat mesin nyala
REM   DARA-Chatbot-Health    : watchdog tiap 1 menit
REM   DARA-Chatbot-LogRotate : rotasi log mingguan
REM Tidak menyentuh task whatsappReminder / service lain yang sudah ada.
REM CARA PAKAI: dobel-klik -> klik Yes pada popup UAC. Semua dicatat ke ops\install.log
REM =========================================================================
echo [%date% %time%] installer mulai (elevated=%ERRORLEVEL%) >> "%~dp0install.log"

net session >nul 2>&1
if errorlevel 1 (
  echo [%date% %time%] belum elevated - minta UAC... >> "%~dp0install.log"
  powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Start-Process -FilePath '%~f0' -Verb RunAs -Wait; 'runas OK' } catch { 'runas GAGAL: ' + $_.Exception.Message }" >> "%~dp0install.log" 2>&1
  echo [%date% %time%] elevated instance selesai, jendela ini tutup. Lihat install.log >> "%~dp0install.log"
  exit /b 0
)

echo [%date% %time%] === ELEVATED RUN DIMULAI === >> "%~dp0install.log"
set ROOT=E:\filesharing\AI-RAG-RSMS

schtasks /delete /tn "DARA-Chatbot-Boot" /f >> "%~dp0install.log" 2>&1
schtasks /delete /tn "DARA-Chatbot-Health" /f >> "%~dp0install.log" 2>&1
schtasks /delete /tn "DARA-Chatbot-LogRotate" /f >> "%~dp0install.log" 2>&1

schtasks /create /tn "DARA-Chatbot-Boot" /sc ONSTART /ru SYSTEM /rl HIGHEST /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%ROOT%\ops\start-dara.ps1\"" /delay 0000:15 >> "%~dp0install.log" 2>&1
echo [%date% %time%] exit Boot=%ERRORLEVEL% >> "%~dp0install.log"

schtasks /create /tn "DARA-Chatbot-Health" /sc MINUTE /mo 1 /st 00:00 /du 9999:00 /ru SYSTEM /rl HIGHEST /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%ROOT%\ops\watchdog-dara.ps1\"" >> "%~dp0install.log" 2>&1
echo [%date% %time%] exit Health=%ERRORLEVEL% >> "%~dp0install.log"

schtasks /create /tn "DARA-Chatbot-LogRotate" /sc WEEKLY /d SUN /st 03:30 /ru SYSTEM /rl HIGHEST /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%ROOT%\ops\logrotate-dara.ps1\"" >> "%~dp0install.log" 2>&1
echo [%date% %time%] exit LogRotate=%ERRORLEVEL% >> "%~dp0install.log"

schtasks /query /fo TABLE | findstr /i DARA >> "%~dp0install.log" 2>&1
echo [%date% %time%] === SELESAI === >> "%~dp0install.log"
echo.
echo  Hasil akhir (juga tersimpan di ops\install.log):
schtasks /query /fo TABLE | findstr /i DARA
echo.
pause
