# restart-dara.ps1 — matikan uvicorn :8002 (butuh admin), biarkan watchdog task menyalakan ulang
$ErrorActionPreference = 'SilentlyContinue'
$c = Get-NetTCPConnection -LocalPort 8002 -State Listen | Select-Object -First 1
if ($c) {
    Stop-Process -Id $c.OwningProcess -Force
    Write-Host ("PID {0} dimatikan — watchdog task akan menyalakan ulang ≤ 2-3 menit" -f $c.OwningProcess)
} else {
    Write-Host "port 8002 kosong — tidak ada yang dimatikan"
}
$ok = $false
for ($i = 0; $i -lt 150; $i++) {
    Start-Sleep -Seconds 2
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8002/health' -TimeoutSec 4 -UseBasicParsing
        if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch {}
}
if ($ok) {
    $np = (Get-NetTCPConnection -LocalPort 8002 -State Listen | Select-Object -First 1).OwningProcess
    Write-Host ("SELESAI — uvicorn hidup lagi PID {0} dengan kode baru" -f $np)
} else { Write-Host 'MELEWAT 5 MENIT BELUM HIDUP — jalankan: schtasks /run /tn "DARA-Chatbot-Boot"' }
