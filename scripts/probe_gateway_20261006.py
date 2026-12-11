# probe_gateway_20261006.py — diagnosis gateway OmniRoute (embedding + LLM)
# Pakai openai SDK (jalur persis seperti app) + urllib stdlib (cek mentah HTTP).
# Read-only: hanya HTTP call + timing, tidak menyentuh DB/kode produksi.
import os, time, json, urllib.request, urllib.error
from dotenv import load_dotenv
from openai import OpenAI, APIStatusError, APIConnectionError, APITimeoutError

ENV = os.path.join(os.path.dirname(__file__), "..", ".env")
load_dotenv(ENV)

BASE   = os.getenv("EMBEDDING_BASE_URL", "")
EKEY   = os.getenv("EMBEDDING_API_KEY", "")
RKEY   = os.getenv("ROUTER_API_KEY", "")
EMODEL = os.getenv("EMBEDDING_MODEL", "")
RMODEL = os.getenv("ROUTER_MODEL", "")
RWMODEL= os.getenv("REWRITE_MODEL", "")
FBMODEL= os.getenv("ROUTER_FALLBACK_MODEL", "")

def mask(k):
    return (k[:4] + "..." + k[-4:]) if k and len(k) > 10 else ("(kosong)" if not k else k)

def scrub(s):
    s = str(s)
    for k in (EKEY, RKEY):
        if k: s = s.replace(k, mask(k))
    return s

print(f"BASE    = {BASE}")
print(f"EKEY    = {mask(EKEY)}")
print(f"RKEY    = {mask(RKEY)} (RKEY==EKEY: {RKEY == EKEY})")
print(f"EMODEL  = {EMODEL}   RMODELS: {RMODEL} | {RWMODEL} | {FBMODEL}")
print("-" * 70)

# ---------- 0. reachable? (urllib mentah, tanpa auth) ----------
def raw_get(url, timeout=8):
    try:
        t0 = time.time()
        req = urllib.request.Request(url, headers={"Authorization": ""})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(400).decode("utf-8", "replace")
            return f"HTTP {r.status} ({time.time()-t0:.2f}s) {body[:200]!r}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code} ({e.reason}) body={e.read(200).decode('utf-8','replace')!r}"
    except Exception as e:
        return f"GAGAL {type(e).__name__}: {scrub(e)}"

root = BASE.rsplit("/v1", 1)[0]
print("[0] GET root        :", raw_get(root + "/"))
print("[0] GET /v1/models  :", raw_get(BASE + "/models"))

# ---------- 1. embedding via openai SDK (persis jalur app) ----------
emb = OpenAI(base_url=BASE, api_key=EKEY, timeout=15.0, max_retries=0)
t0 = time.time()
try:
    r = emb.embeddings.create(model=EMODEL, input="jam besuk rawat inap")
    print(f"[1] embedding {EMODEL!r}: OK ({time.time()-t0:.2f}s) dim={len(r.data[0].embedding)} model={r.model!r}")
except APIStatusError as e:
    print(f"[1] embedding: HTTP {e.status_code} ({time.time()-t0:.2f}s) body={scrub(str(e.body))[:300]!r}")
except (APIConnectionError, APITimeoutError) as e:
    print(f"[1] embedding: NETWORK {type(e).__name__} ({time.time()-t0:.2f}s) {scrub(e)}")
except Exception as e:
    print(f"[1] embedding: {type(e).__name__} {scrub(e)[:300]}")

# ---------- 2. embedding dengan RKEY (bedakah kredensial?) ----------
if RKEY != EKEY:
    emb2 = OpenAI(base_url=BASE, api_key=RKEY, timeout=15.0, max_retries=0)
    t0 = time.time()
    try:
        r = emb2.embeddings.create(model=EMODEL, input="tes")
        print(f"[2] embedding (RKEY): OK ({time.time()-t0:.2f}s)")
    except Exception as e:
        print(f"[2] embedding (RKEY): {type(e).__name__} {scrub(e)[:250]}")

# ---------- 3. LLM chat — ketiga model berurutan ----------
chat = OpenAI(base_url=BASE, api_key=RKEY, timeout=20.0, max_retries=0)
for label, mdl in [("COMBO-ANSWER", RMODEL), ("COMBO-REWRITE", RWMODEL), ("COMBORSMS (fallback)", FBMODEL)]:
    t0 = time.time()
    try:
        r = chat.chat.completions.create(
            model=mdl, temperature=0, max_tokens=64,
            messages=[{"role": "user", "content": "Satu kata saja: warna langit siang hari?"}])
        c = r.choices[0].message.content
        fr = r.choices[0].finish_reason
        print(f"[3] {label}: OK ({time.time()-t0:.2f}s) finish={fr} content={scrub(c)[:100]!r}")
    except Exception as e:
        print(f"[3] {label}: {type(e).__name__} ({time.time()-t0:.2f}s) {scrub(e)[:300]}")

# ---------- 4. nama embedding alternatif (kalau provider ganti slug) ----------
for alt in ["gemini-embedding-001", "text-embedding-3-small", "gemini/gemini-embedding-001", "embedding-001"]:
    t0 = time.time()
    try:
        r = emb.embeddings.create(model=alt, input="tes")
        print(f"[4] {alt!r}: OK ({time.time()-t0:.2f}s) dim={len(r.data[0].embedding)}")
    except APIStatusError as e:
        print(f"[4] {alt!r}: HTTP {e.status_code} {scrub(str(e.body))[:160]!r}")
    except Exception as e:
        print(f"[4] {alt!r}: {type(e).__name__} {scrub(e)[:160]}")

print("-" * 70)
print("selesai")
