# issue-letsencrypt-dns01.ps1 — sertifikat Let's Encrypt utk asik.rsmargono.go.id
# Metode: DNS-01 manual (TXT) — TIDAK perlu port 80/443 terbuka. Gratis.
# Prasyarat: acme.sh Windows (https://github.com/acmesh-official/acme.sh/wiki/How-to-install-on-Windows
#   atau git clone ke $HOME/acme.sh). Git bash: sh acme.sh --issue -d asik... --dns --yes-I-know-dns-manual-mode-enough-go-ahead-please
# Alur kerja (manual):
#   1. jalankan:  .\issue-letsencrypt-dns01.ps1 -Step order
#      -> acme.sh mencetak nilai TXT: _acme-challenge.asik.rsmargono.go.id
#   2. minta pengelola DNS rsmargono.id (ns1.rsmargono.id = 36.67.13.4, milik RS/vendor)
#      tambah record TXT: nama "_acme-challenge.asik" isi <nilai tadi> (TTL 300)
#   3. jalankan:  .\issue-letsencrypt-dns01.ps1 -Step issue   (setelah propagate, 5-15 mnt)
#   4. jalankan:  .\install-cert.ps1   (salin ke XAMPP + httpd -t + reload)
# Perpanjangan: ulangi 1-4 tiap <60 hari; alat bantu cek: .\check-cert.ps1
param([ValidateSet('order','issue')][string]$Step='order')
$domain='asik.rsmargono.go.id'
$acme="$HOME/acme.sh/acme.sh"
if (-not (Test-Path $acme)) { Write-Host "acme.sh belum ada di $HOME\acme.sh — install dulu (lihat komentar skrip)"; exit 1 }
if ($Step -eq 'order') {
  & sh $acme --issue -d $domain --dns --yes-I-know-dns-manual-mode-enough-go-ahead-please
} else {
  & sh $acme --renew -d $domain --yes-I-know-dns-manual-mode-enough-go-ahead-please --force
}
