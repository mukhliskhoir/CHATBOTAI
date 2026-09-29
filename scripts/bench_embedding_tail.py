# Benchmark embedding + tail latency rewrite (dasar timeout embedding)
import json, time, urllib.request, statistics

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()
        break

def post(path, body, tout=60):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=tout) as r:
            r.read()
        return time.perf_counter() - t0, None
    except Exception as e:
        return time.perf_counter() - t0, str(e)

QUERIES = [
    "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
    "sakit jantung mau daftar poliklinik jantung",
    "jam buka laboratorium",
    "cara buat surat rekam medis",
    "dokter anak hari sabtu ada tidak",
    "biaya kenaikan kelas rawat inap",
    "daftar rawat jalan online",
    "poliklinik gigi jam berapa",
    "rujuk dari faskes 1",
    "kamar jenazah di mana",
    "bpjs aktif lagi",
    "operasi katarak biaya",
    "jadwal poli saraf",
    "iprs melayani sampai jam",
    "surat keterangan sehat",
]
Q = {"model": "gemini/gemini-embedding-2", "input": "x", "dimensions": 1536}
print("--- EMBEDDING (15 query, dim=1536, sama seperti kode produksi):")
times, errs = [], []
for q in QUERIES:
    Q["input"] = q
    t, err = post("/embeddings", Q)
    times.append(t)
    if err: errs.append((q, err))
ts = sorted(times)
p90 = ts[int(0.9 * len(ts)) - 1]
print(f"min={min(ts):.2f} median={statistics.median(ts):.2f} p90={p90:.2f} max={max(ts):.2f} errors={len(errs)}")
for e in errs: print("  ERR", e)

print("--- REWRITE tail (8 call, prompt sama dgn log error):")
times2, errs2 = [], []
for i in range(8):
    t, err = post("/chat/completions", {
        "model": "COMBO-REWRITE",
        "messages": [{"role": "user", "content": "kalau biaya naik kelas dari kelas 2 ke kelas 1 ke vip berapa selisihnya"}],
        "max_tokens": 128})
    times2.append(t)
    if err: errs2.append(err)
print(f"min={min(times2):.2f} median={statistics.median(times2):.2f} max={max(times2):.2f} errors={len(errs2)}")
print(" ".join(f"{t:.2f}" for t in times2))
