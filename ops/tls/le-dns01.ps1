# le-dns01.ps1 — klien ACME Let's Encrypt DNS-01 murni PowerShell (tanpa acme.sh/MSYS)
# Gratis. Tidak menyentuh layanan lain. Domain: asik.rsmargono.go.id
# Pakail: .\le-dns01.ps1 -Stage prepare   -> cetak record TXT utk DNS
#         .\le-dns01.ps1 -Stage finish    -> setelah TXT dipasang & terdeteksi, terbitkan cert
param([ValidateSet('prepare','finish')][string]$Stage='prepare')
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$dir     = 'https://acme-v02.api.letsencrypt.org/directory'
$domain  = 'asik.rsmargono.go.id'
$state   = 'E:\filesharing\AI-RAG-RSMS\ops\tls\le-state'
$acctKey = Join-Path $state 'account.key'
$domKey  = Join-Path $state 'dara.key'
$ossl    = 'E:\xampp\apache\bin\openssl.exe'
$env:OPENSSL_CONF = 'E:\xampp\apache\conf\openssl.cnf'
New-Item -ItemType Directory -Force -Path $state | Out-Null
$tmp = 'C:\Users\WaBussines\AppData\Local\Temp\lework'
New-Item -ItemType Directory -Force -Path $tmp | Out-Null

function B64UrlBytes([byte[]]$b){
  [Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_')
}
function B64UrlStr([string]$s){ B64UrlBytes ([Text.Encoding]::UTF8.GetBytes($s)) }
function OsslFile([string]$file){
  # baca file -> bytes
  [IO.File]::ReadAllBytes($file)
}
function Sha256File([string]$file){
  $out = "$file.sha"
  & $ossl dgst -sha256 -binary -out $out $file | Out-Null
  OsslFile $out
}
$script:nonce = $null
function ApiPost([string]$url,[string]$payloadJson,[string]$jwkJson){
  $protected = if ($jwkJson) { B64UrlStr ('{"alg":"RS256","jwk":'+$jwkJson+'}') }
               else { B64UrlStr ('{"alg":"RS256","kid":"'+$script:kid+'","nonce":"'+$script:nonce+'","url":"'+$url+'"}') }
  $payload = if ($null -ne $payloadJson) { B64UrlStr $payloadJson } else { '' }
  $msg = "$protected.$payload"
  $msgFile = "$tmp\msg.bin"; [IO.File]::WriteAllBytes($msgFile,[Text.Encoding]::UTF8.GetBytes($msg))
  $sigFile = "$tmp\sig.bin"
  & $ossl dgst -sha256 -sign $acctKey -out $sigFile $msgFile | Out-Null
  $sig = B64UrlBytes (OsslFile $sigFile)
  $jws = '{"protected":"'+$protected+'","payload":"'+$payload+'","signature":"'+$sig+'"}'
  try {
    $r = Invoke-WebRequest -Uri $url -Method Post -Body $jws -ContentType 'application/jose+json' -UseBasicParsing
  } catch [System.Net.WebException] {
    $resp = $_.Exception.Response
    if ($resp.Headers['Replay-Nonce']) { $script:nonce = $resp.Headers['Replay-Nonce'] }
    $sr = New-Object IO.StreamReader($resp.GetResponseStream())
    throw "ACME error $($resp.StatusCode): $($sr.ReadToEnd())"
  }
  if ($r.Headers['Replay-Nonce']) { $script:nonce = $r.Headers['Replay-Nonce'] }
  if ($r.Content) { $r.Content } else { '' }
}

# ---------- Stage prepare ----------
if ($Stage -eq 'prepare') {
  if (-not (Test-Path $acctKey)) { & $ossl genrsa -out $acctKey 2048 | Out-Null }
  if (-not (Test-Path $domKey))  { & $ossl genrsa -out $domKey  2048 | Out-Null }
  # JWK akun
  $txt = (& $ossl rsa -in $acctKey -noout -text) -join ' '
  $modRaw = $txt.Substring($txt.IndexOf('Modulus:')+8)
  $modRaw = $modRaw.Substring(0, $modRaw.IndexOf('publicExponent'))
  $modHex = ($modRaw -replace '[^0-9a-fA-F]','')
  $modBytes = [byte[]] -split ($modHex -replace '(..)','$1 ')
  if ($modBytes[0] -eq 0) { $modBytes = $modBytes[1..($modBytes.Count-1)] }
  $nB64 = B64UrlBytes $modBytes
  $jwk = '{"e":"AQAB","kty":"RSA","n":"'+$nB64+'"}'
  # directory + nonce
  $d = (Invoke-WebRequest $dir -UseBasicParsing).Content | ConvertFrom-Json
  $script:nonce = (Invoke-WebRequest -Uri $d.newNonce -Method Head -UseBasicParsing).Headers['Replay-Nonce']
  # akun
  $null = ApiPost $d.newAccount ('{"termsOfServiceAgreed":true,"contact":["mailto:it@rsmargono.go.id"]}') $jwk
  # ambil kid dari header Location via POST onlyReturnExisting (manual, tanpa exception wrapper)
  $req = [Net.HttpWebRequest]::Create($d.newAccount); $req.Method='POST'; $req.ContentType='application/jose+json'
  $protected = B64UrlStr ('{"alg":"RS256","jwk":'+$jwk+'}')
  $payload = B64UrlStr ('{"termsOfServiceAgreed":true,"contact":["mailto:it@rsmargono.go.id"],"onlyReturnExisting":true}')
  [IO.File]::WriteAllBytes("$tmp\msg.bin",[Text.Encoding]::UTF8.GetBytes("$protected.$payload"))
  & $ossl dgst -sha256 -sign $acctKey -out "$tmp\sig.bin" "$tmp\msg.bin" | Out-Null
  $sig = B64UrlBytes (OsslFile "$tmp\sig.bin")
  $body = '{"protected":"'+$protected+'","payload":"'+$payload+'","signature":"'+$sig+'"}'
  $req.Headers.Add('Replay-Nonce',$script:nonce)
  $sw = $req.GetRequestStream(); $sw.Write([Text.Encoding]::UTF8.GetBytes($body)); $sw.Close()
  $resp = $req.GetResponse()
  $script:kid = $resp.ResponseUri.ToString()
  $script:nonce = $resp.Headers['Replay-Nonce']
  $resp.Close()
  Write-Host "KID: $($script:kid)"
  $order = ApiPost $d.newOrder ('{"identifiers":[{"type":"dns","value":"'+$domain+'"}]}') $null | ConvertFrom-Json
  # authz
  $authz = ApiPost $order.authorizations[0] '' $null | ConvertFrom-Json
  $ch = $authz.challenges | Where-Object { $_.type -eq 'dns-01' }
  # thumbprint
  $tpFile = "$tmp\tp.json"; [IO.File]::WriteAllBytes($tpFile,[Text.Encoding]::UTF8.GetBytes($jwk))
  $tp = B64UrlBytes (Sha256File $tpFile)
  $keyAuth = "$($ch.token).$tp"
  $kf = "$tmp\ka.bin"; [IO.File]::WriteAllBytes($kf,[Text.Encoding]::UTF8.GetBytes($keyAuth))
  $txtVal = B64UrlBytes (Sha256File $kf)
  # simpan state
  $st = @{ orderUrl=$order._url; challengeUrl=$ch.url; txtValue=$txtVal; kid=$script:kid } | ConvertTo-Json
  Set-Content -Path "$state\state.json" -Value $st -Encoding ASCII
  Write-Host ''
  Write-Host '=== PASANG RECORD INI DI DNS rsmargono.go.id ==='
  Write-Host "  Name  : _acme-challenge.$domain"
  Write-Host "  Type  : TXT"
  Write-Host "  Value : $txtVal"
  Write-Host "  TTL   : 300"
  Write-Host '================================================='
  Write-Host 'Setelah terpasang (cek: nslookup -type=TXT), jalankan: .\le-dns01.ps1 -Stage finish'
  $txtVal | Set-Content "$state\txt-value.txt"
  exit 0
}

# ---------- Stage finish ----------
if ($Stage -eq 'finish') {
  $st = Get-Content "$state\state.json" -Raw | ConvertFrom-Json
  $script:kid = $st.kid
  # cek DoH
  $doh = "https://dns.google/resolve?name=_acme-challenge.$domain&type=TXT"
  $found = $false
  for ($i=0; $i -lt 10; $i++) {
    try {
      $j = (Invoke-WebRequest $doh -UseBasicParsing).Content | ConvertFrom-Json
      foreach ($a in $j.Answer) { if ($a.data -match [regex]::Escape($st.txtValue)) { $found = $true; break } }
    } catch {}
    if ($found) { break }
    Write-Host "TXT belum terlihat ($i/10), tunggu 20 dtk..."; Start-Sleep 20
  }
  if (-not $found) { throw 'Record TXT belum terdeteksi publik. Periksa DNS lalu ulangi -Stage finish.' }
  Write-Host 'TXT terdeteksi. Verifikasi challenge...'
  $d = (Invoke-WebRequest $dir -UseBasicParsing).Content | ConvertFrom-Json
  $script:nonce = (Invoke-WebRequest -Uri $d.newNonce -Method Head -UseBasicParsing).Headers['Replay-Nonce']
  $null = ApiPost $st.challengeUrl '' $null
  # poll order
  $order = $null
  for ($i=0; $i -lt 12; $i++) {
    $order = ApiPost $st.orderUrl '' $null | ConvertFrom-Json
    Write-Host "order status: $($order.status)"
    if ($order.status -eq 'ready') { break }
    if ($order.status -eq 'invalid') { throw 'Order invalid — cek TXT/' }
    Start-Sleep 5
  }
  # CSR (DER) dari domain key
  $csrPem = "$tmp\dara.csr.pem"; $csrDer = "$tmp\dara.csr.der"
  & $ossl req -new -key $domKey -out $csrPem -subj "/CN=$domain" | Out-Null
  & $ossl req -in $csrPem -outform DER -out $csrDer | Out-Null
  $csrB64 = B64UrlBytes (OsslFile $csrDer)
  $fin = ApiPost $order.finalize ('{"order":"'+$st.orderUrl+'","csr":"'+$csrB64+'"}') $null | ConvertFrom-Json
  for ($i=0; $i -lt 12; $i++) {
    $o2 = ApiPost $st.orderUrl '' $null | ConvertFrom-Json
    if ($o2.status -eq 'valid') { break }
    Write-Host "menunggu sertifikat ($($o2.status))..."; Start-Sleep 5
  }
  if ($o2.status -ne 'valid') { throw "Order tidak valid: $($o2.status)" }
  $certPem = ApiPost $o2.certificate '' $null
  Set-Content -Path "$state\dara-asik.fullchain.cer" -Value $certPem -Encoding ASCII
  Write-Host '=== SERTIFIKAT TERBIT ==='
  Write-Host "Fullchain : $state\dara-asik.fullchain.cer"
  Write-Host "Domain key: $domKey"
  Write-Host 'Langkah berikutnya: klik ganda Pasang-sertifikat-LE.bat (UAC)'
  exit 0
}
