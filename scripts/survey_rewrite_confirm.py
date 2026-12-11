import json, time, urllib.request, statistics

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip(); break

SYSTEM = ("Anda adalah penulis query untuk chatbot informasi rumah sakit.\n"
    "Tugas: perbaiki pertanyaan pengguna menjadi kalimat pencarian yang jelas,\n"
    "lancar, dan tetap dalam bahasa Indonesia.\n"
    "Jangan menambahkan informasi baru. Jangan menjawab pertanyaan.\n"
    "Hanya keluarkan query yang sudah diperbaiki.")
QUERIES = ["kalau biaya naik kelas dari kelas 2 ke kelas 1?","sakit jantug mau daftar polung jantung",
    "jam buka laboratorium berapa si mas","dokter anak hari sabtu ada tidak","cara buat surat rekam medis gimana"]

for model in ["gk/gatekey-unlimited-big-pickle", "auto/fast"]:
    times = []
    print(f"=== {model} ===")
    for q in QUERIES:
        body = {"model": model, "messages": [{"role":"system","content":SYSTEM},{"role":"user","content":q}],
                "max_tokens":64,"temperature":0}
        req = urllib.request.Request(BASE+"/chat/completions", data=json.dumps(body).encode(),
            headers={"Content-Type":"application/json","Authorization":"***"+KEY})
        t0=time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=30) as r: j=json.loads(r.read())
        except Exception as e:
            print(f"  ERR {str(e)[:80]}"); continue
        t=time.perf_counter()-t0; times.append(t)
        c=(j["choices"][0]["message"].get("content") or "").strip()
        print(f"  {t:.2f}s [{j.get('model')}] -> {c[:70]}")
    if times: print(f"  median={statistics.median(times):.2f}s max={max(times):.2f}s")
