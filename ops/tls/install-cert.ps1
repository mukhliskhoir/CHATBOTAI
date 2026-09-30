# install-cert.ps1 — pasang hasil Let's Encrypt ke XAMPP Apache + reload (butuh admin)
# Sumber: $HOME/.acme.sh/asik.rsmargono.go.id_ecc/{fullchain.cer,asik.rsmargono.go.id.key}
$ErrorActionPreference='Stop'
if (-not (Test-Path "$env:HOME\.acme.sh\asik.rsmargono.go.id_ecc")) { Write-Host "belum ada sertifikat LE — jalankan issue-letsencrypt-dns01.ps1 dulu"; exit 1 }
Copy-Item "$env:HOME\.acme.sh\asik.rsmargono.go.id_ecc\fullchain.cer" 'E:\xampp\apache\conf\ssl.crt\dara-asik.crt' -Force
Copy-Item "$env:HOME\.acme.sh\asik.rsmargono.go.id_ecc\asik.rsmargono.go.id.key" 'E:\xampp\apache\conf\ssl.key\dara-asik.key' -Force
# LE chain sudah termasuk root cross-sign di fullchain — tidak perlu SSLCertificateChainFile
& 'E:\xampp\apache\bin\httpd.exe' -t
if ($LASTEXITCODE -ne 0) { Write-Host 'configtest GAGAL — cert tidak dipasang'; exit 1 }
Restart-Service Apache2.4
& 'E:\xampp\apache\bin\openssl.exe' x509 -in 'E:\xampp\apache\conf\ssl.crt\dara-asik.crt' -noout -issuer -dates
