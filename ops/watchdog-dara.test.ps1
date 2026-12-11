# watchdog-dara.ps1 — penjaga uvicorn :8002, dijalankan tiap 1 menit oleh task DARA-Chatbot-Health
# Aturan keselamatan:
#  - TIDAK PERNAH menyentuh proses selain yang LISTENING di port 8002.
#  - Aksi restart hanya setelah 3x probe gagal berturut-turut (hindari panik saat DB blinker /
#    server sibuk — 29 Sep terbukti restart prematur justru memutus koneksi pasien).
#  - Cooldown: >=3 restart dalam 15 menit -> berhenti, tulis ALERT (bug kode tak akan sembuh oleh restart).
#  - Tidak membaca/menulis DB; hanya HTTP localhost + file log.
#  - P1-fix (01 Oct): timeout 5->30 dtk, proteksi warmup <10 mnt, ALERT tracking diperbaiki.
$ErrorActionPreference = 'SilentlyContinue'
$root  = 'E:\filesharing\AI-RAG-RSMS'
$logDir = Join-Path $root 'logs'
$wdlog  = Join-Path $logDir 'watchdog.log'
$stfile = Join-Path $logDir 'watchdog_state.json'

function WLog([string]$m) { Add-Content -Path $wdlog -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) }

# probe
$ok = $false
try {
    $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8002/health' -TimeoutSec 30 -UseBasicParsing
    if ($r.StatusCode -eq 200) { $ok = $true }
} catch { $ok = $false }

# state
$st = @{ fails = 0; restarts = @() }
if (Test-Path $stfile) { try { $st = Get-Content $stfile -Raw -Encoding UTF8 | ConvertFrom-Json } catch {} }

if ($ok) {
    $st.fails = 0
    $st.restarts = @($st.restarts | Where-Object { ([datetime]$_ -gt (Get-Date).AddMinutes(-15)) })
    $st | ConvertTo-Json -Compress | Set-Content $stfile -Encoding UTF8
    exit 0
}

$st.fails = [int]$st.fails + 1
WLog ("probe GAGAL {0}x berturut" -f $st.fails)

if ($st.fails -lt 3) {
    $st | ConvertTo-Json -Compress | Set-Content $stfile -Encoding UTF8
    exit 0
}

# --- sudah 2x gagal: boleh bertindak ---
$recent = @($st.restarts | Where-Object { ([datetime]$_ -gt (Get-Date).AddMinutes(-15)) })
if ($recent.Count -ge 3) {
    WLog '*** ALERT: 3+ restart dalam 15 menit — berhenti mencoba. Ini indikasi bug kode/config, cek uvicorn_8002.err dan panggil admin. ***'
    $st.fails = 0
    $st | ConvertTo-Json -Compress | Set-Content $stfile -Encoding UTF8
    exit 0
}

WLog 'restart: mematikan hanya proses yang listen di port 8002'
$conns = Get-NetTCPConnection -LocalPort 8002 -State Listen
$warmupCutoff = (Get-Date).AddMinutes(-10)
foreach ($c in $conns) {
    $procId = [int]$c.OwningProcess
    $pn = (Get-Process -Id $procId -EA SilentlyContinue).ProcessName
    if (-not $pn) { $pn = 'unknown' }
    if ($procId -ne 0 -and $pn -match 'python') {
        $procStart = (Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -EA SilentlyContinue).CreationDate
        $tooYoung = $false
        if ($procStart) {
            $procStartDt = [Management.ManagementDateTimeConverter]::ToDateTime($procStart)
            if ($procStartDt -gt $warmupCutoff) {
                $tooYoung = $true
                WLog ("  LEWAT PID {0} ({1}) — proses baru mulai {2}, masih masa warmup <10 mnt" -f $procId, $pn, $procStartDt.ToString('HH:mm:ss'))
            }
        }
        if (-not $tooYoung) {
            Stop-Process -Id $procId -Force
            WLog ("  kill PID {0} ({1})" -f $procId, $pn)
        }
    } else {
        WLog ("  LEWAT PID {0} ({1}) — bukan python, tidak disentuh" -f $procId, $pn)
    }
}
Start-Sleep -Seconds 2

# catat restart SEBELUM verifikasi, agar ALERT tetap jalan walau start gagal
$st.restarts = @(@($st.restarts | Where-Object { ([datetime]$_ -gt (Get-Date).AddMinutes(-15)) }) + (Get-Date))

# start ulang via starter yang sama
& (Join-Path $root 'ops\start-dara.ps1')

# verifikasi 15 detik
Start-Sleep -Seconds 15
try {
    $r2 = Invoke-WebRequest -Uri 'http://127.0.0.1:8002/health' -TimeoutSec 30 -UseBasicParsing
    if ($r2.StatusCode -eq 200) { WLog 'restart SUKSES — /health 200' } else { WLog ("restart: /health balas {0}" -f $r2.StatusCode) }
} catch { WLog 'restart: masih GAGAL setelah start ulang — tunggu siklus berikutnya' }

$st.fails = 0
$st.restarts = @(@($st.restarts | Where-Object { ([datetime]$_ -gt (Get-Date).AddMinutes(-15)) }) + (Get-Date))
# rotasi watchdog.log sendiri (jaga disk): potong >20MB
if ((Get-Item $wdlog -EA SilentlyContinue).Length -gt 20MB) {
    $tail = Get-Content $wdlog -Tail 500
    Set-Content $wdlog ("{0} [log dipotong, 500 baris terakhir dipertahankan]" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    Add-Content $wdlog $tail
}
$st | ConvertTo-Json -Compress | Set-Content $stfile -Encoding UTF8
