# install-le.ps1 — pasang sertifikat Let's Encrypt (hasil le-dns01.ps1) ke Apache vhost :8001.
# Sumber : E:\filesharing\AI-RAG-RSMS\ops\tls\le-state\dara-asik.fullchain.cer + dara.key
# Backup : cert self-signed lama disimpan sebagai *.selfsigned.bak (bisa undo).
$ErrorActionPreference = "Stop"
$st  = "E:\filesharing\AI-RAG-RSMS\ops\tls\le-state"
$crt = "E:\xampp\apache\conf\ssl.crt\dara-asik.crt"
$key = "E:\xampp\apache\conf\ssl.key\dara-asik.key"

if (-not (Test-Path "$st\dara-asik.fullchain.cer")) {
  Write-Host "Sertifikat belum ada - jalankan TLS-2-finish-cert.bat dulu."; exit 1
}
if (Test-Path $crt) { Copy-Item $crt "$crt.selfsigned.bak" -Force }
if (Test-Path $key) { Copy-Item $key "$key.selfsigned.bak" -Force }

Copy-Item "$st\dara-asik.fullchain.cer" $crt -Force
Copy-Item "$st\dara.key"                 $key -Force

& "E:\xampp\apache\bin\httpd.exe" -t
if ($LASTEXITCODE -ne 0) {
  Write-Host "configtest GAGAL - kembalikan backup, restart dibatalkan."
  if (Test-Path "$crt.selfsigned.bak") { Copy-Item "$crt.selfsigned.bak" $crt -Force }
  if (Test-Path "$key.selfsigned.bak") { Copy-Item "$key.selfsigned.bak" $key -Force }
  exit 1
}
Restart-Service Apache2.4
Start-Sleep 3
& "E:\xampp\apache\bin\openssl.exe" x509 -in $crt -noout -issuer -dates
Write-Host "=== SELESAI. Cek: https://asik.rsmargono.go.id:7171/chatbot/ (tanpa warning) ==="
