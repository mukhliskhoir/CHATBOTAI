# cek_dara_tasks_20261006.ps1 — read-only: status task DARA via dua jalur
$ErrorActionPreference = 'SilentlyContinue'
Write-Output "=== Get-ScheduledTask ==="
$t = Get-ScheduledTask -TaskName 'DARA-*'
if ($t) { $t | ForEach-Object { Write-Output ("{0} | State={1}" -f $_.TaskName, $_.State) } } else { Write-Output "(tidak ada / tidak terbaca)" }
Write-Output "=== Get-ScheduledTaskInfo (LastRun/LastResult/NextRun) ==="
$i = Get-ScheduledTaskInfo -TaskName 'DARA-Chatbot-Health'
if ($i) { Write-Output ("Health : Last={0} Result={1} Next={2}" -f $i.LastRunTime, $i.LastTaskResult, $i.NextRunTime) }
$i = Get-ScheduledTaskInfo -TaskName 'DARA-Chatbot-Boot'
if ($i) { Write-Output ("Boot   : Last={0} Result={1} Next={2}" -f $i.LastRunTime, $i.LastTaskResult, $i.NextRunTime) }
Write-Output "=== schtasks.exe langsung (grep DARA) ==="
$out = & schtasks.exe /query /fo CSV /v 2>&1 | Out-String
$lines = $out -split "`r?`n" | Where-Object { $_ -match 'DARA' }
if ($lines) { $lines | ForEach-Object { Write-Output $_.Substring(0, [Math]::Min(200, $_.Length)) } } else { Write-Output "schtasks CSV: TIDAK ADA baris DARA" }
