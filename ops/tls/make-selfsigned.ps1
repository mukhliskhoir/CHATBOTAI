# make-selfsigned.ps1 — sertifikat sementara utk jembatan TLS DARA (:8001)
# Dipakai SAMPAI sertifikat Let's Encrypt DNS-01 terbit. Jalan tanpa admin.
$ErrorActionPreference = 'Stop'
$openssl = 'E:\xampp\apache\bin\openssl.exe'
$crt = 'E:\xampp\apache\conf\ssl.crt\dara-asik.crt'
$key = 'E:\xampp\apache\conf\ssl.key\dara-asik.key'
Set-Location 'E:\xampp\apache\conf'
$env:OPENSSL_CONF = 'E:\xampp\apache\conf\openssl.cnf'
& $openssl req -x509 -nodes -newkey rsa:2048 -days 365 `
  -keyout $key -out $crt `
  -subj "/CN=asik.rsmargono.go.id" `
  -addext "subjectAltName=DNS:asik.rsmargono.go.id"
if ($LASTEXITCODE -ne 0) { Write-Host "GAGAL openssl ($LASTEXITCODE)"; exit 1 }
Write-Host "self-signed OK:"; & $openssl x509 -in $crt -noout -subject -dates
