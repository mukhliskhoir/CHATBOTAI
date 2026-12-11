"""Read-only E2E simulation DARA with COMBORSMS ONLY as rewrite model.
Does not alter .env, DB, or running Uvicorn. Monkey-patches the in-process
rewrite function, then executes the normal hybrid router for 24 test queries.
"""
import asyncio
import json
import time
from pathlib import Path

from app.core.config import settings
from app.services.chat_service import ChatService
import app.services.hybrid_router as hr
from app.services.hybrid_router import _LLM_REWRITE_PROMPT
from app.services.rag_service import answer_question

OUT = Path("scripts/simulate_comborsms_rewrite_e2e_results.json")
QUERIES = [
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


async def comborsms_rewrite(question: str) -> str:
    # Same production rewrite prompt/tokens; only model is substituted.
    service = ChatService().for_timeout(15)
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(
                service._generate_sync,
                [{"role": "system", "content": _LLM_REWRITE_PROMPT},
                 {"role": "user", "content": question}],
                "COMBORSMS",
                settings.rewrite_max_tokens,
            ),
            timeout=15,
        )
    except Exception as exc:
        return question


async def main():
    original = hr._rewrite_query_with_llm
    rewrite_events = []

    async def traced_rewrite(question: str) -> str:
        t0 = time.perf_counter()
        rewritten = await comborsms_rewrite(question)
        rewrite_events.append({
            "input": question,
            "output": rewritten,
            "sec": round(time.perf_counter() - t0, 3),
            "changed": rewritten.strip() != question.strip(),
        })
        return rewritten

    hr._rewrite_query_with_llm = traced_rewrite
    rows = []
    try:
        for query in QUERIES:
            before = len(rewrite_events)
            t0 = time.perf_counter()
            try:
                result = await hr.answer_question_hybrid(query, answer_question)
                row = {
                    "query": query,
                    "total_sec": round(time.perf_counter() - t0, 3),
                    "retrieval_status": result.get("retrieval_status"),
                    "intent": result.get("intent"),
                    "sources": result.get("sources", []),
                    "answer": result.get("answer", ""),
                    "rewrite": rewrite_events[-1] if len(rewrite_events) > before else None,
                }
            except Exception as exc:
                row = {"query": query, "total_sec": round(time.perf_counter() - t0, 3), "error": str(exc)}
            rows.append(row)
            print(json.dumps({
                "q": query, "sec": row["total_sec"], "status": row.get("retrieval_status"),
                "rewrite": (row.get("rewrite") or {}).get("output"),
                "answer": (row.get("answer") or row.get("error", ""))[:130],
            }, ensure_ascii=False))
    finally:
        hr._rewrite_query_with_llm = original
    report = {"meta": {"read_only": True, "rewrite_model": "COMBORSMS", "answer_model_unchanged": settings.router_model}, "rows": rows}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESULT_FILE=" + str(OUT.resolve()))


if __name__ == "__main__":
    asyncio.run(main())
