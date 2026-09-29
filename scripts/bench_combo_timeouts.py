# Benchmark latensi model COMBO* di OmniRoute (182.168.2.50:20128)
# Tujuan: dasar penentuan TIMEOUT_REWRITE_S / TIMEOUT_INTENT_S / TIMEOUT_LLM_S
import json, time, urllib.request, statistics, sys

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()
        break
assert KEY, "ROUTER_API_KEY tidak ditemukan di .env"

PROMPTS = {
    "COMBO-REWRITE": [
        "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
        "sakit jantug mau daftar polung jantung",
        "jam buka laboratorium berapa",
        "cara buat surat rekam medis",
        "dokter anak hari sabtu ada tidak",
    ],
    "COMBORSMS": [
        "RS Margono berapa jam pelayanan farmasi?",
        "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
        "dimana lokasi pendaftaran rawat jalan",
        "apa itu kelas 1 VIP",
        "jadwal dokter spesialis penyakit dalam",
    ],
    "COMBO-ANSWER": [
        "RS Margono berapa jam pelayanan farmasi?",
        "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
        "dimana lokasi pendaftaran rawat jalan",
        "apa itu kelas 1 VIP",
        "jadwal dokter spesialis penyakit dalam",
    ],
}

def one_call(model, prompt, max_tokens):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(BASE + "/chat/completions", data=body, headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + KEY,
    })
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
        return time.perf_counter() - t0, None
    except Exception as e:
        return time.perf_counter() - t0, str(e)

MAXTOK = {"COMBO-REWRITE": 150, "COMBORSMS": 150, "COMBO-ANSWER": 400}
print(f"{'model':<14} {'min':>6} {'median':>7} {'max':>6}  times(s)")
for model, prompts in PROMPTS.items():
    times, errs = [], 0
    for p in prompts:
        t, err = one_call(model, p, MAXTOK[model])
        times.append(t)
        if err:
            errs += 1
            print(f"  ERR {model}: {err}", file=sys.stderr)
    ts = sorted(times)
    print(f"{model:<14} {min(ts):>6.2f} {statistics.median(ts):>7.2f} {max(ts):>6.2f}  "
          + " ".join(f"{t:.2f}" for t in times) + (f"  ({errs} error)" if errs else ""))
