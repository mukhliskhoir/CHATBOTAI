# Read-only: status task DARA + state watchdog
$t = Get-ScheduledTask -TaskName 'DARA-Chatbot-Health' -ErrorAction SilentlyContinue
if ($t) {
    $i = $t | Get-ScheduledTaskInfo
    Write-Host ("State={0} LastRun={1} Result={2} NextRun={3}" -f $t.State, $i.LastRunTime, $i.LastTaskResult, $i.NextRunTime)
} else {
    Write-Host "TASK TIDAK TERBACA/ditemukan dari sesi ini"
}
Write-Host ("state-file mtime: {0}" -f (Get-Item 'E:\filesharing\AI-RAG-RSMS\logs\watchdog_state.json').LastWriteTime)
Write-Host ("now: {0}" -f (Get-Date))
