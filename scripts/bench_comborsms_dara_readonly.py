"""Read-only benchmark COMBORSMS untuk DARA.
Membandingkan 24 query rewrite produksi dan jawaban RAG generation dengan
COMBORSMS vs model produksi, tanpa mengubah .env/DB/service.
"""
import asyncio
import json
import statistics
import time
from pathlib import Path

from app.core.config import settings
from app.services.chat_service import ChatService
from app.services.hybrid_router import _LLM_REWRITE_PROMPT
from app.services.rag_service import answer_question

OUT = Path("scripts/bench_comborsms_dara_readonly_results.json")
REWRITE_QUERIES = [
    "saya mau pindah kamar dari kelas 3 ke kelas 1 apakah bisa",
    "kapan bisa ambil hasil lab darah",
    "dok saya mau kontrol tapi dokternya lupa nama pasien lama",
    "biaya naik kelas bpjs dari kelas 2 ke kelas 1 gimana",
    "sakit jantug mau daftar poli jantung",
    "jam buka laboratorium berapa si mas",
    "dokter anak hari sabtu ada tidak",
    "cara daftar pasien baru pakai bpjs",
    "mau periksa mata harus ke poli mana",
    "surat rujukan saya habis bagaimana",
    "hasil radiologi ambil dimana",
    "jam pelayanan farmasi sampai jam berapa",
    "rawat inap bisa pakai bpjs tidak",
    "lokasi pendaftaran online dimana",
    "kalau batal daftar bagaimana",
    "mau kontrol tapi kartu pasien hilang",
    "jadwal dokter spesialis kandungan kapan",
    "dokter tht hari apa praktik",
    "ada kamar kelas 1 tidak",
    "parkir motor dimana ya",
    "minta rekam medis caranya gimana",
    "mau pindah faskes bpjs ke rs margono",
    "poli paru buka hari apa",
    "keluarga mau besuk pasien aturan nya apa",
]
RAG_QUERIES = [
    "jam besuk rawat inap",
    "jadwal dokter spesialis mata",
    "jadwal dokter anak",
    "jadwal dokter tht",
    "jam pelayanan rawat jalan",
    "cara pendaftaran pasien baru",
    "tarif parkir rumah sakit",
    "lokasi pendaftaran",
    "syarat naik kelas rawat inap bpjs",
    "cara mengambil rekam medis",
    "jadwal poli paru",
    "kontak rumah sakit",
]


def call_sync(service, model, messages, max_tokens):
    t0 = time.perf_counter()
    try:
        text = service._generate_sync(messages, model, max_tokens=max_tokens)
        return {"ok": True, "sec": round(time.perf_counter() - t0, 3), "text": text}
    except Exception as exc:
        return {"ok": False, "sec": round(time.perf_counter() - t0, 3), "error": str(exc)[:300]}


def quality_rewrite(text):
    text = (text or "").strip()
    low = text.casefold()
    return {
        "nonempty": bool(text),
        "not_truncated_marker": not low.endswith(("task:", "…", "...")),
        "short": len(text.split()) <= 18,
        "not_answer_like": not any(x in low for x in ("berikut", "tentu", "anda dapat", "silakan hubungi")),
    }


async def main():
    service = ChatService()
    production = settings.rewrite_model or settings.router_model
    models = {"comborsms": "COMBORSMS", "production_rewrite": production}
    report = {
        "meta": {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "gateway": settings.router_base_url,
            "models": models,
            "read_only": True,
        },
        "rewrite": {},
        "rag_generation": {},
    }

    for label, model in models.items():
        rows = []
        for q in REWRITE_QUERIES:
            r = await asyncio.to_thread(
                call_sync, service.for_timeout(15), model,
                [{"role": "system", "content": _LLM_REWRITE_PROMPT}, {"role": "user", "content": q}],
                settings.rewrite_max_tokens,
            )
            r["query"] = q
            if r["ok"]:
                r["quality"] = quality_rewrite(r["text"])
            rows.append(r)
        report["rewrite"][label] = rows

    # Ambil context & prompt RAG via pipeline normal sekali per query. Lalu replay
    # prompt yang SAMA ke model pembanding, sehingga yang dinilai hanya generation.
    original_generate = service.generate_answer
    captured = []

    async def capture_generate(messages):
        captured.append(messages)
        return "__CAPTURED__"

    import app.services.rag_service as rag
    original_rag_service = rag.chat_service.generate_answer
    rag.chat_service.generate_answer = capture_generate
    try:
        for q in RAG_QUERIES:
            captured.clear()
            t0 = time.perf_counter()
            try:
                base = await answer_question(q)
                capture_error = None
            except Exception as exc:
                base, capture_error = {}, str(exc)
            prompt = captured[-1] if captured else None
            item = {
                "query": q,
                "capture_sec": round(time.perf_counter() - t0, 3),
                "pipeline_status": base.get("retrieval_status"),
                "source_count": len(base.get("sources") or []),
                "prompt_captured": bool(prompt),
                "capture_error": capture_error,
                "models": {},
            }
            if prompt:
                for label, model in models.items():
                    item["models"][label] = await asyncio.to_thread(
                        call_sync, service, model, prompt, settings.chat_max_tokens
                    )
            report["rag_generation"].setdefault("cases", []).append(item)
    finally:
        rag.chat_service.generate_answer = original_rag_service

    def summarize(rows, key=None):
        vals = [r if key is None else r.get(key, {}) for r in rows]
        ok = [r for r in vals if r.get("ok")]
        return {
            "total": len(vals), "ok": len(ok), "failed": len(vals) - len(ok),
            "median_s": round(statistics.median([r["sec"] for r in ok]), 3) if ok else None,
            "max_s": round(max(r["sec"] for r in ok), 3) if ok else None,
        }

    report["summary"] = {"rewrite": {k: summarize(v) for k, v in report["rewrite"].items()}}
    cases = report["rag_generation"].get("cases", [])
    report["summary"]["rag_generation"] = {
        k: summarize([c.get("models", {}).get(k, {}) for c in cases]) for k in models
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"RESULT_FILE={OUT.resolve()}")


if __name__ == "__main__":
    asyncio.run(main())
