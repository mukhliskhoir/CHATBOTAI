# issue-letsencrypt-dns01.ps1
# Sertifikat Let's Encrypt untuk asik.rsmargono.go.id - metode DNS-01 manual (TXT).
# Tidak perlu port 80/443 terbuka. Gratis.
# Prasyarat: acme.sh terpasang di $HOME\acme.sh (lihat wiki Windows acme.sh).
#   1. .\issue-letsencrypt-dns01.ps1 -Step order   -> catat nilai TXT yg dicetak
#   2. pengelola DNS rsmargono.id tambah TXT "_acme-challenge.asik" = <nilai> (TTL 300)
#   3. .\issue-letsencrypt-dns01.ps1 -Step issue    -> sertifikat terbit
#   4. .\install-cert.ps1                            -> pasang ke XAMPP + reload
# Perpanjangan: ulang 1-4 tiap < 60 hari. Cek umur: .\check-cert.ps1
param(
  [ValidateSet("order","issue")]
  [string]$Step = "order"
)
$domain = "asik.rsmargono.go.id"
$acme = Join-Path $HOME "acme.sh/acme.sh"
if (-not (Test-Path $acme)) {
  Write-Host "acme.sh belum ada di $HOME\acme.sh - install dulu (komentar di atas)."
  exit 1
}
if ($Step -eq "order") {
  & sh $acme --issue -d $domain --dns --yes-I-know-dns-manual-mode-enough-go-ahead-please
} else {
  & sh $acme --renew -d $domain --yes-I-know-dns-manual-mode-enough-go-ahead-please --force
}
