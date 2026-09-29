"""Read-only probe: test-call COMBORSMS + candidate fallback models via OmniRoute."""
import json
import time
import urllib.request

URL = "http://182.168.2.50:20128/v1/chat/completions"
KEY = open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8").read().split("ROUTER_API_KEY=")[1].split("\n")[0].strip()

def call(model, prompt="Balas HANYA: OK-<nama-model-kamu>", max_tokens=40):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode())
        dt = time.monotonic() - t0
        content = (d["choices"][0]["message"]["content"] or "").strip()
        real = d.get("model", "?")
        print(f"  {model}: {dt:.1f}s model_dibalas={real} jawaban={content[:80]!r}")
    except Exception as e:
        dt = time.monotonic() - t0
        print(f"  {model}: GAGAL {dt:.1f}s -> {str(e)[:160]}")

print("=== tes kecepatan & respons ===")
for m in ["gemini/gemini-3.6-flash", "COMBORSMS", "COMBORSMS-copy",
          "step-3.7-flash", "gemini/gemini-3.1-flash-lite", "auto/best-fast"]:
    call(m)

print("=== tes format JSON router intent via COMBORSMS ===")
call("COMBORSMS",
     'Klasifikasi pesan "jam besuk?" jadi JSON: {"intent":"..."} . Balas HANYA JSON.',
     max_tokens=60)
