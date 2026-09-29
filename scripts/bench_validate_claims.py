# Cek klaim "1-8 completion tokens" + waktu koneksi TCP (connect vs read)
import json, time, urllib.request, socket

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip(); break

def call(model, prompt, max_tokens):
    body = json.dumps({"model": model, "messages": [{"role":"user","content":prompt}], "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(BASE+"/chat/completions", data=body,
        headers={"Content-Type":"application/json","Authorization":"Bearer "+KEY})
    t0=time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        j=json.loads(r.read())
    t=time.perf_counter()-t0
    u=j.get("usage",{})
    return t, u.get("completion_tokens"), (j["choices"][0]["message"]["content"] or "")[:60]

print("--- completion tokens (klaim: 1-8 token):")
for m,mt in [("COMBO-REWRITE",300),("COMBO-ANSWER",500),("COMBORSMS",500)]:
    t,ct,c = call(m,"kalau biaya naik kelas dari kelas 2 ke kelas 1?",mt)
    print(f"  {m}: completion_tokens={ct} total_time={t:.2f}s content='{c}'")

print("--- TCP connect time (klaim butuh connect timeout 3s):")
for i in range(5):
    t0=time.perf_counter(); s=socket.create_connection(("182.168.2.50",20128),timeout=10); dt=time.perf_counter()-t0; s.close()
    print(f"  connect {i+1}: {dt*1000:.1f} ms")
