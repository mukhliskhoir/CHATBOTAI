"""Analisa keluarga model BARU di OmniRoute: no-think/*, oc/*, pepper, ddgw, felo.
Uji prompt rewrite produksi: cepat? patuh? finish=stop? tanpa reasoning?"""
import sys, time, statistics, json
sys.path.insert(0, r"E:\filesharing\AI-RAG-RSMS")
from app.services.hybrid_router import _LLM_REWRITE_PROMPT
from openai import OpenAI
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()
cl = OpenAI(base_url="http://182.168.2.50:20128/v1", api_key=KEY, timeout=20, max_retries=0)

Q = ["kalau biaya naik kelas dari kelas 2 ke kelas 1?",
     "sakit jantug mau daftar polung jantung",
     "jam buka laboratorium berapa si mas",
     "bpjs saya nonaktif mau daftar lagi"]

def bench(model, mt=64):
    ts, outs, nreason, nstop, nerr = [], [], 0, 0, 0
    for q in Q:
        t0 = time.perf_counter()
        try:
            r = cl.chat.completions.create(model=model, messages=[
                {"role": "system", "content": _LLM_REWRITE_PROMPT},
                {"role": "user", "content": q}], max_tokens=mt, temperature=0)
        except Exception as e:
            nerr += 1; ts.append(time.perf_counter() - t0); continue
        t = time.perf_counter() - t0; ts.append(t)
        m = r.choices[0].message
        c = (m.content or "").strip()
        rc = getattr(m, "reasoning_content", None) or (getattr(m, "model_extra", None) or {}).get("reasoning_content")
        if rc: nreason += 1
        if r.choices[0].finish_reason == "stop": nstop += 1
        outs.append((t, c[:55], r.model))
    n = len(Q)
    print(f"{model:<45} med={statistics.median(ts):5.2f}s max={max(ts):5.2f}s stop={nstop}/{n} reason={nreason} err={nerr}")
    for t, c, mu in outs[:2]:
        print(f"     {t:5.2f}s [{mu}] -> {c}")

print("== keluarga no-think (calon penambah model baru user) ==")
for m in ["no-think/dva/claude-sonnet-4-6", "no-think/dva/claude-opus-4-6", "no-think/dva/claude-sonnet-5-max"]:
    bench(m)
print("== keluarga oc/ ==")
for m in ["oc/big-pickle", "oc/deepseek-v4-flash-free", "oc/mimo-v2.5-free"]:
    bench(m)
print("== pembanding ==")
for m in ["gk/gatekey-unlimited-big-pickle", "COMBO-REWRITE"]:
    bench(m, 150 if m == "COMBO-REWRITE" else 64)
