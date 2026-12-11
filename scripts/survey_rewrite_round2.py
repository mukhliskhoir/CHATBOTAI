# A2: ukur ulang kandidat terbaik dengan banyak call (auto/* = router, bisa beda model per call)
import json, time, urllib.request, statistics, collections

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
    "cara buat surat rekam medis gimana",
]
CANDIDATES = ["auto/cheap", "auto/fast", "auto/chat", "COMBO-REWRITE"]

def call(model, q):
    body = {"model": model, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": q}], "max_tokens": 64, "temperature": 0}
    req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "***" + KEY})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            j = json.loads(r.read())
    except Exception as e:
        return {"t": time.perf_counter() - t0, "err": str(e)[:50]}
    t = time.perf_counter() - t0
    ch = (j.get("choices") or [{}])[0]
    m = ch.get("message", {})
    return {"t": t, "finish": ch.get("finish_reason"),
            "content": (m.get("content") or "").strip(),
            "reasoning": bool(m.get("reasoning_content")),
            "model_used": j.get("model")}

for model in CANDIDATES:
    times, used = [], collections.Counter()
    nstop = npatuh = nreason = nerr = 0
    for rep in range(3):
        for q in QUERIES:
            r = call(model, q)
            times.append(r["t"])
            if r.get("err"):
                nerr += 1; continue
            used[r["model_used"]] += 1
            if r["finish"] == "stop": nstop += 1
            if r["reasoning"]: nreason += 1
            c = r["content"]; w = c.split()
            if c and len(w) <= 12 and not any(c.lower().startswith(g) for g in ("halo","waduh","maaf","berikut","saya","pertanyaan")):
                npatuh += 1
    ts = sorted(times); n = 15
    p90 = ts[int(0.9*len(ts))-1]
    print(f"{model:<14} median={statistics.median(ts):.2f}s p90={p90:.2f}s max={max(ts):.2f}s "
          f"stop={nstop}/{n} patuh={npatuh}/{n} reasoning={nreason} err={nerr}")
    print(f"   model_used: {dict(used)}")
