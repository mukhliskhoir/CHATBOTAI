"""Hybrid router: jawab tanpa LLM bila memungkinkan; LLM hanya sebagai pelengkap.

Pipeline:
  0. Guardrail safety (emergency / medical advice) — tetap prioritas.
  1. Deterministic keyword routing (existing).
  1.5 Metadata dispatcher (sinonim + prioritas kategori) — tangkap pertanyaan
       yang lewat dari Layer 1 tapi sebenarnya ada jawaban deterministic di KB.
  2. Template response dari data terstruktur (jadwal / FAQ / generic chunk).
  3. Keyword search sebagai pencarian lokal tanpa embedding.
  4. LLM (embedding + generasi) hanya dijalankan jika mode sehat & langkah 0-3 gagal.

Semua langkah 1-3 berjalan 100% lokal tanpa token. LLM dipanggil hanya bila
offline_detector.llm_available() True.
"""

import asyncio
import logging
import re
from typing import Any

from app.services.dispatcher_service import _extract_clinic_terms, _template_for_chunk
from app.services import response_templates as rt
from app.services.keyword_search import search_kb_keyword
from app.services.offline_detector import llm_available, record_failure, record_success
from app.services.router_service import (
    answer_for_intent,
    try_deterministic_kb_route,
    _contains_emergency_keyword,
    _contains_medical_advice_keyword,
)

logger = logging.getLogger(__name__)


# Awalan/akhiran umum yang sering diucapkan pasien dan tidak membawa intent.
# Dihapus agar query lebih fokus ke kata kunci inti.
_PREFIXES = [
    "saya mau tanya",
    "saya mau nanya",
    "saya ingin tanya",
    "saya ingin nanya",
    "mohon info",
    "mohon informasi",
    "tolong beri",
    "tolong kasih",
    "tolong info",
    "bisa kasih",
    "bisa beri",
    "apakah ada",
    "ada yang bisa",
    "mau nanya",
    "mau tanya",
    "nanya dong",
    "tanya dong",
    "ingin tahu",
    "saya mau",
    "saya ingin",
    "tolong",
    "mohon",
    "info",
    "informasi",
    "bisa",
    "ada",
]
_SUFFIXES = [
    "ga",
    "kah",
    "ya",
    "dong",
    "nih",
    "sih",
    "kok",
    "gimana",
    "apakah",
    "bagaimana",
    "gimana",
    "tolong",
    "mohon",
    "bisa",
    "ga",
]


def _strip_noise(q: str) -> str:
    text = q.lower()
    text = re.sub(r"[\r\n]+", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for pref in sorted(_PREFIXES, key=len, reverse=True):
        if text.startswith(pref + " "):
            text = text[len(pref) + 1 :].strip()
    for suf in sorted(_SUFFIXES, key=len, reverse=True):
        if text.endswith(" " + suf):
            text = text[: -(len(suf) + 1)].strip()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _score_chunk(chunk: dict[str, Any], terms: list[str]) -> int:
    text = (chunk.get("chunk_text") or "").casefold()
    title = (chunk.get("document_title") or "").casefold()
    first_line = text.splitlines()[0] if text else ""
    # Route spesifik sering memakai kata yang hanya terdapat pada judul, misalnya
    # "alamat" → dokumen Lokasi dan "besuk" → Informasi Jam Besuk.
    return sum(
        4 if t in title else 3 if t in first_line else 1
        for t in terms
        if t in text or t in title
    )


def _pick_best_chunk(chunks: list[dict[str, Any]], question: str) -> dict[str, Any] | None:
    if not chunks:
        return None
    terms = _extract_clinic_terms(question)
    # Sinonim hanya untuk pemilihan deterministic yang sudah difilter kategori.
    # "alamat" harus dapat memilih dokumen berjudul "Lokasi", tanpa membuat
    # keyword search global mencocokkan dokumen yang tidak terkait.
    selection_synonyms = {
        "alamat": "lokasi",
        "jenguk": "besuk",
        "darurat": "igd",
        "emergency": "igd",
        "telepon": "lokasi",
    }
    for term, synonym in selection_synonyms.items():
        if term in terms and synonym not in terms:
            terms.append(synonym)
    scored = []
    for chunk in chunks:
        score = _score_chunk(chunk, terms)
        text = (chunk.get("chunk_text") or "").casefold()
        # Untuk route lokasi/alamat/kontak, blok kedudukan memuat alamat dan
        # nomor resmi; profil sejarah tidak boleh mengalahkannya hanya karena
        # muncul lebih dahulu dalam dokumen yang sama.
        if ("alamat" in terms or "lokasi" in terms or "telepon" in terms or "nomor" in terms) and "kedudukan rumah sakit" in text:
            score += 10
        scored.append((score, chunk))
    scored.sort(key=lambda x: x[0], reverse=True)
    best_score = scored[0][0]
    if best_score == 0:
        return None
    return scored[0][1]


async def answer_question_hybrid(question: str, rag_fallback) -> dict[str, Any]:
    """Pertanyaan diproses melalui pipeline hybrid."""
    from app.services.rag_service import NO_CONTEXT_ANSWER

    # Normalisasi ringan untuk kurangi noise bahasa alami pasien.
    question = _strip_noise(question)

    # ---------- Layer 0: safety ----------
    if _contains_emergency_keyword(question):
        routed = answer_for_intent("EMERGENCY")
        if routed:
            return {
                "answer": routed["answer"],
                "sources": [],
                "intent": "EMERGENCY",
                "retrieval_status": "ROUTED",
            }

    if _contains_medical_advice_keyword(question):
        routed = answer_for_intent("MEDICAL_ADVICE")
        if routed:
            return {
                "answer": routed["answer"],
                "sources": [],
                "intent": "MEDICAL_ADVICE",
                "retrieval_status": "ROUTED",
            }

    # Istilah singkat yang dapat merujuk beberapa informasi tidak boleh dipaksa
    # ke satu dokumen. Minta konteks agar jawaban tidak mengarang.
    short_clarifications = {
        "rujukan": "Agar informasinya tepat, apakah yang ingin ditanyakan adalah rujukan untuk rawat jalan atau IGD? Silakan tuliskan pertanyaannya lebih lengkap.",
        "bayar": "Agar informasinya tepat, pembayaran yang ingin ditanyakan apakah metode pembayaran, waktu pembayaran, atau rincian biaya?",
        "kamar": "Agar informasinya tepat, apakah yang ingin ditanyakan adalah kelas kamar rawat inap, fasilitas kamar, atau ketersediaan kamar?",
    }
    normalized_short = question.strip().casefold().rstrip("?")
    if normalized_short in short_clarifications:
        return {
            "answer": short_clarifications[normalized_short],
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "ROUTED",
        }

    # Schedule lookup is entity-specific: never fall through to unrelated FAQ/RAG.
    # Pengecualian: pertanyaan navigasi ("di mana saya BISA MELIHAT jadwal ...")
    # bukan pencarian entitas — biarkan lanjut ke keyword search (FAQ topik jadwal).
    schedule_navigation = bool(re.fullmatch(r"(?:jadwal\s+)?dokter\??", question.strip(), re.I))
    schedule_entity = (
        re.search(r"\b(jadwal|praktik|praktek)\b", question, re.I)
        and re.search(r"\b(dokter|dr|drg|spesialis|klinik|poli)\b", question, re.I)
    ) or bool(re.fullmatch(r"(?:dokter|poli|klinik)\s+anak\??", question.strip(), re.I))
    if (
        schedule_entity
        and not schedule_navigation
        and not re.search(r"\b(melihat|lihat|cek|check|website|situs|aplikasi|online)\b", question, re.I)
    ):
        from app.services.rag_service import _fetch_chunks_by_category
        chunks = await asyncio.to_thread(_fetch_chunks_by_category, "INFO_RS", "jadwal dokter")
        terms = _extract_clinic_terms(question)
        matches = []
        for chunk in chunks:
            lines = [line for line in chunk['chunk_text'].splitlines() if line.strip()]
            if not lines or not terms:
                continue
            header = lines[0]
            clinic = header.split(' - ', 1)[0]
            clinic_words = set(re.findall(r"[a-z0-9]+", clinic.casefold())) - {'klinik', 'dan'}
            query_words = set(terms)
            # Full specialty identity avoids Anak matching Bedah Anak.
            if clinic_words and clinic_words.issubset(query_words) and all(t in header.casefold() for t in terms):
                matches.append((chunk, header, rt._format_jadwal_from_chunk(chunk['chunk_text'])))
                continue
            doctor_lines = [line for line in lines[1:] if line.lstrip().startswith('-') and all(t in re.findall(r"[a-z0-9]+", line.split(':', 1)[0].casefold()) for t in terms)]
            if doctor_lines:
                focused = header + '\n' + '\n'.join(doctor_lines)
                matches.append((chunk, header, rt._format_jadwal_from_chunk(focused)))
        if not matches:
            return {"answer": "Maaf, saya belum menemukan jadwal yang cocok. Mohon sebutkan nama dokter atau spesialis/klinik yang lebih lengkap. Jadwal tidak akan saya ambil dari klinik lain.", "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "NO_CONTEXT"}
        # Satu unit -> jawaban jadwal biasa; beberapa unit -> satu pengantar,
        # blok terformat per unit, satu penutup konfirmasi (tanpa duplikasi).
        if len(matches) == 1:
            answer = f"Berikut jadwal kliniknya:\n\n{matches[0][2]}\n\n{rt.SCHEDULE_CONFIRM_TAIL}"
        else:
            body = "\n\n".join(formatted for _, _, formatted in matches)
            answer = f"Berikut jadwal kliniknya:\n\n{body}\n\n{rt.SCHEDULE_CONFIRM_TAIL}"
        sources = [
            {"document_title": c.get('document_title'), "source_name": c.get('source_name')}
            for c, _, _ in matches
        ]
        return {"answer": answer, "sources": sources, "intent": "KNOWLEDGE_BASE", "retrieval_status": "DETERMINISTIC"}

    # ---------- Layer 1: deterministic routing (existing) ----------
    route = try_deterministic_kb_route(question)
    if route:
        from app.services.rag_service import _fetch_chunks_by_category

        category_code, title_keyword = route
        chunks = await asyncio.to_thread(
            _fetch_chunks_by_category, category_code, title_keyword
        )
        if chunks:
            best = _pick_best_chunk(chunks, question)
            answer = _template_for_chunk(best, question) if best else None
            if answer:
                return {
                    "answer": answer,
                    "sources": [
                        {
                            "document_title": best.get("document_title"),
                            "source_name": best.get("source_name"),
                        }
                    ],
                    "intent": "KNOWLEDGE_BASE",
                    "retrieval_status": "DETERMINISTIC",
                }

    # ---------- Layer 1.5: metadata dispatcher (sinonim + prioritas kategori) ----------
    from app.services.dispatcher_service import dispatcher_service

    dispatched = await dispatcher_service.fetch_and_dispatch(question)
    if dispatched:
        return dispatched

    # ---------- Layer 2: keyword search (lokal, tanpa embedding) ----------
    # Alias tarif yang singkat harus memilih FAQ tarif resmi yang sama. Jangan
    # gunakan rule kategori umum karena dokumen FAQ memuat banyak topik.
    keyword_query = question
    normalized_question = re.sub(r"\s+", " ", question.casefold()).strip(" .?!")
    canonical_faq_queries = {
        "asuransi": "Asuransi apa saja yang bekerja sama dengan rumah sakit?",
        "komplain": "Apa itu layanan pengaduan RSMS?",
        "jadwal dokter": "Dimana pasien bisa melihat jadwal dokter dan poliklinik?",
        "cashless": "Apakah RSMS menerima pembayaran non-tunai?",
        "debit": "Apakah RSMS menerima pembayaran non-tunai?",
        "qris": "Apakah RSMS menerima pembayaran non-tunai?",
        "batal daftar": "Apakah pendaftaran online dapat dibatalkan atau dijadwalkan ulang?",
        "lupa password": "Bagaimana cara mengatasi lupa password pada aplikasi RSMS Online?",
        "rawat inap": "Bagaimana prosedur masuk rawat inap?",
        "kelas kamar": "Apa saja kelas ruangan dan fasilitas rawat inap yang tersedia?",
        "bpjs tanpa rujukan": "Apakah pelayanan rawat jalan melayani pasien tanpa surat rujukan?",
        "rujukan igd": "Apakah IGD melayani pasien rujukan dari fasilitas kesehatan lain?",
    }
    if normalized_question in canonical_faq_queries:
        keyword_query = canonical_faq_queries[normalized_question]
    elif re.fullmatch(
        r"(?:info(?:rmasi)?\s+)?(?:tarif|harga|biaya)(?:\s+(?:pelayanan|layanan|rawat\s+inap))?(?:\s+(?:rsms|margono))?",
        normalized_question,
    ):
        keyword_query = "Dimana saya bisa mengetahui tarif pelayanan RSMS?"
    keyword_hits = await asyncio.to_thread(search_kb_keyword, keyword_query, 3)
    if keyword_hits:
        # Keyword search owns scoring and ambiguity checks; do not rerank it
        # with the schedule-oriented first-line/substr heuristic.
        best = keyword_hits[0]
        answer = _template_for_chunk(best, question) if best else None
        if answer:
            return {
                "answer": answer,
                "sources": [
                    {
                        "document_title": best.get("document_title"),
                        "source_name": best.get("source_name"),
                    }
                ],
                "intent": "KNOWLEDGE_BASE",
                "retrieval_status": "KEYWORD_MATCH",
            }

    # ---------- Layer 2.5: intent classifier (LLM ringan) ----------
    from app.services.intent_classifier import intent_classifier

    cls = await intent_classifier.classify(question)
    if cls.get("confidence", 0.0) >= 0.7 and cls.get("intent") not in {
        "OUT_OF_SCOPE",
        "MEDICAL_ADVICE",
        "EMERGENCY",
    }:
        entity = cls.get("entity", "") or question
        keyword_hits = await asyncio.to_thread(search_kb_keyword, entity, 3)
        if keyword_hits:
            best = keyword_hits[0]
            answer = _template_for_chunk(best, question) if best else None
            if answer:
                return {
                    "answer": answer,
                    "sources": [
                        {
                            "document_title": best.get("document_title"),
                            "source_name": best.get("source_name"),
                        }
                    ],
                    "intent": cls.get("intent", "KNOWLEDGE_BASE"),
                    "retrieval_status": "CLASSIFIER_ROUTED",
                }

    # ---------- Layer 3: LLM (jika sehat) ----------
    if llm_available():
        try:
            result = await rag_fallback(question)
            status = result.get("retrieval_status")
            if status == "ERROR":
                record_failure(context="RAG returned ERROR")
                return {
                    "answer": rt.not_found(),
                    "sources": [],
                    "intent": "KNOWLEDGE_BASE",
                    "retrieval_status": "OFFLINE_FALLBACK",
                }
            record_success()
            return result
        except Exception as exc:
            record_failure(context=str(exc)[:120])
            logger.warning(f"LLM path failed, fall back to offline: {exc}")
    else:
        logger.info("LLM circuit open; hybrid offline path used")

    # ---------- Layer 4: offline fallback ----------
    return {
        "answer": rt.not_found(),
        "sources": [],
        "intent": "KNOWLEDGE_BASE",
        "retrieval_status": "OFFLINE_FALLBACK",
    }
