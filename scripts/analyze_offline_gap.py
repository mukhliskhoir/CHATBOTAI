"""Analisa read-only: pertanyaan OFFLINE_FALLBACK — ada jawabannya di KB atau tidak?

Untuk tiap pertanyaan, tempel ke pipeline pencarian lokal (yang jalan SEBELUM LLM):
  Level 1 deterministic route + Level 1.5 dispatcher + Level 2 keyword search.
Kalau salah satu ketemu chunk relevan padahal hasil akhirnya OFFLINE_FALLBACK,
itu celah format/sinonim — bukan benar-benar "tak ada di KB".
"""
from __future__ import annotations

import asyncio
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, "E:/filesharing/AI-RAG-RSMS")

from app.repositories.database import db_connection  # noqa: E402
from app.services.hybrid_router import _strip_noise, _pick_best_chunk  # noqa: E402
from app.services.dispatcher_service import dispatcher_service  # noqa: E402
from app.services.keyword_search import search_kb_keyword  # noqa: E402
from app.services.router_service import try_deterministic_kb_route  # noqa: E402

LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 120

with db_connection() as conn:
    cur = conn.cursor()
    cur.execute(f"""
        SELECT TOP {LIMIT} message_preview, COUNT(*) AS n
        FROM rag.chat_audit_logs
        WHERE retrieval_status = 'OFFLINE_FALLBACK'
          AND created_at >= DATEADD(day, -20, SYSUTCDATETIME())
        GROUP BY message_preview
        ORDER BY COUNT(*) DESC, MAX(created_at) DESC
    """)
    rows = cur.fetchall()

def norm_emoji(t: str) -> str:
    t = re.sub(r"[^\w\s?]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


buckets: Counter = Counter()
details: dict[str, list] = defaultdict(list)

for text, count in rows:
    q = norm_emoji(text or "")
    if not q:
        buckets["A. tidak ada isi (emoji/simbol saja)"] += count
        continue
    stripped = _strip_noise(q)
    if not stripped:
        buckets["A. tidak ada isi setelah normalisasi"] += count
        continue

    # 1) Level 1
    route = try_deterministic_kb_route(stripped)
    # 2) Level 1.5
    try:
        dispatched = asyncio.run(dispatcher_service.fetch_and_dispatch(stripped))
    except Exception:
        dispatched = None
    # 3) Level 2
    hits = search_kb_keyword(stripped, 3)

    if dispatched:
        buckets["B. ADA JAWABAN — dispatcher cocok (kenapa tidak terpakai?)"] += count
        details["B"].append((count, text, (dispatched.get("answer") or "")[:70]))
    elif route and hits:
        buckets["C. ADA JAWABAN — route+kata kunci cocok"] += count
        details["C"].append((count, text, str(route)))
    elif hits:
        buckets["D. chunk relevan ketemu tapi tidak diformat (celah template)"] += count
        details["D"].append((count, text, (hits[0].get("document_title") or "")[:50]))
    else:
        buckets["E. benar-benar tidak ada di KB"] += count
        details["E"].append((count, text, ""))

print(f"sampel {len(rows)} teks unik OFFLINE_FALLBACK (20 hari, top {LIMIT})\n")
print("== kesimpulan per kelompok ==")
tot = sum(buckets.values())
for k in sorted(buckets):
    print(f"  {k:<58} {buckets[k]:>4}  {100*buckets[k]/max(tot,1):5.1f}%")
print(f"  total kemunculan: {tot}\n")

for key, label in (("B", "dispatcher cocok"), ("C", "route+kata kunci cocok"), ("D", "chunk relevan ketemu")):
    if not details[key]:
        continue
    print(f"== {key}: {label} ==")
    for count, text, extra in sorted(details[key], reverse=True)[:15]:
        print(f"  {count}x {text[:78]!r}")
        if extra:
            print(f"       -> {extra}")
    print()

print("== E: benar-benar tidak ada di KB (contoh 25) ==")
for count, text, _ in sorted(details["E"], reverse=True)[:25]:
    print(f"  {count}x {text[:95]!r}")
