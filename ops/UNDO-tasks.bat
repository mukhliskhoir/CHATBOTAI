@echo off
REM =========================================================================
REM UNDO-tasks.bat - LEPAS task chatbot DARA saja.
REM Task whatsappReminder dan service lain TIDAK tersentuh.
REM Jalankan "Run as administrator".
REM =========================================================================
net session >nul 2>&1
if errorlevel 1 (
  echo Meminta izin administrator (klik Yes pada popup Windows)...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b 0
)
schtasks /delete /tn "DARA-Chatbot-Boot" /f
schtasks /delete /tn "DARA-Chatbot-Health" /f
schtasks /delete /tn "DARA-Chatbot-LogRotate" /f
echo.
echo  Task DARA dilepas. uvicorn yang sedang jalan TIDAK dimatikan.
echo  Untuk mengembalikan uvicorn ke cara lama: jalankan start-server.bat
echo  atau: powershell -Command "Start-Process 'E:\filesharing\AI-RAG-RSMS\.venv\Scripts\python.exe' -ArgumentList '-m','uvicorn','app.main:app','--host','0.0.0.0','--port','8001' -WorkingDirectory 'E:\filesharing\AI-RAG-RSMS' -WindowStyle Hidden"
pause
