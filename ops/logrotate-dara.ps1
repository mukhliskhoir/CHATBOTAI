# logrotate-dara.ps1 — rotasi mingguan log DARA saja (bukan log project lain)
$ErrorActionPreference = 'SilentlyContinue'
$logDir = 'E:\filesharing\AI-RAG-RSMS\logs'
$arch   = Join-Path $logDir 'archive'
if (-not (Test-Path $arch)) { New-Item -ItemType Directory -Path $arch | Out-Null }
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'

foreach ($name in @('uvicorn_8001.out','uvicorn_8001.err','watchdog.log','chat_debug.log')) {
    $f = Join-Path $logDir $name
    if (-not (Test-Path $f)) { continue }
    $size = (Get-Item $f).Length
    if ($size -lt 5MB) { continue }  # hemat: potong hanya kalau besar
    # simpan 50.000 baris terakhir ke arsip, lalu coba kosongkan in-place
    Get-Content $f -Tail 50000 | Set-Content (Join-Path $arch ("{0}.$stamp.log" -f $name))
    try {
        Clear-Content $f
        Add-Content $f ("{0} [log dirotasi oleh logrotate-dara — arsip: archive\{1}.{2}.log]" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $name, $stamp)
    } catch {
        # file dipegang handle uvicorn: buat penanda, rotasi penuh terjadi saat restart berikutnya
        Add-Content (Join-Path $arch 'rotate-notes.log') ("{0} {1} sedang terkunci handle — arsip dibuat, truncation menunggu restart" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $name)
    }
}

# bersihkan arsip lebih dari 90 hari
Get-ChildItem $arch -Filter '*.log' | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-90) -and $_.Name -ne 'rotate-notes.log' } | Remove-Item -Force
Write-Output ("logrotate selesai {0}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
