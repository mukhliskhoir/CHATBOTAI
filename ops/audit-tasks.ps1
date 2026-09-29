$out = 'E:\filesharing\AI-RAG-RSMS\logs\task-audit.txt'
"=== audit $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Set-Content $out
Get-ScheduledTask -TaskName 'DARA*' -EA SilentlyContinue | ForEach-Object {
    $i = $_ | Get-ScheduledTaskInfo
    $t = $_
    "TASK: $($t.TaskName)" | Add-Content $out
"  State       : $($t.State)" | Add-Content $out
"  RunAsUser   : $($t.Principal.UserId)" | Add-Content $out
"  Trigger     : $($_.Triggers[0].CimClass.CimClassName) $($_.Triggers[0].StartBoundary)" | Add-Content $out
"  Action      : $($t.Actions[0].Execute) $($t.Actions[0].Arguments)" | Add-Content $out
"  LastRun     : $($i.LastRunTime)  Result=$($i.LastTaskResult)" | Add-Content $out
"  NextRun     : $($i.NextRunTime)" | Add-Content $out
}
'--- uvicorn ---' | Add-Content $out
(Get-NetTCPConnection -LocalPort 8001 -State Listen | Select-Object -First 1 | ForEach-Object { "PID listen 8001: $($_.OwningProcess)  nama: $((Get-Process -Id $_.OwningProcess).ProcessName)" }) | Add-Content $out
'--- task whatsappReminder (harus utuh, 7 kirim*) ---' | Add-Content $out
(Get-ScheduledTask | Where-Object TaskName -like '*kirim*' | ForEach-Object { $_.TaskName }) | Add-Content $out
'=== selesai ===' | Add-Content $out
