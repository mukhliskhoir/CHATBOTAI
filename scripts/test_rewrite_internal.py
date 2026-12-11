"""Tes internal jalur rewrite PRODUKSI saat ini (COMBO-REWRITE, max_tokens 150),
via kode DARA sendiri (chat_service.for_timeout) — bukan curl luar.
Dibandingkan kandidat pemenang survei (big-pickle). Read-only."""
import sys, time, statistics, json, urllib.request
sys.path.insert(0, r"E:\filesharing\AI-RAG-RSMS")
from app.core.config import settings
from app.services.chat_service import chat_service
from app.services.hybrid_router import _LLM_REWRITE_PROMPT  # prompt ASLI produksi

QUERIES = [
    "kalau biaya naik kelas dari kelas 2 ke kelas 1?",
    "sakit jantug mau daftar polung jantung",
    "jam buka laboratorium berapa si mas",
    "dokter anak hari sabtu ada tidak",
    "cara buat surat rekam medis gimana",
    "bpjs saya nonaktif mau daftar lagi",
]

def bench(model, maxtok):
    times, outs, bad = [], [], 0
    client = chat_service.for_timeout(settings.timeout_rewrite_s)
    for q in QUERIES:
        msgs = [{"role": "system", "content": _LLM_REWRITE_PROMPT},
                {"role": "user", "content": q}]
        t0 = time.perf_counter()
        try:
            r = client._generate_sync(msgs, model, maxtok)
        except Exception as e:
            r = f"__ERR__ {type(e).__name__}: {str(e)[:60]}"
        t = time.perf_counter() - t0
        times.append(t)
        outs.append((q, t, r))
    print(f"\n=== {model} (max_tokens={maxtok}, budget timeout={settings.timeout_rewrite_s}s) ===")
    for q, t, r in outs:
        flag = "  " if not str(r).startswith("__ERR__") else "X "
        print(f"  {flag}{t:5.2f}s in='{q[:38]}' -> {(r or '')[:60]}")
    ts = sorted(times)
    print(f"  median={statistics.median(ts):.2f}s max={max(ts):.2f}s error={sum(1 for o in outs if str(o[2]).startswith('__ERR__'))}/{len(QUERIES)}")
    return times

bench(settings.rewrite_model, settings.rewrite_max_tokens)
bench("gk/gatekey-unlimited-big-pickle", 64)
