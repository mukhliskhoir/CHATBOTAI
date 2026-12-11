"""Analisa read-only: kenapa pertanyaan DARA gagal dijawab.

Tidak mengubah apa pun. Menulis laporan ke stdout dan file JSON di Temp.
Jalankan: .venv/Scripts/python.exe scripts/analyze_failed_answers.py [hari]
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, "E:/filesharing/AI-RAG-RSMS")
from app.repositories.database import db_connection  # noqa: E402

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 90
WIB = timezone(timedelta(hours=7))
FAIL_RETRIEVAL = {"NO_CONTEXT", "NO_RELEVANT_CONTEXT", "TARIF_NOT_AVAILABLE", "TIMEOUT", "ERROR"}

SQL = """
SELECT created_at, message_preview, intent, retrieval_status, source_count,
       response_status, error_code, is_sensitive_input
FROM rag.chat_audit_logs
WHERE created_at >= ?
ORDER BY created_at
"""


def is_failed(row: dict) -> bool:
    return row["response_status"] != "SUCCESS" or (row["retrieval_status"] or "") in FAIL_RETRIEVAL


def norm(text: str) -> str:
    t = (text or "").lower().strip()
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def main() -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    with db_connection() as conn:
        cur = conn.cursor()
        cur.execute(SQL, cutoff)
        cols = [c[0] for c in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]

    total = len(rows)
    failed = [r for r in rows if is_failed(r)]
    print(f"periode {DAYS} hari: {total} pesan, {len(failed)} gagal ({100*len(failed)/max(total,1):.2f}%)")

    # 1. Kombinasi status
    combos = Counter((r["response_status"], r["retrieval_status"] or "-") for r in failed)
    print("\n== Kombinasi response_status / retrieval_status (baris gagal) ==")
    for (rs, rt), n in combos.most_common():
        print(f"  {rs:<18} / {rt:<22} {n}")

    # 2. Error code
    print("\n== error_code (baris gagal) ==")
    for code, n in Counter(r["error_code"] or "(null)" for r in failed).most_common(15):
        print(f"  {code:<32} {n}")

    # 3. Intent
    print("\n== intent (baris gagal) ==")
    for intent, n in Counter(r["intent"] or "(null)" for r in failed).most_common():
        print(f"  {intent:<20} {n}")

    # 4. source_count
    print("\n== source_count (baris gagal) ==")
    for sc, n in Counter(r["source_count"] for r in failed).most_common(10):
        print(f"  {str(sc):<8} {n}")

    # 5. Panjang pesan
    def bucket(text: str) -> str:
        n = len((text or "").strip())
        if n == 0:
            return "kosong"
        if n <= 10:
            return "<=10 char"
        if n <= 25:
            return "11-25 char"
        if n <= 60:
            return "26-60 char"
        if n <= 150:
            return "61-150 char"
        return ">150 char"

    print("\n== panjang pesan (gagal) ==")
    for b, n in Counter(bucket(r["message_preview"]) for r in failed).most_common():
        print(f"  {b:<12} {n}")

    # 6. Grup per teks
    groups: dict[str, dict] = {}
    for r in failed:
        key = norm(r["message_preview"])
        g = groups.setdefault(key, {
            "count": 0,
            "raw": (r["message_preview"] or "").strip(),
            "statuses": Counter(),
            "intents": Counter(),
            "error_codes": Counter(),
            "sensitive": 0,
            "last_seen": None,
        })
        g["count"] += 1
        g["statuses"][(r["response_status"], r["retrieval_status"] or "-")] += 1
        g["intents"][r["intent"] or "-"] += 1
        g["error_codes"][r["error_code"] or "-"] += 1
        g["sensitive"] += 1 if r["is_sensitive_input"] else 0
        ts = r["created_at"].replace(tzinfo=timezone.utc).astimezone(WIB).strftime("%Y-%m-%d %H:%M")
        if g["last_seen"] is None or ts > g["last_seen"]:
            g["last_seen"] = ts

    print(f"\n== grup teks unik: {len(groups)} (dari {len(failed)} baris gagal) ==")
    print("  10 grup teratas:")
    top = sorted(groups.items(), key=lambda kv: -kv[1]["count"])[:10]
    for key, g in top:
        st = ", ".join(f"{a}/{b} x{n}" for (a, b), n in g["statuses"].most_common(2))
        print(f"  {g['count']:>3}x  [{st}]  {g['raw'][:90]!r}")

    # 7. Distribusi per status dominan -> contoh teks
    print("\n== contoh teks per status dominan ==")
    by_status: dict[tuple, list] = defaultdict(list)
    for key, g in groups.items():
        dominant = g["statuses"].most_common(1)[0][0]
        by_status[dominant].append((g["count"], g["raw"][:100]))
    for st, items in sorted(by_status.items(), key=lambda kv: -len(kv[1])):
        print(f"\n  -- {st[0]} / {st[1]} ({len(items)} grup unik) --")
        for n, raw in sorted(items, reverse=True)[:8]:
            print(f"     {n:>3}x {raw!r}")

    # 8. Waktu
    print("\n== distribusi jam (WIB) baris gagal ==")
    hourly = Counter(r["created_at"].replace(tzinfo=timezone.utc).astimezone(WIB).hour for r in failed)
    print("  " + " ".join(f"{h:02d}:{hourly.get(h,0)}" for h in range(24)))

    # 9. Per hari terakhir
    print("\n== 10 hari terakhir: total vs gagal ==")
    per_day_total = Counter(r["created_at"].replace(tzinfo=timezone.utc).astimezone(WIB).date() for r in rows)
    per_day_fail = Counter(r["created_at"].replace(tzinfo=timezone.utc).astimezone(WIB).date() for r in failed)
    for day in sorted(per_day_total)[-10:]:
        t, f = per_day_total[day], per_day_fail.get(day, 0)
        print(f"  {day}  total {t:>3}  gagal {f:>3}  ({100*f/max(t,1):.1f}%)")

    out = os.path.join(os.environ.get("LOCALAPPDATA", "."), "Temp", "failed_analysis.json")
    payload = {
        "days": DAYS,
        "total": total,
        "failed": len(failed),
        "combos": {f"{a}/{b}": n for (a, b), n in combos.items()},
        "error_codes": dict(Counter(r["error_code"] or "(null)" for r in failed)),
        "intents": dict(Counter(r["intent"] or "(null)" for r in failed)),
        "source_counts": {str(k): v for k, v in Counter(r["source_count"] for r in failed).items()},
        "groups": [
            {
                "text": g["raw"],
                "count": g["count"],
                "statuses": {f"{a}/{b}": n for (a, b), n in g["statuses"].items()},
                "intents": dict(g["intents"]),
                "error_codes": dict(g["error_codes"]),
                "sensitive": g["sensitive"],
                "last_seen": g["last_seen"],
            }
            for _, g in sorted(groups.items(), key=lambda kv: -kv[1]["count"])
        ],
    }
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print(f"\nJSON: {out}")


if __name__ == "__main__":
    main()
