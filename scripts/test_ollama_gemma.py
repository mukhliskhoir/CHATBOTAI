"""Uji fungsi ollama/gemma3:4b: (a) via OmniRoute /v1, (b) langsung :11434.
Prompt rewrite produksi. Waktu muat model diberi kelonggaran 90s."""
import json, time, urllib.request

KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip()

SYS = ("Anda adalah penulis query untuk chatbot informasi rumah sakit.\n"
    "Tugas: perbaiki pertanyaan pengguna menjadi kalimat pencarian yang jelas,\n"
    "lancar, dan tetap dalam bahasa Indonesia.\n"
    "Jangan menambahkan informasi baru. Jangan menjawab pertanyaan.\n"
    "Hanya keluarkan query yang sudah diperbaiki.")

def via_omniroute(model, q):
    body = {"model": model, "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": q}], "max_tokens": 64, "temperature": 0}
    req = urllib.request.Request("http://182.168.2.50:20128/v1/chat/completions",
        data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "Authorization": "***" + KEY})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.loads(r.read())
    return time.perf_counter() - t0, j

def via_ollama(q):
    body = {"model": "gemma3:4b", "messages": [{"role": "system", "content": SYS}, {"role": "user", "content": q}], "stream": False, "options": {"temperature": 0, "num_predict": 64}}
    req = urllib.request.Request("http://182.168.2.50:11434/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.loads(r.read())
    return time.perf_counter() - t0, (j.get("message", {}).get("content", "")).strip()

Q = ["kalau biaya naik kelas dari kelas 2 ke kelas 1?", "sakit jantug mau daftar polung jantung"]
print("== via OmniRoute (ollama/gemma3:4b) ==")
for q in Q:
    try:
        t, j = via_omniroute("ollama/gemma3:4b", q)
        c = j["choices"][0]["message"]["content"]
        print(f"  {t:6.2f}s finish={j['choices'][0]['finish_reason']} -> {c[:70]!r}")
    except Exception as e:
        print(f"  ERR {type(e).__name__}: {str(e)[:90]}")
print("== via Ollama langsung (gemma3:4b) ==")
for q in Q:
    try:
        t, c = via_ollama(q)
        print(f"  {t:6.2f}s -> {c[:70]!r}")
    except Exception as e:
        print(f"  ERR {type(e).__name__}: {str(e)[:90]}")
