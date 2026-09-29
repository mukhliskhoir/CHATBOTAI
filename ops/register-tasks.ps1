# register-tasks.ps1 — daftarkan 3 task DARA via cmdlet native (bukan schtasks/XML)
# Jalankan sebagai Administrator. Tidak menyentuh task lain.
$ErrorActionPreference = 'Continue'
$root = 'E:\filesharing\AI-RAG-RSMS'
$log  = Join-Path $root 'ops\install.log'
function L($m) { Add-Content $log ("{0} [v3] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) }

L '=== v3 Register-ScheduledTask mulai ==='

$actBoot = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}\ops\start-dara.ps1"' -f $root)
$actHealth = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}\ops\watchdog-dara.ps1"' -f $root)
$actRotate = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "{0}\ops\logrotate-dara.ps1"' -f $root)

$trgBoot = New-ScheduledTaskTrigger -AtStartup
$trgHealth = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 1)
$trgRotate = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At '03:30'

$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

$pri = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest

# hapus task lama jika masih ada (stderr di dalam cmd => tidak mengganggu PS)
foreach ($n in @('DARA-Chatbot-Boot','DARA-Chatbot-Health','DARA-Chatbot-LogRotate')) {
    cmd /c "schtasks /delete /tn `"$n`" /f >nul 2>&1"
    L "bersih-bersih lama $n (normal jika tidak ada)"
}

try {
Register-ScheduledTask -TaskName 'DARA-Chatbot-Boot' -Trigger $trgBoot -Action $actBoot -Settings $set -Principal $pri -Description 'DARA chatbot RSMS - start uvicorn :8001 saat mesin nyala' -EA Stop | Out-Null
L 'Boot registered'
} catch { L "Boot register GAGAL: $($_.Exception.Message)" }
try {
Register-ScheduledTask -TaskName 'DARA-Chatbot-Health' -Trigger $trgHealth -Action $actHealth -Settings $set -Principal $pri -Description 'DARA chatbot RSMS - watchdog tiap 1 menit' -EA Stop | Out-Null
L 'Health registered'
} catch { L "Health register GAGAL: $($_.Exception.Message)" }
try {
Register-ScheduledTask -TaskName 'DARA-Chatbot-LogRotate' -Trigger $trgRotate -Action $actRotate -Settings $set -Principal $pri -Description 'DARA chatbot RSMS - rotasi log mingguan' -EA Stop | Out-Null
L 'LogRotate registered'
} catch { L "LogRotate register GAGAL: $($_.Exception.Message)" }

# verifikasi baca-balik
foreach ($n in @('DARA-Chatbot-Boot','DARA-Chatbot-Health','DARA-Chatbot-LogRotate')) {
    try {
        $t = Get-ScheduledTask -TaskName $n
        $i = $t | Get-ScheduledTaskInfo
        Write-Host ("{0} OK | state={1} | user={2} | next={3}" -f $n, $t.State, $t.Principal.UserId, $i.NextRunTime)
        L "$n verify OK state=$($t.State)"
    } catch {
        Write-Host ("{0} GAGAL DIBACA: {1}" -f $n, $_.Exception.Message)
        L "$n verify GAGAL"
    }
}
L '=== v3 selesai ==='
