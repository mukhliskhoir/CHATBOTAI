# Verifikasi jalur rewrite baru: COMBO-REWRITE + reasoning_effort=minimal
# tidak memotong konten (bandingkan vs perilaku lama finish=length).
import sys, time, asyncio
sys.path.insert(0, ".")
from app.core.config import settings
from app.services import hybrid_router as hr

qs = [
    "saya mau pindah kamar dari kelas 3 ke kelas 1 apakah bisa",
    "kapan bisa ambil hasil lab darah",
    "dok saya mau kontrol tapi dokternya lupa nama, pasien lama",
]
for q in qs:
    t = time.time()
    out = asyncio.run(hr._rewrite_query_with_llm(q))
    dt = time.time() - t
    clipped = out.strip() in ("", q) or len(out) < len(q)  # timeout -> balik utuh
    print(f"({dt:.2f}s) IN : {q!r}")
    print(f"        OUT: {out[:160]!r}")
    print(f"        berubah={out != q} | terpotong-jelas={'...' not in out and len(out) < 25}\n")
