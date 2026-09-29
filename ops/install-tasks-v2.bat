@echo off
REM =========================================================================
REM install-tasks-v2.bat - DAFTARKAN ULANG 3 task DARA dari XML yang valid.
REM (v1 memakai schtasks /create polos dan menghasilkan XML yang ditolak
REM  API Task Scheduler; v2 memakai /xml sehingga bersih & terbaca GUI.)
REM CARA PAKAI: jalankan dari "Command Prompt (Run as administrator)":
REM   E:\filesharing\AI-RAG-RSMS\ops\install-tasks-v2.bat
REM =========================================================================
net session >nul 2>&1
if errorlevel 1 (
  echo ERROR: jalankan dari cmd Administrator seperti instruksi di chat.
  pause
  exit /b 1
)
set D=E:\filesharing\AI-RAG-RSMS\ops

schtasks /delete /tn "DARA-Chatbot-Boot" /f >> "%D%\install.log" 2>&1
schtasks /delete /tn "DARA-Chatbot-Health" /f >> "%D%\install.log" 2>&1
schtasks /delete /tn "DARA-Chatbot-LogRotate" /f >> "%D%\install.log" 2>&1

schtasks /create /tn "DARA-Chatbot-Boot" /xml "%D%\task-boot.xml" >> "%D%\install.log" 2>&1
echo Boot exit=%ERRORLEVEL% >> "%D%\install.log"
schtasks /create /tn "DARA-Chatbot-Health" /xml "%D%\task-health.xml" >> "%D%\install.log" 2>&1
echo Health exit=%ERRORLEVEL% >> "%D%\install.log"
schtasks /create /tn "DARA-Chatbot-LogRotate" /xml "%D%\task-logrotate.xml" >> "%D%\install.log" 2>&1
echo LogRotate exit=%ERRORLEVEL% >> "%D%\install.log"

echo.
echo Verifikasi (seharusnya TIDAK ada error XML lagi):
powershell -NoProfile -Command "foreach ($n in @('DARA-Chatbot-Boot','DARA-Chatbot-Health','DARA-Chatbot-LogRotate')) { try { $t=Get-ScheduledTask -TaskName $n -EA Stop; $i=$t|Get-ScheduledTaskInfo; Write-Host ($n + ' OK | state=' + $t.State + ' | next=' + $i.NextRunTime) } catch { Write-Host ($n + ' MASIH CACAT: ' + $_.Exception.Message) } }"
echo.
pause
