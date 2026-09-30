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

function Test-Port8002 {
    Get-NetTCPConnection -LocalPort 8002 -State Listen | Select-Object -First 1
}

$conn = Test-Port8002
if ($conn) {
    WLog ("start-dara: port 8002 sudah hidup (PID {0}) — tidak ada aksi" -f $conn.OwningProcess)
    exit 0
}

WLog 'start-dara: port 8002 kosong — menyalakan uvicorn (localhost-only)'
$uvArgs = '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8002','--limit-concurrency','64','--backlog','128','--timeout-keep-alive','30','--no-server-header'
Start-Process -FilePath $py -ArgumentList $uvArgs -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'uvicorn_8002.out') -RedirectStandardError (Join-Path $logDir 'uvicorn_8002.err')

# tunggu sampai benar-benar listen (maks 60 detik) — catat hasilnya
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Port8002) { $ok = $true; break }
}
if ($ok) {
    $np = (Test-Port8002).OwningProcess
    WLog ("start-dara: uvicorn NAIK PID {0}" -f $np)
} else {
    WLog 'start-dara: *** GAGAL *** uvicorn tidak listening dalam 60 detik — cek uvicorn_8002.err'
}
