# install-cert.ps1 - pasang sertifikat Let's Encrypt ke XAMPP Apache lalu reload.
# Sumber: $HOME\.acme.sh\asik.rsmargono.go.id_ecc\fullchain.cer + .key
$ErrorActionPreference = "Stop"
$srcDir = Join-Path $env:HOME ".acme.sh/asik.rsmargono.go.id_ecc"
if (-not (Test-Path $srcDir)) {
  Write-Host "Belum ada sertifikat LE - jalankan issue-letsencrypt-dns01.ps1 dulu."
  exit 1
}
Copy-Item (Join-Path $srcDir "fullchain.cer") "E:\xampp\apache\conf\ssl.crt\dara-asik.crt" -Force
Copy-Item (Join-Path $srcDir "asik.rsmargono.go.id.key") "E:\xampp\apache\conf\ssl.key\dara-asik.key" -Force
& "E:\xampp\apache\bin\httpd.exe" -t
if ($LASTEXITCODE -ne 0) { Write-Host "configtest GAGAL - batalkan restart"; exit 1 }
Restart-Service Apache2.4
& "E:\xampp\apache\bin\openssl.exe" x509 -in "E:\xampp\apache\conf\ssl.crt\dara-asik.crt" -noout -issuer -dates
