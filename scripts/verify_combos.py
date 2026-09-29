"""Verify COMBO-REWRITE & COMBO-ANSWER on OmniRoute against real chatbot prompts."""
import json, re, sys, time, urllib.request
sys.path.insert(0, ".")
from app.core.config import settings
from app.services.hybrid_router import _LLM_REWRITE_PROMPT
from app.services.prompt_builder import SYSTEM_PROMPT, build_messages
from app.services.router_service import ROUTER_SYSTEM_PROMPT

BASE = settings.router_base_url.rstrip("/") + "/chat/completions"

def call(model, msgs, temperature=0.2, max_tokens=300, timeout=30):
    body = json.dumps({"model": model, "messages": msgs,
                       "temperature": temperature, "max_tokens": max_tokens}).encode()
    req = urllib.request.Request(BASE, data=body, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.router_api_key}"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode())
        dt = time.monotonic() - t0
        c = (d["choices"][0]["message"].get("content") or "").strip()
        return {"t": dt, "real": d.get("model"), "content": c,
                "tok": (d.get("usage") or {}).get("completion_tokens")}
    except urllib.error.HTTPError as e:
        return {"t": time.monotonic() - t0, "err": f"HTTP{e.code} {e.read()[:120].decode(errors='replace')}"}
    except Exception as e:
        return {"t": time.monotonic() - t0, "err": f"{type(e).__name__} {str(e)[:120]}"}

# 0. terdaftar?
try:
    with urllib.request.urlopen(settings.router_base_url.rstrip("/") + "/models", timeout=15) as r:
        ids = {m["id"] for m in json.loads(r.read().decode())["data"]}
    print("COMBO-REWRITE terdaftar:", "COMBO-REWRITE" in ids)
    print("COMBO-ANSWER  terdaftar:", "COMBO-ANSWER" in ids)
except Exception as e:
    print("models list error:", e)

print("\n=== 1. REWRITE task (prompt produksi asli) ===")
for mt in (128, 300):
    for m in ("COMBO-REWRITE", "COMBO-ANSWER"):
        r = call(m, [{"role": "system", "content": _LLM_REWRITE_PROMPT},
                     {"role": "user", "content": "saya mau nanya soalnya adik mau periksa tapi bingung harus bagaimana dan kemana dulu ya dok"}],
                 max_tokens=mt)
        if "err" in r:
            print(f"  {m} mt={mt}: ERR {r['err']}")
        else:
            ok_q = bool(r["content"]) and "Tentu" not in r["content"][:8]
            print(f"  {m} mt={mt}: {r['t']:.1f}s real={r['real']} tok={r['tok']} | {r['content'][:90]!r}")
print()

print("=== 2. INTENT task (temp=0, mt=100 dan 300 — cek kelayakan combo utk router) ===")
for mt in (100, 300):
    for m in ("COMBO-REWRITE", "COMBO-ANSWER"):
        r = call(m, [{"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                     {"role": "user", "content": "dok saya nyeri dada banget sesak"}],
                 temperature=0, max_tokens=mt)
        if "err" in r:
            print(f"  {m} mt={mt}: ERR {r['err']}")
        else:
            j = None
            try:
                j = json.loads(re.sub(r"^```json?|```$", "", r["content"].strip(), flags=re.M).strip())
            except Exception:
                pass
            good = j and str(j.get("intent", "")).upper() == "EMERGENCY"
            print(f"  {m} mt={mt}: {r['t']:.1f}s real={r['real']} EMERGENCY_JSON={'OK' if good else 'GAGAL'} | {r['content'][:70]!r}")
print()

print("=== 3. ANSWER task (prompt RAG produksi + chunk asli) ===")
from app.services.rag_service import _fetch_chunks_by_category
chunks = _fetch_chunks_by_category("JAM_PELAYANAN", "besuk")
res = [{"document_title": chunks[0]["document_title"], "chunk_text": chunks[0]["chunk_text"]}]
msgs = build_messages("boleh kah bawa anak umur 6 tahun jenguk ibu saya yang opname?", res)
for m in ("COMBO-ANSWER", "COMBO-REWRITE"):
    r = call(m, msgs, max_tokens=500)
    if "err" in r:
        print(f"  {m}: ERR {r['err']}")
    else:
        print(f"  {m}: {r['t']:.1f}s real={r['real']} | {r['content'][:160]!r}")
