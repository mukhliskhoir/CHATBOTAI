# check-cert.ps1 — pantau sisa umur sertifikat DARA (jalankan mingguan / dari watchdog nanti)
$ErrorActionPreference='SilentlyContinue'
$lines = & 'E:\xampp\apache\bin\openssl.exe' x509 -in 'E:\xampp\apache\conf\ssl.crt\dara-asik.crt' -noout -enddate -issuer 2>&1
$end = ($lines | Select-String 'notAfter=(.*)').Matches[0].Groups[1].Value
$dt = [datetime]::Parse($end)
$sisa = ($dt - (Get-Date)).Days
$cn = if ($lines -match "Let's Encrypt") {'LE'} else {'self-signed'}
$warn = if ($sisa -lt 21) {' *** ALERT: SEGERA PERPANJANG SERTIFIKAT ***' } else {'' }
"cert=$cn sisa=$sisa hari exp=$($dt.ToString('yyyy-MM-dd'))$warn" | Tee-Object -Append -FilePath 'E:\filesharing\AI-RAG-RSMS\logs\cert-monitor.log'
