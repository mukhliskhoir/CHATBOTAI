"""Status report: combo rewrite & answer health, live."""
import json, sys, time, urllib.request
sys.path.insert(0, ".")
from app.core.config import settings
from app.services.hybrid_router import _LLM_REWRITE_PROMPT

BASE = settings.router_base_url.rstrip("/") + "/chat/completions"

def call(model, msgs, mt=300, temp=0.2):
    body = json.dumps({"model": model, "messages": msgs, "temperature": temp, "max_tokens": mt}).encode()
    req = urllib.request.Request(BASE, data=body, headers={"Content-Type": "application/json",
                                                          "Authorization": f"Bearer {settings.router_api_key}"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode())
        c = (d["choices"][0]["message"].get("content") or "").strip()
        return f"{time.monotonic()-t0:.1f}s model={d.get('model')} out={c[:110]!r}"
    except Exception as e:
        return f"{time.monotonic()-t0:.1f}s ERR {str(e)[:90]}"

q = "saya mau nanya soalnya adik mau periksa tapi bingung harus bagaimana dan kemana dulu ya dok"
print("== settings ter-load: router=%s fallback=%s rewrite=%s/%ss/%d tok ==" % (
    settings.router_model, settings.router_fallback_model, settings.rewrite_model,
    settings.timeout_rewrite_s, settings.rewrite_max_tokens))
print()
print("REWRITE COMBO-REWRITE:")
for i in range(3):
    print(f"  {i+1}. {call(settings.rewrite_model or settings.router_model, [{'role':'system','content':_LLM_REWRITE_PROMPT},{'role':'user','content':q}], mt=settings.rewrite_max_tokens)}")
print("ANSWER COMBO-ANSWER:")
msgs = [{"role":"system","content":"Anda asisten informasi RS Margono, jawab singkat ramah, tanpa markdown."},
        {"role":"user","content":"Jam besuk rawat inap kapan? (KB: Senin-Minggu 16.00-18.00 WIB, maksimal 2 pengunjung, dilarang bawa anak <8 th)"}]
for i in range(3):
    print(f"  {i+1}. {call(settings.router_model, msgs)}")
print("FALLBACK COMBORSMS:")
print(f"  1. {call(settings.router_fallback_model, msgs)}")
print()
print("END-TO-END via /api/chat:")
for q2 in ["saya mau tanya adik periksa bingung ke mana dulu dok", "nyeri dada berat", "jam besuk?"]:
    body = json.dumps({"message": q2}).encode()
    req = urllib.request.Request("http://127.0.0.1:8001/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
        print(f"  {q2[:44]!r} [{time.monotonic()-t0:4.1f}s] {d.get('retrieval_status')} > {d['answer'][:100].replace(chr(10),' ')}")
    except Exception as e:
        print(f"  {q2[:44]!r} ERR {e}")
