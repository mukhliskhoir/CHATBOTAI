"""Read-only benchmark: COMBORSMS vs gemini-3.6-flash on the 4 real chatbot LLM tasks.

Tasks (prompts & params copied from production code):
  1. intent  — ROUTER_SYSTEM_PROMPT, temp=0, max_tokens=100
  2. rewrite — _LLM_REWRITE_PROMPT, temp=0.2, max_tokens=500
  3. naturalize — SYSTEM_PROMPT_NATURALIZE + real KB chunk, temp=0.2, max_tokens=500
  4. rag — build_messages() with real KB chunk, temp=0.2, max_tokens=500
Runs each item twice per model; reports latency, emptiness, JSON validity, output.
"""
import asyncio
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.services.prompt_builder import SYSTEM_PROMPT_NATURALIZE, build_messages
from app.services.router_service import ROUTER_SYSTEM_PROMPT, _parse_router_response
from app.services.hybrid_router import _LLM_REWRITE_PROMPT

BASE = "http://182.168.2.50:20128/v1"
KEY = settings.router_api_key

MODELS = ["gemini/gemini-3.6-flash", "COMBORSMS"]

# ---- real KB context (fetched once) ----
from app.services.rag_service import _fetch_chunks_by_category
besuk_chunks = _fetch_chunks_by_category("JAM_PELAYANAN", "besuk")
parkir_chunks = _fetch_chunks_by_category("INFO_RS", "parkir")
BESUK = besuk_chunks[0]["chunk_text"] if besuk_chunks else "(no chunk)"
PARKIR = parkir_chunks[0]["chunk_text"] if parkir_chunks else "(no chunk)"
print(f"KB besuk chunk: {len(BESUK)} char | parkir chunk: {len(PARKIR)} char\n")

TASKS = {
    "intent": [
        ("jam besuk?", {"KNOWLEDGE_BASE"}),
        ("dok saya nyeri dada banget sesak", {"EMERGENCY"}),
        ("cara daftar online gimana", {"KNOWLEDGE_BASE"}),
        ("kamar kosong ga sekarang", {"DYNAMIC_DATA"}),
    ],
    "rewrite": [
        "saya mau nanya soalnya adik mau periksa tapi bingung harus bagaimana dan kemana dulu ya dok",
        "info tarif dong",
        "mau jenguk keluarga opname jam brp bisa",
    ],
    "naturalize": [
        ("jam besuk rawat inap jam berapa?", BESUK),
        ("tarif parkir berapa?", PARKIR),
    ],
    "rag": [
        ("saya mau jenguk ibu yang lagi opname, boleh bawa anak umur 5 tahun?", [
            {"document_title": "Informasi Jam Besuk Rawat Inap", "chunk_text": BESUK}]),
        ("kalau mau kontrol ke poli jam bukanya sampai jam berapa?", [
            {"document_title": "Jadwal Poliklinik", "chunk_text": PARKIR}]),
    ],
}


def call(model, messages, temperature, max_tokens):
    body = json.dumps({
        "model": model, "messages": messages,
        "temperature": temperature, "max_tokens": max_tokens,
    }).encode()
    import urllib.request
    req = urllib.request.Request(f"{BASE}/chat/completions", data=body, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read().decode())
        dt = time.monotonic() - t0
        content = (d["choices"][0]["message"].get("content") or "").strip()
        usage = d.get("usage", {})
        return {"ok": True, "t": dt, "content": content,
                "tok_out": usage.get("completion_tokens"), "real": d.get("model")}
    except Exception as e:
        return {"ok": False, "t": time.monotonic() - t0, "err": str(e)[:120]}


def run_task(task, model):
    results = []
    for item in TASKS[task]:
        if task == "intent":
            q, expect = item
            msgs = [{"role": "system", "content": ROUTER_SYSTEM_PROMPT},
                    {"role": "user", "content": q}]
            r = call(model, msgs, 0, 100)
            r["q"] = q[:48]
            if r["ok"]:
                try:
                    got = _parse_router_response(r["content"])
                    r["json_ok"] = True
                    r["intent_ok"] = got in expect
                    r["got"] = got
                except Exception as e:
                    r["json_ok"] = False
                    r["intent_ok"] = False
                    r["got"] = str(e)[:40]
        elif task == "rewrite":
            r = call(model, [{"role": "system", "content": _LLM_REWRITE_PROMPT},
                             {"role": "user", "content": item}], 0.2, 500)
            r["q"] = item[:48]
        elif task == "naturalize":
            q, ctx = item
            user = (f"INFORMASI DARI KNOWLEDGE BASE:\n[1] {ctx}\n\n"
                    f"PERTANYAAN: {q}\n\nTuliskan jawaban yang natural, ramah, dan mudah dipahami "
                    "hanya dari informasi di atas. 3-6 kalimat, tanpa format Markdown.")
            r = call(model, [{"role": "system", "content": SYSTEM_PROMPT_NATURALIZE},
                             {"role": "user", "content": user}], 0.2, 500)
            r["q"] = q[:48]
        else:  # rag
            q, results_list = item
            msgs = build_messages(q, results_list)
            r = call(model, msgs, 0.2, 500)
            r["q"] = q[:48]
        results.append(r)
    return results


for task in ["intent", "rewrite", "naturalize", "rag"]:
    print(f"################## TASK: {task} ##################")
    for model in MODELS:
        rs = run_task(task, model)
        ok = [r for r in rs if r["ok"]]
        empty = [r for r in rs if r["ok"] and not r["content"]]
        med_t = sorted(r["t"] for r in ok)[len(ok)//2] if ok else float("nan")
        print(f"\n--- {model} | median {med_t:.1f}s | gagal:{len(rs)-len(ok)} kosong:{len(empty)}")
        for r in rs:
            if not r.get("ok"):
                print(f"  [{r['q']}] ERROR {r['err']}")
                continue
            flags = []
            if not r["content"]:
                flags.append("EMPTY!")
            if r.get("json_ok") is False:
                flags.append("BAD-JSON")
            if r.get("intent_ok") is False:
                flags.append("WRONG-INTENT")
            out = re.sub(r"\s+", " ", r["content"])[:180]
            print(f"  [{r['q']}] {r['t']:.1f}s out_tok={r.get('tok_out')} {' '.join(flags)}")
            print(f"     > {out}")
    print()
