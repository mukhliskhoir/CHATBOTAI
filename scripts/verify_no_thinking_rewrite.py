# Verifikasi detail: apakah parameter anti-reasoning di COMBO-REWRITE
# menghasilkan (a) jawaban sah, (b) tanpa reasoning_content, (c) cepat, (d) kualitas query sama.
import json, time, urllib.request, statistics

BASE = "http://182.168.2.50:20128/v1"
KEY = None
for line in open(r"E:\filesharing\AI-RAG-RSMS\.env", encoding="utf-8"):
    if line.startswith("ROUTER_API_KEY="):
        KEY = line.split("=", 1)[1].strip(); break
assert KEY

PROMPTS = [
    "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
    "sakit jantug mau daftar polung jantung",
    "jam buka laboratorium berapa si mas",
    "cara buat surat rekam medis gimana",
    "dokter anak hari sabtu ada tidak",
]

VARIANTS = {
    "baseline(tanpa param)": {},
    "enable_thinking=false": {"enable_thinking": False},
    "chat_template_kwargs": {"chat_template_kwargs": {"enable_thinking": False}},
    "thinking=disabled": {"thinking": {"type": "disabled"}},
}

def call(extra):
    body = {
        "model": "COMBO-REWRITE",
        "messages": [{"role": "user", "content": PROMPTS[i]}],
        "max_tokens": 150,
    }
    body.update(extra)
    req = urllib.request.Request(BASE + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "***" + KEY})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            j = json.loads(r.read())
    except Exception as e:
        return {"err": str(e)[:120], "t": time.perf_counter() - t0}
    t = time.perf_counter() - t0
    ch = (j.get("choices") or [{}])[0]
    msg = ch.get("message", {})
    return {
        "t": t,
        "finish": ch.get("finish_reason"),
        "content": (msg.get("content") or "").strip(),
        "has_reasoning": bool(msg.get("reasoning_content")),
        "usage": j.get("usage", {}),
        "err": j.get("error"),
    }

for vname, extra in VARIANTS.items():
    times, oks, reasons = [], 0, []
    print(f"\n=== {vname} ===")
    for i in range(len(PROMPTS)):
        r = call(extra)
        times.append(r["t"])
        if r.get("err") or r.get("error"):
            print(f"  [{i}] ERROR: {r.get('err') or r.get('error')}")
            continue
        ok = bool(r["content"]) and r["finish"] in ("stop",)
        oks += ok
        reasons.append(r["has_reasoning"])
        print(f"  [{i}] t={r['t']:.2f}s finish={r['finish']:<6} reasoning={r['has_reasoning']} "
              f"ctok={r['usage'].get('completion_tokens')} | '{r['content'][:70]}'")
    print(f"  RINGKASAN: median={statistics.median(times):.2f}s max={max(times):.2f}s "
          f"| jawaban bersih finish=stop: {oks}/{len(PROMPTS)} | reasoning masih muncul: {sum(reasons)}x")
