# A: survei model OmniRoute untuk peran REWRITE.
# Kriteria pemenang: cepat (<2s), finish=stop (bukan terpotong), TANPA reasoning_content,
# output = query pendek patuh instruksi (bukan sapaan/ceramah).
import json, time, urllib.request, statistics

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip(); break

SYSTEM = (
    "Anda adalah penulis query untuk chatbot informasi rumah sakit.\n"
    "Tugas: perbaiki pertanyaan pengguna menjadi kalimat pencarian yang jelas,\n"
    "lancar, dan tetap dalam bahasa Indonesia.\n"
    "Jangan menambahkan informasi baru. Jangan menjawab pertanyaan.\n"
    "Hanya keluarkan query yang sudah diperbaiki."
)
QUERIES = [
    "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
    "sakit jantug mau daftar polung jantung",
    "jam buka laboratorium berapa si mas",
    "dokter anak hari sabtu ada tidak",
]

CANDIDATES = [
    "COMBO-REWRITE",                      # baseline produksi
    "gemini/gemini-3.1-flash-lite",       # tanpa caps thinking
    "gemini/gemini-2.5-flash-lite",
    "gemini/gemini-flash-lite-latest",
    "gemini/gemma-4-31b-it",
    "auto/fast",
    "auto/cheap",
    "gk/gatekey-unlimited-lfm-2.5-2.6b",  # 2.6B: kandidat tercepat
    "gk/gatekey-unlimited-qwen3.8-flash",
    "gk/gatekey-unlimited-nemotron-3.5-lightning",
    "gk/gatekey-unlimited-ling-3.0-flash",
    "gk/gatekey-unlimited-deepseek-v4-flash",
    "gk/gatekey-unlimited-gemini-3.8-flash",
]

GREET = ("halo", "waduh", "maaf", "berikut", "tentu", "baik", "oh", "ya ", "saya",
         "pertanyaan", "izin", "siap", "untuk")

def call(model, q):
    body = {"model": model, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": q}], "max_tokens": 64, "temperature": 0}
    req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "***" + KEY})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.loads(r.read())
    except Exception as e:
        return {"t": time.perf_counter() - t0, "err": str(e)[:60]}
    t = time.perf_counter() - t0
    ch = (j.get("choices") or [{}])[0]
    m = ch.get("message", {})
    return {"t": t, "finish": ch.get("finish_reason"),
            "content": (m.get("content") or "").strip(),
            "reasoning": bool(m.get("reasoning_content")),
            "model_used": j.get("model")}

print(f"{'model':<42} {'median':>6} {'max':>6} {'stop%':>5} {'reason':>6} {'patuh%':>6} contoh")
for model in CANDIDATES:
    times, ok_stop, ok_patuh, nreason, samples, errs = [], 0, 0, 0, [], 0
    for q in QUERIES:
        r = call(model, q)
        if r.get("err"):
            errs += 1; times.append(r["t"]); continue
        times.append(r["t"])
        if r["finish"] == "stop": ok_stop += 1
        if r["reasoning"]: nreason += 1
        c = r["content"]
        words = c.split()
        patuh = bool(c) and len(words) <= 12 and not c.lower().startswith(GREET) and "?" not in c
        if patuh: ok_patuh += 1
        samples.append(c[:44])
    n = len(QUERIES)
    if not times: continue
    ts = sorted(times)
    line = (f"{model:<42} {statistics.median(ts):>6.2f} {max(ts):>6.2f} "
            f"{ok_stop}/{n:<3} {nreason:>4}   {ok_patuh}/{n:<3}")
    if errs: line += f" ERR:{errs}"
    print(line)
    print(f"    -> {' | '.join(samples)[:120]}")
