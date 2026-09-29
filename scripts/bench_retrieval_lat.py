import sys, time, statistics, asyncio
sys.path.insert(0, r"E:\filesharing\AI-RAG-RSMS")
from app.core.config import settings
from app.services.embedding_service import embedding_service
from app.services.retrieval_service import search_knowledge_base

print("timeout_embedding_s =", settings.timeout_embedding_s)
print("timeout_retrieval_s =", settings.timeout_retrieval_s)
print("timeout_llm_s =", settings.timeout_llm_s, "| timeout_total_s =", settings.timeout_total_s)
print("timeout_rewrite_s =", settings.timeout_rewrite_s, "| rewrite_max_tokens =", settings.rewrite_max_tokens)
print("timeout_intent_s =", settings.timeout_intent_s)
print("timeout_deterministic_llm_s =", settings.timeout_deterministic_llm_s)

qs = ["biaya naik kelas rawat inap", "jam pelayanan farmasi", "jadwal dokter anak", "pendaftaran rawat jalan bpjs"]
emb_times, ret_times = [], []
for q in qs:
    t0 = time.perf_counter(); e = embedding_service.get_query_embedding(q); emb_times.append(time.perf_counter()-t0)
    t1 = time.perf_counter(); r = search_knowledge_base(query=q, top_k=settings.rag_top_k, query_embedding=e); ret_times.append(time.perf_counter()-t1)
    print(f"  '{q}': embed={emb_times[-1]:.2f}s retrieval={ret_times[-1]:.2f}s hits={len(r['results'])}")
print(f"RETRIEVAL vs SQL vector (remote {settings.db_server}): min={min(ret_times):.2f} median={statistics.median(ret_times):.2f} max={max(ret_times):.2f}")
