"""Cek apakah Ollama terpasang & aktif di mesin OmniRoute (182.168.2.50).
Read-only: probe port umum Ollama + daftar model via /api/tags + tes model ollama/* di OmniRoute."""
import json, socket, time, urllib.request

HOST = "182.168.2.50"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()

# 1. Port umum Ollama
for port in (11434, 11435):
    t0 = time.perf_counter()
    try:
        s = socket.create_connection((HOST, port), timeout=3)
        ms = (time.perf_counter() - t0) * 1000
        print(f"TCP {HOST}:{port} TERBUKA ({ms:.0f} ms)")
        s.close()
    except Exception as e:
        print(f"TCP {HOST}:{port} tertutup/tidak terjawab: {type(e).__name__}")

# 2. API native Ollama
for path in ("/api/version", "/api/tags"):
    try:
        with urllib.request.urlopen(f"http://{HOST}:11434{path}", timeout=5) as r:
            d = json.loads(r.read())
            if path == "/api/version":
                print("/api/version:", d)
            else:
                models = d.get("models", [])
                print(f"/api/tags: {len(models)} model terpasang di Ollama:")
                for m in models[:25]:
                    print("   -", m.get("name"), "|", m.get("size", 0) // 10**6, "MB |", (m.get("details", {}) or {}).get("family"))
    except Exception as e:
        print(f"{path}: GAGAL {type(e).__name__}: {str(e)[:80]}")

# 3. Model ollama/* lewat OmniRoute (route OpenAI-compatible)
try:
    req = urllib.request.Request(f"http://{HOST}:20128/v1/models",
        headers={"Authorization": "***" + KEY})
    with urllib.request.urlopen(req, timeout=10) as r:
        ids = [m["id"] for m in json.loads(r.read())["data"] if m["id"].startswith("ollama/")]
    print("ollama/* ter-expose OmniRoute:", ids)
    for mid in ids:
        for ep, body in [
            (f"http://{HOST}:11434/api/chat", {"model": mid.split("/", 1)[1], "messages": [{"role": "user", "content": "sebut 1 kata"}], "stream": False}),
        ]:
            t0 = time.perf_counter()
            try:
                rq = urllib.request.Request(ep, data=json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(rq, timeout=30) as r:
                    j = json.loads(r.read())
                dt = time.perf_counter() - t0
                print(f"  OLLAMA LANGSUNG {mid}: {dt:.2f}s -> {j.get('message', {}).get('content', '')[:50]!r}")
            except Exception as e:
                print(f"  OLLAMA LANGSUNG {mid}: {type(e).__name__}: {str(e)[:70]}")
except Exception as e:
    print("models list gagal:", e)
