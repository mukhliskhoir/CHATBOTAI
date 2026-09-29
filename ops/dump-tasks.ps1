$svc = New-Object -ComObject Schedule.Service
$svc.Connect('localhost')
$root = $svc.GetFolder('\')
$out = 'E:\filesharing\AI-RAG-RSMS\logs\task_diag.txt'
"=== diag $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Set-Content $out
foreach ($n in @('DARA-Chatbot-Boot','DARA-Chatbot-Health','DARA-Chatbot-LogRotate')) {
  try {
    $t = $root.GetTask($n)
    "--- $n : STATE=" + $t.State + " ENABLED=" + $t.Enabled + " ---" | Add-Content $out
    $t.Xml | Add-Content $out
  } catch { "--- $n : TIDAK ADA / GAGAL BACA: " + $_.Exception.Message | Add-Content $out }
}
'=== selesai ===' | Add-Content $out
Write-Host 'Selesai. File: E:\filesharing\AI-RAG-RSMS\logs\task_diag.txt'
