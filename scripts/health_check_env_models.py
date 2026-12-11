"""Cek kesehatan 4 setelan .env: EMBEDDING_BASE_URL, ROUTER_BASE_URL,
EMBEDDING_MODEL gemini/gemini-embedding-2 (dim 1536 spt produksi),
ROUTER_MODEL/AI_CHAT_MODEL COMBO-ANSWER. Read-only, hanya panggilan API."""
import json, time, statistics, urllib.request

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()

def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "***" + KEY})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.loads(r.read())
    return time.perf_counter() - t0, j

print("== EMBEDDING gemini/gemini-embedding-2 (dimensions=1536, sama dgn kode produksi) ==")
et = []
for q in ["kalau biaya naik kelas dari kelas 2 ke kelas 1?", "jam besuk",
          "pendaftaran bpjs", "lokasi poli gigi", "surat rekam medis"]:
    t, j = post("/embeddings", {"model": "gemini/gemini-embedding-2", "input": q, "dimensions": 1536})
    v = j["data"][0]["embedding"]
    et.append(t)
    print(f"  {t:5.2f}s  dim={len(v)}  ok={len(v)==1536 and v[0]!=0}  '{q[:38]}'")
print(f"  -> median={statistics.median(et):.2f}s max={max(et):.2f}s")

print("== CHAT COMBO-ANSWER (ROUTER_MODEL; AI_CHAT_MODEL=baris sama) ==")
ct = []
for q in ["Apa itu rawat jalan?", "Jam berapa pelayanan farmasi?", "Di mana pendaftaran?"]:
    t, j = post("/chat/completions", {"model": "COMBO-ANSWER",
        "messages": [{"role": "user", "content": q}], "max_tokens": 150})
    ch = j["choices"][0]
    ct.append(t)
    print(f"  {t:5.2f}s  finish={ch['finish_reason']:<6} upstream={j.get('model')}  '{ch['message']['content'][:60]}'")
print(f"  -> median={statistics.median(ct):.2f}s max={max(ct):.2f}s")
