import re
import sys
from collections import Counter
from datetime import datetime, timezone, timedelta

sys.path.insert(0, "E:/filesharing/AI-RAG-RSMS")
from app.repositories.database import db_connection

WIB = timezone(timedelta(hours=7))
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002190-\U000021FF\U00002B00-\U00002BFF\u200d\u202f]"
)
GATEWAY_DOWN = datetime(2026, 11, 6, 0, 0, tzinfo=timezone.utc)

with db_connection() as conn:
    cur = conn.cursor()
    cur.execute("""
        SELECT created_at, message_preview, retrieval_status, response_status, error_code, intent
        FROM rag.chat_audit_logs
        WHERE created_at >= DATEADD(day,-120,SYSUTCDATETIME())
        ORDER BY created_at
    """)
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]

total = len(rows)
cutoff = rows[-1]["created_at"] - timedelta(days=30)
recent = [r for r in rows if r["created_at"] >= cutoff]

def is_miss(r):
    st = r["retrieval_status"] or ""
    return r["response_status"] != "SUCCESS" or st in {
        "NO_CONTEXT", "NO_RELEVANT_CONTEXT", "TARIF_NOT_AVAILABLE", "TIMEOUT", "ERROR", "OFFLINE_FALLBACK"
    }


def cause(r):
    st = r["retrieval_status"] or ""
    if st == "BLOCKED_BY_GUARDRAIL":
        return "A. diblokir guardrail (data pribadi / minta kode verifikasi)"
    if st == "ERROR" and EMOJI.search(r["message_preview"] or ""):
        return "B. bug encoding: pesan ber-emoji -> print() meledak"
    if st == "ERROR":
        return "C. error pemrosesan lain"
    if st == "TIMEOUT":
        return "D. timeout total (>45 dtk)"
    if st == "OFFLINE_FALLBACK" and r["created_at"].replace(tzinfo=timezone.utc) >= GATEWAY_DOWN:
        return "E. BOT TIDAK PUNYA LLM (gateway 401 sejak 6 Nov)"
    if st == "OFFLINE_FALLBACK":
        return "F. di luar cakupan KB (LLM masih hidup)"
    if st == "TARIF_NOT_AVAILABLE":
        return "G. tarif diminta tapi belum diunggah"
    if st in ("NO_CONTEXT", "NO_RELEVANT_CONTEXT"):
        return "H. konteks KB tidak ketemu"
    return "Z. terjawab"


print(f"total {total} pesan / 120 hari\n")
print("=== 30 HARI TERAKHIR ===")
c30 = Counter(cause(r) for r in recent)
for k in sorted(c30):
    n = c30[k]
    print(f"  {k:<58} {n:>5}  {100*n/len(recent):5.1f}%" if k != "Z. terjawab" else
          f"  {k:<58} {n:>5}  {100*n/len(recent):5.1f}%")

print(f"\n  TOTAL tidak terjawab 30 hari: {sum(v for k, v in c30.items() if k != 'Z. terjawab')}"
      f" dari {len(recent)} ({100*sum(v for k, v in c30.items() if k != 'Z. terjawab')/len(recent):.1f}%)")

print("\n=== 120 HARI ===")
c120 = Counter(cause(r) for r in rows)
for k in sorted(c120):
    n = c120[k]
    print(f"  {k:<58} {n:>5}  {100*n/total:5.1f}%")

# tarif yang diminta
print("\n=== tarif yang diminta pasien tapi belum ada di KB (30 hari) ===")
for r in recent:
    if (r["retrieval_status"] or "") == "TARIF_NOT_AVAILABLE":
        print(f"  {(r['message_preview'] or '')[:88]!r}")

# dampak perbaikan
print("\n=== POTENSI PEMULIHAN (dari 120 hari) ===")
fix_b = c120.get("B. bug encoding: pesan ber-emoji -> print() meledak", 0)
fix_e = c120.get("E. BOT TIDAK PUNYA LLM (gateway 401 sejak 6 Nov)", 0)
fix_g = c120.get("G. tarif diminta tapi belum diunggah", 0)
fix_d = c120.get("D. timeout total (>45 dtk)", 0)
print(f"  perbaiki encoding print      -> +{fix_b} pesan ({100*fix_b/total:.1f}%)")
print(f"  pulihkan API key gateway     -> +{fix_e} pesan ({100*fix_e/total:.1f}%)")
print(f"  tambah 5 dokumen tarif       -> +{fix_g} pesan ({100*fix_g/total:.1f}%)")
print(f"  (timeout ikut membaik bila gateway sehat) -> +{fix_d}")
