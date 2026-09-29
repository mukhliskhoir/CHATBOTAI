$errs=0
foreach($f in @('ops/register-tasks.ps1')){
 $t=$null;$pe=$null
 [System.Management.Automation.Language.Parser]::ParseFile("E:\filesharing\AI-RAG-RSMS\$f",[ref]$t,[ref]$pe)|Out-Null
 if($pe.Count -gt 0){$errs++; Write-Host "ERROR $f"; $pe|%{Write-Host $_.Message}}else{Write-Host "OK $f"}}
 if($errs -eq 0){Write-Host 'VALID'}else{exit 1}
