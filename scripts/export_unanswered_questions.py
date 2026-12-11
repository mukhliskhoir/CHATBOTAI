"""Hasilkan dokumen daftar pertanyaan gagal dijawab DARA, dikelompokkan per topik.

Fase ini HANYA membuat daftar/kelompok; belum ada tindakan lanjutan.
Jalankan: .venv\\Scripts\\python.exe scripts\\export_unanswered_questions.py [hari]
Keluaran: docs/pertanyaan-gagal-dara-<tanggal>.md
"""
from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services import chat_history_service as svc  # noqa: E402

STATUS_LABEL = {
    "NO_CONTEXT": "Tidak ada konteks dokumen yang cocok",
    "ERROR": "Error saat memproses",
    "TIMEOUT": "Waktu proses habis (timeout)",
    "BLOCKED": "Diblokir guardrail",
    "TARIF_NOT_AVAILABLE": "Tarif tidak tersedia di data",
    "PARTIAL": "Konteks hanya sebagian",
    "SUCCESS": "Sukses (tidak termasuk gagal)",
}


def build(days: int) -> tuple[str, int]:
    rows = svc.unanswered_groups(days=days, limit=2000)
    by_topic: dict[str, list[dict]] = defaultdict(list)
    for item in rows:
        by_topic[item["topic"]].append(item)

    total_hits = sum(item["count"] for item in rows)
    lines = [
        f"# Pertanyaan Gagal Dijawab — Chatbot AI DARA",
        "",
        f"- Periode analisa: **{days} hari terakhir** (s.d. {datetime.now():%d %b %Y %H:%M} WIB)",
        f"- Sumber: `rag.chat_audit_logs` (hanya pertanyaan pengunjung; jawaban bot tidak tersimpan)",
        f"- **{len(rows)} pertanyaan unik** gagal · **{total_hits} kejadian**",
        "- Nama pada pertanyaan disamarkan (`A****`) sesuai kebijakan PII portal admin.",
        "- Dokumen ini baru **pengelompokan daftar**. Tindak lanjut (buat dokumen KB, tambah FAQ,",
        "  perbaiki dokumen sumber) dikerjakan pada fase berikutnya.",
        "",
        "## Ringkasan per topik",
        "",
        "| Topik | Pertanyaan unik | Kejadian | Status dominan |",
        "| --- | ---: | ---: | --- |",
    ]
    for topic, items in sorted(by_topic.items(), key=lambda kv: -sum(i["count"] for i in kv[1])):
        dominant = defaultdict(int)
        for item in items:
            for status, n in item["statuses"].items():
                dominant[status] += n
        top_status = max(dominant.items(), key=lambda kv: kv[1]) if dominant else ("-", 0)
        lines.append(
            f"| {topic} | {len(items)} | {sum(i['count'] for i in items)} | "
            f"{STATUS_LABEL.get(top_status[0], top_status[0])} ({top_status[1]}x) |"
        )

    lines += ["", "---", ""]
    for topic, items in sorted(by_topic.items(), key=lambda kv: -sum(i["count"] for i in kv[1])):
        lines += [f"## {topic}", ""]
        lines += ["| # | Pertanyaan (disamarkan) | Kejadian | Terakhir | Status |", "| ---: | --- | ---: | --- | --- |"]
        for idx, item in enumerate(sorted(items, key=lambda i: -i["count"]), start=1):
            statuses = ", ".join(
                f"{STATUS_LABEL.get(s, s)}×{n}" for s, n in sorted(item["statuses"].items(), key=lambda kv: -kv[1])
            )
            question = item["question"].replace("|", "\\|").replace("\n", " ").strip()
            if len(question) > 160:
                question = question[:157] + "…"
            lines.append(f"| {idx} | {question} | {item['count']} | {item['last_seen']} | {statuses} |")
        lines.append("")

    lines += [
        "## Catatan metode",
        "",
        "- \"Gagal\" = `retrieval_status` NO_CONTEXT/ERROR/TIMEOUT/BLOCKED/PARTIAL atau",
        "  `response_status` ERROR/TIMEOUT/BLOCKED, plus intent di luar cakupan KB.",
        "- Pertanyaan dianggap sama bila teks (setelah normalisasi huruf kecil) identik —",
        "  variasi ejaan tidak digabung pada fase ini.",
        "- Pesan sangat pendek (<6 karakter) dan sapaan/nama panggilan tidak dihitung.",
        f"- Dibuat otomatis oleh `scripts/export_unanswered_questions.py` pada {datetime.now():%Y-%m-%d %H:%M}.",
        "",
    ]
    return "\n".join(lines), total_hits


def main() -> int:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    text, hits = build(days)
    out = ROOT / "docs" / f"pertanyaan-gagal-dara-{datetime.now():%Y%m%d}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"OK {out} ({len(text)} chars, {hits} kejadian)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
