import asyncio

from app.services.hybrid_router import answer_question_hybrid
from app.services.offline_detector import force_open, force_closed
from app.services.rag_service import answer_question as rag
from app.repositories.database import db_connection

# Pastikan data KB tersedia: jadwal dokter + FAQ
with db_connection() as c:
    q = c.cursor()
    q.execute("SELECT title, COUNT(*) FROM rag.kb_documents d JOIN rag.kb_chunks ch ON ch.document_id=d.document_id WHERE d.is_active=1 GROUP BY title ORDER BY COUNT(*) DESC")
    print("DOKUMEN:", q.fetchall())

tests = [
    "jadwal klinik anak?",
    "jadwal dr. TIARA NURLITA?",
    "Apakah RSUD Prof. Dr. Margono Soekarjo melayani pasien BPJS?",
    "Apa saja persyaratan pendaftaran bagi pasien BPJS/ JKN?",
    "jam besuk pasien rawat inap?",
    "dimana lokasi rsms?",
    "info yang tidak ada di KB sama sekali apa pun ceritanya?",
]

print("\n=== MODE OFFLINE (tanpa LLM) ===")
force_open(120)
async def main():
    for q in tests:
        res = await answer_question_hybrid(q, rag)
        print(f"\nQ: {q}")
        print(f"  status={res['retrieval_status']} src={res['sources']}")
        print(f"  A: {res['answer'][:280]}")

    print("\n=== MODE ONLINE (LLM aktif) ===")
    force_closed()
    for q in ["jam besuk pasien rawat inap?", "halo apa kabar?"]:
        try:
            res = await answer_question_hybrid(q, rag)
            print(f"\nQ: {q}")
            print(f"  status={res['retrieval_status']} src={res['sources']}")
            print(f"  A: {res['answer'][:280]}")
        except Exception as e:
            print(f"  ERROR: {type(e).__name__}: {e}")

asyncio.run(main())
