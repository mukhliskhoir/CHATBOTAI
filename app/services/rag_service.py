import asyncio
from typing import Any
import time
import logging
import re
from fastapi import HTTPException
from app.core.config import settings
from app.services.chat_service import chat_service
from app.services.embedding_service import embedding_service
from app.services.prompt_builder import build_messages, SYSTEM_PROMPT_NATURALIZE
from app.services.retrieval_service import search_knowledge_base
from app.services.router_service import classify_intent, answer_for_intent, try_deterministic_kb_route
from app.repositories.database import db_connection

NO_CONTEXT_ANSWER = (
    "Maaf, informasi tersebut belum tersedia pada Knowledge Base kami. "
    "Silakan hubungi petugas atau layanan resmi rumah sakit untuk konfirmasi."
)

GATEWAY_DOWN_ANSWER = (
    "Layanan chatbot sedang mengalami gangguan sementara. "
    "Silakan coba beberapa saat lagi atau hubungi petugas rumah sakit untuk bantuan."
)

logger = logging.getLogger(__name__)

def _build_sources(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    seen = set()
    for result in results:
        key = (result.get("document_id"), result.get("chunk_index"))
        if key in seen:
            continue
        seen.add(key)
        sources.append({
            "document_title": result.get("document_title"),
            "source_name": result.get("source_name"),
        })
    return sources


def rerank_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rerank hasil retrieval (sudah diurutkan by distance dari SQL).

    Strategi sederhana namun ampuh mencegah salah chunk / halu:
    - Sudah diurutkan naik by cosine_distance (SQL ORDER BY).
    - Tidak ada scoring ulang berat; urutan DB sudah benar.
    - Fungsi ini disiapkan sebagai titik extension (mis. MMR / cross-encoder)
      tanpa mengubah pemanggil.
    """
    return results


def filter_relevant_results(results: list[dict[str, Any]], max_distance: float) -> list[dict[str, Any]]:
    """Saring hasil retrieval agar tidak salah chunk / tidak halu.

    Aturan:
    - Hanya ambil chunk dengan cosine_distance <= max_distance (relevansi cukup).
    - Dedup per dokumen: hindari ≥2 chunk dari dokumen sama menyingkirkan konteks beda topik.
    - Batasi jumlah sesuai rag_top_k.
    """
    kept: list[dict[str, Any]] = []
    seen_docs: set[int] = set()
    for r in results:
        if r.get("cosine_distance", 1.0) > max_distance:
            continue
        doc_id = r.get("document_id")
        if doc_id in seen_docs:
            continue
        seen_docs.add(doc_id)
        kept.append(r)
        if len(kept) >= settings.rag_top_k:
            break
    return kept


def _fetch_chunks_by_category(category_code: str, title_keyword: str | None = None) -> list[dict[str, Any]]:
    """Ambil chunk aktif berdasarkan category_code tanpa embedding/vector search.
    Jika title_keyword diberikan, hanya ambil chunk dari dokumen yang judulnya mengandung keyword tersebut.
    """
    params: list[Any] = [category_code]
    title_filter = ""
    if title_keyword:
        title_filter = "AND LOWER(d.title) LIKE ?"
        params.append(f"%{title_keyword}%")

    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            f"""
            SELECT ch.chunk_text, d.title AS document_title,
                   s.source_name, ch.chunk_index, c.category_code,
                   ch.metadata_json
            FROM rag.kb_chunks ch
            INNER JOIN rag.kb_documents d ON d.document_id = ch.document_id
            INNER JOIN rag.kb_categories c ON c.category_id = d.category_id
            LEFT JOIN rag.kb_sources s ON s.source_id = d.source_id
            WHERE c.category_code = ?
              AND ch.is_active = 1
              AND d.is_active = 1
              {title_filter}
            ORDER BY ch.document_id, ch.chunk_index
            """,
            params,
        )
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


async def _direct_kb_answer(category_code: str, title_keyword: str | None = None, question: str = "") -> dict[str, Any] | None:
    """Jawab langsung dari KB tanpa embedding/vector search.
    Untuk jadwal dokter terstruktur, prioritaskan chunk yang nama klinik/dokternya
    disebut di pertanyaan agar fallback tidak mencampurkan klinik lain.
    """
    chunks = await asyncio.to_thread(_fetch_chunks_by_category, category_code, title_keyword)
    if not chunks:
        return None

    if title_keyword and "jadwal dokter" in title_keyword.lower() and question:
        normalized_question = " ".join(question.casefold().replace("?", " ").split())
        stop_words = {"jadwal", "dokter", "dr", "dr.", "poli", "klinik", "praktek", "praktik", "rsud", "rsms"}
        terms = [term for term in re.findall(r"[a-z0-9]+", normalized_question) if len(term) >= 3 and term not in stop_words]
        scored = []
        for chunk in chunks:
            text = (chunk.get("chunk_text") or "").casefold()
            first_line = text.splitlines()[0] if text else ""
            score = sum(3 if term in first_line else 1 for term in terms if term in text)
            if score:
                scored.append((score, chunk))
        if scored:
            best_score = max(score for score, _ in scored)
            chunks = [chunk for score, chunk in scored if score == best_score][:1]

    # Kumpulkan chunk unik untuk dijadikan context (batasi panjang agar LLM cepat)
    parts = []
    seen_texts = set()
    for chunk in chunks:
        text = (chunk.get("chunk_text") or "").strip()
        if text and text not in seen_texts:
            seen_texts.add(text)
            parts.append(text)
            # Batasi maksimal 2 chunk / ~1200 karakter agar generasi cepat & < timeout
            if len(parts) >= 2 or sum(len(p) for p in parts) > 1200:
                break

    if not parts:
        return None

    raw_answer = "\n\n".join(parts)

    sources = []
    seen = set()
    for chunk in chunks:
        key = (chunk.get("document_title"), chunk.get("source_name"))
        if key not in seen:
            seen.add(key)
            sources.append({
                "document_title": chunk.get("document_title"),
                "source_name": chunk.get("source_name"),
            })

    # Coba naturalisasi lewat LLM (tanpa embedding, jadi tetap cepat)
    try:
        context_block = "\n\n".join(f"[{i+1}] {p}" for i, p in enumerate(parts))
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT_NATURALIZE},
            {"role": "user", "content": (
                f"INFORMASI DARI KNOWLEDGE BASE:\n{context_block}\n\n"
                f"PERTANYAAN: {question}\n\n"
                "Tuliskan jawaban yang natural, ramah, dan mudah dipahami "
                "hanya dari informasi di atas. 3-6 kalimat, tanpa format Markdown."
            )},
        ]
        natural = await asyncio.wait_for(
            chat_service.generate_answer(messages),
            timeout=settings.timeout_deterministic_llm_s,
        )
        answer = natural
    except Exception as e:
        logger.warning(f"DETERMINISTIC naturalize failed ({type(e).__name__}), fallback raw: {str(e)[:120]}")
        # Fallback: tampilkan raw chunk jika LLM tidak tersedia
        answer = raw_answer

    return {
        "answer": answer,
        "sources": sources,
        "intent": "KNOWLEDGE_BASE",
        "retrieval_status": "DETERMINISTIC",
    }


async def _keyword_only_answer(question: str, status_tag: str) -> dict[str, Any] | None:
    """Jalur penyelamat saat vektor/LLM gagal: pencarian leksikal lokal.

    Dipakai ketika embedding timeout, retrieval vektor timeout, atau koneksi
    gateway mati — chatbot harus tetap menjawab dari KB (jawaban template bisa
    kurang luwes daripada hasil RAG penuh, tapi bukan 'kendala').
    Import dilakukan dalam fungsi: dispatcher_service mengimpor modul ini di
    level modul, sehingga import terbalik di sini akan berlingkar.

    Dua tingkat: (1) keyword persis (aman, sama dengan Layer 2 hybrid_router);
    (2) longgar >=60% token + unggul atas runner-up — hanya dipakai untuk
    pertanyaan yang benar-benar lolos dari semua layer lain.
    """
    from app.services.keyword_search import search_kb_keyword, _tokens
    from app.services.dispatcher_service import _template_for_chunk

    async def _run(fn, arg):
        return await asyncio.wait_for(asyncio.to_thread(fn, arg),
                                      timeout=settings.timeout_retrieval_s)

    hits: list[dict[str, Any]] = []
    try:
        hits = await _run(search_kb_keyword, question)
    except Exception as exc:
        logger.warning("KEYWORD FALLBACK ketat gagal (%s): %s", type(exc).__name__, str(exc)[:150])

    if not hits:
        # Tingkat longgar: skor overlap per chunk aktif.
        def _loose_scan(q: str) -> list[dict[str, Any]]:
            from app.repositories.database import db_connection
            from app.services.keyword_search import _fields
            qt_all = _tokens(q)
            if len(qt_all) < 2:
                return []
            with db_connection() as conn:
                cur = conn.cursor()
                cur.execute('''
                    SELECT ch.chunk_text, d.title AS document_title, s.source_name,
                           ch.chunk_index, LOWER(c.category_code) AS category_code,
                           ch.metadata_json, ch.chunk_id
                    FROM rag.kb_chunks ch
                    INNER JOIN rag.kb_documents d ON d.document_id = ch.document_id
                    INNER JOIN rag.kb_categories c ON c.category_id = d.category_id
                    LEFT JOIN rag.kb_sources s ON s.source_id = d.source_id
                    WHERE ch.is_active = 1 AND d.is_active = 1
                ''')
                rows = cur.fetchall()
            # Pass 1: token set per chunk + dokumen-frekuensi lokal utk IDF.
            parsed = []
            df: dict[str, int] = {}
            for row in rows:
                question_f, topic_f, answer_f, _ = _fields(row)
                hay = _tokens(question_f) | _tokens(topic_f) | _tokens(answer_f) | _tokens(row[0] or '')
                parsed.append((row, hay))
                for t in qt_all & hay:
                    df[t] = df.get(t, 0) + 1
            scored = {}
            for row, hay in parsed:
                ov = len(qt_all & hay)
                if ov >= 2 and ov / len(qt_all) >= 0.6:
                    item = dict(zip(('chunk_text', 'document_title', 'source_name',
                                     'chunk_index', 'category_code', 'metadata_json', 'chunk_id'), row))
                    # Skor = jumlah IDF token yang cocok: kata langka di KB
                    # ('naik', angka kelas) lebih menentukan daripada kata generik
                    # ('biaya') yang muncul di FAQ mana pun.
                    import math as _math
                    base = sum(
                        _math.log(len(rows) / (1 + df.get(t, 0)))
                        for t in qt_all & hay
                    )
                    # Spesifisitas judul dokumen: 'Kelas' pada judul
                    # 'Ringkasan Rute Kenaikan Kelas' mengalahkan 'FAQ RSMS'
                    # yang judulnya netral — pemecah seri, bukan penambah skor.
                    # Hanya token >=2 karakter: '1' di "Nomor FAQ: 1" bukan topik.
                    boost = len({t for t in qt_all if len(t) >= 2}
                                & _tokens(row[1] or ''))
                    title = row[1] or ''
                    cur_best = scored.get(title)
                    if not cur_best or (ov, base, boost) > cur_best[:3]:
                        scored[title] = (ov, base, boost, row[6], item)
            # Peringkat antar dokumen berbeda, bukan antar chunk — beberapa chunk
            # dari dokumen tarif yang sama tidak boleh saling membatalkan.
            ranked = sorted(scored.values(), key=lambda e: (-e[0], -e[1], -e[2], e[3]))
            # Seri sejati (ov, skor IDF, dan kekhususan judul sama rata) = ambigu
            # antar dokumen berbeda -> tolak, jangan tebak.
            if len(ranked) >= 2 and ranked[0][:3] == ranked[1][:3]:
                return []
            return [e[4] for e in ranked[:3]]
        try:
            hits = await _run(_loose_scan, question)
            if hits:
                status_tag = status_tag + "_LOOSE"
        except Exception as exc:
            logger.warning("KEYWORD FALLBACK longgar gagal (%s): %s", type(exc).__name__, str(exc)[:150])
            hits = []

    if not hits:
        return None
    best = hits[0]
    answer = _template_for_chunk(best, question) or (best.get("chunk_text") or "").strip()[:1500]
    if not answer:
        return None
    logger.info("KEYWORD FALLBACK [%s] answered dari '%s'", status_tag, best.get("document_title"))
    return {
        "answer": answer,
        "sources": [
            {
                "document_title": best.get("document_title"),
                "source_name": best.get("source_name"),
            }
        ],
        "intent": "KNOWLEDGE_BASE",
        "retrieval_status": status_tag,
    }


async def answer_question(message: str) -> dict[str, Any]:
    question = message.strip()

    # 0. Deterministic routing — DB only + LLM naturalisasi (tanpa embedding/vector search)
    t0 = time.monotonic()
    # Prioritaskan dispatcher sebelum route deterministic bawaan agar pertanyaan tarif
    # langsung masuk ke penanganan khusus tarif yang bersih (tanpa raw chunk LLM fallback).
    from app.services.dispatcher_service import dispatcher_service
    # Ambil chunks tarif/kategori untuk dispatcher
    try:
        from app.services.rag_service import _fetch_chunks_by_category
        candidates = _fetch_chunks_by_category("HARGA_TARIF", None)
        if candidates:
            dispatched = dispatcher_service.dispatch(question, candidates)
            if dispatched:
                elapsed = time.monotonic() - t0
                logger.info(f"EARLY TARIFF DISPATCH in {elapsed:.3f}s")
                return dispatched
    except Exception as e:
        logger.warning(f"Early tariff dispatch skipped: {e}")

    route = try_deterministic_kb_route(question)
    if route:
        category_code, title_keyword = route
        direct = await _direct_kb_answer(category_code, title_keyword, question)
        if direct:
            elapsed = time.monotonic() - t0
            logger.info(f"DETERMINISTIC ROUTE [{category_code}] in {elapsed:.3f}s")
            return direct

    # 1+2. Intent dan embedding dijalankan BERSAMAAN (independen).
    # Sebelumnya sekuensial: intent 2 dtk + embed 1 dtk = 3 dtk hanya untuk
    # mencapai retrieval; sekarang max(2, 1) = 2 dtk.
    t1 = time.monotonic()
    intent_task = asyncio.create_task(classify_intent(question))
    embed_task = asyncio.create_task(
        asyncio.to_thread(embedding_service.get_query_embedding, question)
    )
    intent = await intent_task
    routed = answer_for_intent(intent)
    if routed:
        embed_task.cancel()
        elapsed = time.monotonic() - t1
        logger.info(f"INTENT ROUTE [{routed.get('intent')}] in {elapsed:.3f}s")
        return {**routed, "sources": [], "retrieval_status": "ROUTED"}
    try:
        embeddings = [await embed_task]
        query_embedding = embeddings[0]
    except Exception as e:
        logger.error(f"EMBEDDING ERROR: {str(e)}", exc_info=True)
        # Jalur penyelamat: tetap jawab via keyword lokal, jangan 'kendala'.
        kb = await _keyword_only_answer(question, "KEYWORD_FALLBACK_EMBED")
        if kb:
            return kb
        return {
            "answer": GATEWAY_DOWN_ANSWER,
            "sources": [],
            "retrieval_status": "ERROR",
        }
    logger.info(f"INTENT+EMBEDDING in {time.monotonic() - t1:.3f}s")

    # 3. Retrieval (DB blocking, wrap thread + timeout)
    t3 = time.monotonic()
    try:
        retrieval = await asyncio.wait_for(
            asyncio.to_thread(
                search_knowledge_base,
                query=question,
                top_k=settings.rag_top_k,
                query_embedding=query_embedding,
            ),
            timeout=settings.timeout_retrieval_s,
        )
    except asyncio.TimeoutError:
        logger.error("RETRIEVAL timeout")
        # Vektor search tidak sempat — coba leksikal lokal sebelum menyerah.
        kb = await _keyword_only_answer(question, "KEYWORD_FALLBACK_RETRIEVAL")
        if kb:
            return kb
        return {
            "answer": GATEWAY_DOWN_ANSWER,
            "sources": [],
            "retrieval_status": "ERROR",
        }
    reranked = rerank_results(retrieval["results"])
    relevant_results = filter_relevant_results(reranked, settings.rag_max_cosine_distance)
    # FAQ Excel adalah pasangan pertanyaan-jawaban atomik. Jika chunk FAQ menjadi
    # hasil teratas, jangan campurkan dokumen umum lain ke prompt karena dapat
    # menambahkan informasi lama yang tidak ada pada jawaban FAQ resmi.
    if relevant_results and (relevant_results[0].get("document_title") or "").casefold() == "faq rsms":
        relevant_results = relevant_results[:1]
    logger.info(f"RETRIEVAL in {time.monotonic() - t3:.3f}s")

    if not relevant_results:
        return {"answer": NO_CONTEXT_ANSWER, "sources": [], "retrieval_status": "NO_CONTEXT"}

    # 4. Generasi Jawaban (async + timeout internal)
    t4 = time.monotonic()
    try:
        messages = build_messages(question, relevant_results)
        answer = await asyncio.wait_for(
            chat_service.generate_answer(messages),
            timeout=settings.timeout_llm_s,
        )
    except (asyncio.TimeoutError, Exception) as e:
        logger.error(f"LLM GENERATION TIMEOUT or error: {e}", exc_info=True)
        # Konteks KB sudah ada di tangan; naturalisasi LLM gagal.
        # Sampaikan teks chunk apa adanya — jawaban kasar lebih berguna
        # daripada "kendala". FAQ dipangkas ke bagian Jawaban.
        from app.services import response_templates as rt
        raw_text = (relevant_results[0].get("chunk_text") or "").strip()
        if raw_text:
            if re.search(r"(?im)^\s*Jawaban\s*:", raw_text):
                answer = rt.faq_fallback(raw_text, "")
            else:
                answer = raw_text[:1500]
            if answer:
                logger.info("RAW-CHUNK ANSWER (LLM generation gagal)")
                return {
                    "answer": answer,
                    "sources": _build_sources(relevant_results[:1]),
                    "intent": "KNOWLEDGE_BASE",
                    "retrieval_status": "RAW_CONTEXT_FALLBACK",
                }
        kb = await _keyword_only_answer(question, "KEYWORD_FALLBACK_GEN")
        if kb:
            return kb
        return {
            "answer": GATEWAY_DOWN_ANSWER,
            "sources": [],
            "retrieval_status": "ERROR",
        }

    logger.info(f"LLM GENERATION in {time.monotonic() - t4:.3f}s")

    logger.info(f"TOTAL RAG PIPELINE in {time.monotonic() - t0:.3f}s")
    return {
        "answer": answer,
        "sources": _build_sources(relevant_results),
        "retrieval_status": "SUCCESS"
    }
