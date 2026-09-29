"""Uji offline 3 jalur fallback keyword/raw-chunk di rag_service (monkeypatch kegagalan)."""
import sys, asyncio
sys.path.insert(0, r"E:\filesharing\AI-RAG-RSMS")
from app.services import rag_service, embedding_service, retrieval_service, chat_service

Q = "kalau biaya naik kelas dari kelas 2 ke kelas 1?"

async def main():
    # Skenario 1: embedding timeout (penyebab error 29 Sep 07:20)
    def boom(*a, **k): raise TimeoutError("simulasi gateway embedding mati")
    orig = embedding_service.embedding_service.get_query_embedding
    embedding_service.embedding_service.get_query_embedding = boom
    r = await rag_service.answer_question(Q)
    print("S1 embed timeout ->", r["retrieval_status"], "|", r["answer"][:110].replace("\n", " "))
    assert r["answer"] != rag_service.GATEWAY_DOWN_ANSWER, "S1 masih kendala!"
    embedding_service.embedding_service.get_query_embedding = orig

    # Skenario 2: retrieval vektor timeout (embedding sengaja sukses)
    ok_vec = orig(Q)
    def fake_embed(*a, **k): return ok_vec
    embedding_service.embedding_service.get_query_embedding = fake_embed
    def slow(*a, **k):
        import time
        time.sleep(10)  # sync: dipanggil via asyncio.to_thread
    orig2 = retrieval_service.search_knowledge_base
    rag_service.search_knowledge_base = slow
    r = await rag_service.answer_question(Q)
    print("S2 retrieval timeout ->", r["retrieval_status"], "|", r["answer"][:110].replace("\n", " "))
    assert "RETRIEVAL" in r["retrieval_status"], f"S2 bukan jalur retrieval! -> {r['retrieval_status']}"
    assert r["answer"] != rag_service.GATEWAY_DOWN_ANSWER, "S2 masih kendala!"
    rag_service.search_knowledge_base = orig2
    embedding_service.embedding_service.get_query_embedding = orig

    # Skenario 3: LLM generasi jawaban timeout (embed+retrieval normal)
    async def boom3(*a, **k): raise asyncio.TimeoutError()
    orig3 = rag_service.chat_service.generate_answer
    rag_service.chat_service.generate_answer = boom3
    r = await rag_service.answer_question(Q)
    print("S3 gen timeout ->", r["retrieval_status"], "|", r["answer"][:110].replace("\n", " "))
    assert r["answer"] != rag_service.GATEWAY_DOWN_ANSWER, "S3 masih kendala!"
    rag_service.chat_service.generate_answer = orig3

    # Skenario 4: normal masih normal (regresi)
    r = await rag_service.answer_question(Q)
    print("S4 normal ->", r["retrieval_status"], "|", r["answer"][:110].replace("\n", " "))

asyncio.run(main())
print("SEMUA SKENARIO LULUS")
