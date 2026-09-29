# start-dara.ps1 — idempotent uvicorn starter (dipakai task DARA-Chatbot-Boot & watchdog)
# Aman dijalankan berulang: kalau port 8001 sudah hidup, tidak membuat proses baru.
$ErrorActionPreference = 'SilentlyContinue'
$root = 'E:\filesharing\AI-RAG-RSMS'
$logDir = Join-Path $root 'logs'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir | Out-Null }
$py  = Join-Path $root '.venv\Scripts\python.exe'
$wdlog = Join-Path $logDir 'watchdog.log'

function WLog([string]$m) {
    Add-Content -Path $wdlog -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m)
}

function Test-Port8001 {
    Get-NetTCPConnection -LocalPort 8001 -State Listen | Select-Object -First 1
}

$conn = Test-Port8001
if ($conn) {
    WLog ("start-dara: port 8001 sudah hidup (PID {0}) — tidak ada aksi" -f $conn.OwningProcess)
    exit 0
}

WLog 'start-dara: port 8001 kosong — menyalakan uvicorn'
$uvArgs = '-m','uvicorn','app.main:app','--host','0.0.0.0','--port','8001','--limit-concurrency','64','--backlog','128','--timeout-keep-alive','30','--no-server-header'
Start-Process -FilePath $py -ArgumentList $uvArgs -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'uvicorn_8001.out') -RedirectStandardError (Join-Path $logDir 'uvicorn_8001.err')

# tunggu sampai benar-benar listen (maks 60 detik) — catat hasilnya
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Port8001) { $ok = $true; break }
}
if ($ok) {
    $np = (Test-Port8001).OwningProcess
    WLog ("start-dara: uvicorn NAIK PID {0}" -f $np)
} else {
    WLog 'start-dara: *** GAGAL *** uvicorn tidak listening dalam 60 detik — cek uvicorn_8001.err'
}
