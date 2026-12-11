"""Hybrid router: jawab tanpa LLM bila memungkinkan; LLM hanya sebagai pelengkap.

Pipeline:
  0. Guardrail safety (emergency / medical advice) — tetap prioritas.
  1. Deterministic keyword routing (existing).
  1.5 Metadata dispatcher (sinonim + prioritas kategori) — tangkap pertanyaan
       yang lewat dari Layer 1 tapi sebenarnya ada jawaban deterministic di KB.
  2. Template response dari data terstruktur (jadwal / FAQ / generic chunk).
  3. Keyword search sebagai pencarian lokal tanpa embedding.
  4. LLM rewrite query (jika Layer 0-3 gagal) — perbaiki query sebelum RAG.
  5. RAG dengan query yang sudah di-rewrite (embedding + generasi).
  6. LLM fallback dengan guardrail ketat (jika RAG tidak menemukan konteks).

Semua langkah 1-3 berjalan 100% lokal tanpa token. LLM dipanggil hanya bila
offline_detector.llm_available() True.
"""

import asyncio
import logging
import re
from typing import Any

from app.core.config import settings
from app.services.chat_service import ChatService, chat_service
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
    # Pencocokan HARUS per-token (kata utuh), bukan substring: dulu "mata"
    # ikut mencocokkan "PERMATA" pada Klinik Konservasi Gigi (6 Okt 2026)
    # dan pasien mendapat jadwal dokter gigi sebagai "jadwal dokter mata".
    text = (chunk.get("chunk_text") or "").casefold()
    title = (chunk.get("document_title") or "").casefold()
    first_line = text.splitlines()[0] if text else ""
    toks_text = set(re.findall(r"[a-z0-9]+", text))
    toks_title = set(re.findall(r"[a-z0-9]+", title))
    toks_first = set(re.findall(r"[a-z0-9]+", first_line))
    total = 0
    for t in terms:
        if t in toks_title:
            total += 4
        elif t in toks_first:
            total += 3
        elif t in toks_text:
            total += 1
    return total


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


_LLM_REWRITE_PROMPT = (
    "Anda adalah penulis query untuk chatbot informasi rumah sakit.\n"
    "Tugas: perbaiki pertanyaan pengguna menjadi kalimat pencarian yang jelas,\n"
    "lancar, dan tetap dalam bahasa Indonesia.\n"
    "Jangan menambahkan informasi baru. Jangan menjawab pertanyaan.\n"
    "Hanya keluarkan query yang sudah diperbaiki."
)


_LLM_FALLBACK_SYSTEM = (
    "Anda adalah DARA, asisten informasi RSUD Prof. Dr. Margono Soekarjo (RSMS).\n"
    "Jawab HANYA informasi umum rumah sakit yang pasti benar.\n"
    "JANGAN memberikan diagnosis, resep, dosis obat, atau keputusan medis.\n"
    "Jika tidak yakin, katakan: 'Silakan hubungi bagian informasi RS.'\n"
    "Jawab singkat, maksimal 3 kalimat.\n"
    "Jangan mengaku sebagai asisten lain. Jika ditanya identitas, katakan Anda adalah DARA."
)


# Circuit breaker khusus rewrite: gateway lambat -> berhenti membayar timeout
# per pesan. Hitung terpisah dari offline_detector (yang fokus generation).
_rewrite_failures = 0
_rewrite_skip_until = 0.0
_REWRITE_FAIL_THRESHOLD = 3
_REWRITE_COOLDOWN_S = 120.0


async def _rewrite_query_with_llm(question: str) -> str:
    """Perbaiki query bebas menjadi query pencarian yang lebih jelas.

    Gagal/timeout tidak membatalkan pipeline: query asli dikembalikan apa
    adanya. Kegagalan beruntun memicu cooldown lokal agar pesan berikutnya
    tidak ikut menunggu.
    """
    global _rewrite_failures, _rewrite_skip_until
    import time

    if not llm_available():
        return question
    if time.monotonic() < _rewrite_skip_until:
        logger.info("LLM rewrite skipped (rewrite circuit open)")
        return question

    # Skip rewrite untuk query sangat pendek; layer lokal/fallback sudah cukup menanganinya.
    if len(question.split()) < 3:
        return question

    # Transport untuk jalur ini memakai timeout rewrite, bukan timeout_llm_s=20s,
    # supaya thread to_thread tidak menggantung lama setelah task dibatalkan.
    try:
        client = chat_service.for_timeout(settings.timeout_rewrite_s)
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client._generate_sync,
                [
                    {"role": "system", "content": _LLM_REWRITE_PROMPT},
                    {"role": "user", "content": question},
                ],
                settings.rewrite_model or client.primary_model,
                settings.rewrite_max_tokens,
                settings.rewrite_reasoning_effort or None,
            ),
            timeout=settings.timeout_rewrite_s,
        )
        rewritten = (response or "").strip()
    except asyncio.TimeoutError:
        _rewrite_failures += 1
        if _rewrite_failures >= _REWRITE_FAIL_THRESHOLD:
            _rewrite_skip_until = time.monotonic() + _REWRITE_COOLDOWN_S
            _rewrite_failures = 0
            logger.warning(
                "LLM rewrite circuit OPEN: skip %.0fs (%d kegagalan beruntun)",
                _REWRITE_COOLDOWN_S, _REWRITE_FAIL_THRESHOLD + _rewrite_failures,
            )
        logger.warning(
            "LLM rewrite TIMEOUT >%.1fs (%d/%d beruntun) query=%r",
            settings.timeout_rewrite_s, _rewrite_failures, _REWRITE_FAIL_THRESHOLD,
            question[:60],
        )
        return question
    except Exception as exc:
        _rewrite_failures += 1
        if _rewrite_failures >= _REWRITE_FAIL_THRESHOLD:
            _rewrite_skip_until = time.monotonic() + _REWRITE_COOLDOWN_S
            _rewrite_failures = 0
        logger.warning(
            "LLM rewrite FAILED %s: %r (%d/%d beruntun) query=%r",
            type(exc).__name__, str(exc)[:150], _rewrite_failures,
            _REWRITE_FAIL_THRESHOLD, question[:60],
        )
        return question

    _rewrite_failures = 0
    if rewritten:
        return rewritten
    return question


async def _llm_fallback_with_guardrail(question: str) -> dict[str, Any]:
    """Jawab pertanyaan bebas yang tidak ada di KB dengan guardrail ketat."""
    if not llm_available():
        return {
            "answer": rt.not_found(),
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "OFFLINE_FALLBACK",
        }
    try:
        service = ChatService()
        answer = await asyncio.wait_for(
            asyncio.to_thread(
                service._generate_sync,
                [
                    {"role": "system", "content": _LLM_FALLBACK_SYSTEM},
                    {"role": "user", "content": question},
                ],
                service.primary_model,
            ),
            timeout=settings.timeout_llm_s,
        )
        record_success()
        return {
            "answer": answer or rt.not_found(),
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "LLM_FALLBACK",
        }
    except Exception as exc:
        record_failure(context=str(exc)[:120])
        logger.warning(f"LLM fallback failed: {exc}")
        return {
            "answer": rt.not_found(),
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "OFFLINE_FALLBACK",
        }


async def answer_question_hybrid(question: str, rag_fallback) -> dict[str, Any]:
    """Pertanyaan diproses melalui pipeline hybrid."""
    from app.services.rag_service import NO_CONTEXT_ANSWER

    # Normalisasi ringan untuk kurangi noise bahasa alami pasien.
    question = _strip_noise(question)

    # ---------- TOP OVERRIDE: VAKSIN / POLIO / MENINGITIS ----------
    if re.search(r"\b(vaksin|polio|meningitis)\b", question, re.I):
        vaccine_answer = (
            "Yth. Bapak/Ibu, terima kasih telah menghubungi RSUD Prof. Dr. Margono Soekarjo.\n\n"
            "Mohon maaf, saat ini layanan vaksinasi untuk keperluan pribadi maupun persyaratan perjalanan ke luar negeri, termasuk ibadah Haji dan Umrah, belum tersedia di RSUD Prof. Dr. Margono Soekarjo.\n"
            "Kami mohon maaf atas ketidaknyamanannya dan terima kasih atas perhatian dan pengertian Bapak/Ibu.\n\n"
            "Salam sehat,\n"
            "RSUD Prof. Dr. Margono Soekarjo"
        )
        return {
            "answer": vaccine_answer,
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "DETERMINISTIC",
        }

    # ---------- Layer 0: safety (diproses duluan pada teks mentah/stripped) ----------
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

    # Cek pertanyaan terkait vaksin / imunisasi / polio / meningitis / haji / umrah
    if re.search(r"\b(vaksin|vaksinasi|imunisasi|polio|meningitis|haji|umrah)\b", question, re.I):
        vaccine_answer = (
            "Yth. Bapak/Ibu, terima kasih telah menghubungi RSUD Prof. Dr. Margono Soekarjo.\n\n"
            "Mohon maaf, saat ini layanan vaksinasi untuk keperluan pribadi maupun persyaratan perjalanan ke luar negeri, termasuk ibadah Haji dan Umrah, belum tersedia di RSUD Prof. Dr. Margono Soekarjo.\n"
            "Kami mohon maaf atas ketidaknyamanannya dan terima kasih atas perhatian dan pengertian Bapak/Ibu.\n\n"
            "Salam sehat,\n"
            "RSUD Prof. Dr. Margono Soekarjo"
        )
        return {
            "answer": vaccine_answer,
            "sources": [],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "DETERMINISTIC",
        }

    # Schedule lookup is entity-specific: never fall through to unrelated FAQ/RAG.
    # Pengecualian: pertanyaan navigasi ("di mana saya BISA MELIHAT jadwal ...")
    # bukan pencarian entitas — biarkan lanjut ke keyword search (FAQ topik jadwal).
    schedule_navigation = bool(re.fullmatch(r"(?:jadwal\s+)?dokter\??", question.strip(), re.I))
    schedule_entity = (
        re.search(r"\b(jadwal|jawdal|jadal|jadwl|praktik|praktek|hari|kapan)\b", question, re.I)
        and re.search(r"\b(dokter|dr|drg|spesialis|klinik|poli)\b", question, re.I)
    ) or bool(re.fullmatch(
        r"(?:(?:mau|ingin|tanya|cari|info|informasi)\s+)?"
        r"(?:dokter|poli|klinik|spesialis)(?:\s+(?:spesialis|dokter|konsultasi))?\s+"
        r"[a-z][a-z0-9' -]{1,60}\??",
        question.strip(), re.I)) or bool(re.fullmatch(
        r"(?:tht|telinga|hidung|tenggorokan|anak|mata|paru|jiwa|gigi|jantung|saraf|"
        r"bedah|gizi|kandungan|kebidanan|orthopedi|urologi)\??",
        question.strip(), re.I))
    if (
        schedule_entity
        and not schedule_navigation
        and not re.search(r"\b(melihat|lihat|cek|check|website|situs|aplikasi|online)\b", question, re.I)
    ):
        from app.services.rag_service import _fetch_chunks_by_category
        chunks = await asyncio.to_thread(_fetch_chunks_by_category, "INFO_RS", "jadwal dokter")
        chunks += await asyncio.to_thread(_fetch_chunks_by_category, "JADWAL_DOKTER", None)
        _ALIAS_GROUPS = [{"onkologi", "onkology"},
                         {"gastroenterologi", "gastroentero"},
                         {"ortopedi", "orthopedi"}, {"ortodonti", "orthodonti"},
                         {"kandungan", "kebidanan", "obgyn"},
                         {"telinga", "hidung", "tenggorokan", "tht"},
                         {"dvm", "kulit"}]
        _ALIASES: dict[str, set] = {}
        for _g in _ALIAS_GROUPS:
            for _w in _g:
                _ALIASES[_w] = _g
        _CANON = {"onkologi": "onkology", "gastroenterologi": "gastroentero",
                  "ortopedi": "orthopedi", "kandungan": "kebidanan", "obgyn": "kebidanan",
                  "telinga": "tht", "hidung": "tht", "tenggorokan": "tht",
                  "dvm": "kulit"}
        _GENERIC = {"apa", "kapan", "praktik", "buka", "jam", "pukul", "mau", "tolong",
                    "ada", "ini", "itu", "saja", "sedang", "akan", "poli", "hari",
                    "dokter", "jadwal", "jawdal", "jadal", "jadwl", "spesialis",
                    "dari", "di", "ke", "saya", "sistem"}
        terms = [_CANON.get(t, t)
                 for t in _extract_clinic_terms(question) if t not in _GENERIC]
        query_words = set(terms)
        for t in terms:
            query_words |= _ALIASES.get(t, {t})
        _HUB = {"klinik", "dan", "rsud", "prof", "dr", "margono", "soekarjo", "unit",
                "paviliun", "abiyasa", "reguler", "kl", "eksekutif", "sore",
                "non", "bpjs", "rawat", "hari", "medic", "medik", "kritis",
                "apa", "kapan", "praktik", "buka", "jam", "pukul", "mau", "tolong",
                "ada", "ini", "itu", "saja", "sedang", "akan"}

        def _units():
            """Tiap blok 'Klinik ...' (bukan per-chunk): doc22 memotong chunk
            di tengah blok, jadi gabung dulu per dokumen lalu split ulang."""
            by_doc: dict[str, list[str]] = {}
            for idx, ch in enumerate(chunks):
                by_doc.setdefault(ch.get("document_title", str(idx)), []).append(ch.get("chunk_text") or "")
            seen = set()
            for doc_title, texts in by_doc.items():
                meta = {"document_title": doc_title,
                        "source_name": next((c.get("source_name") for c in chunks
                                             if c.get("document_title") == doc_title), None)}
                joined = "\n".join(texts)
                for part in re.split(r"(?=^Klinik\b)", joined, flags=re.M):
                    part = part.strip()
                    if not part.lower().startswith("klinik"):
                        continue
                    header = part.splitlines()[0].strip()
                    if header in seen:
                        continue
                    seen.add(header)
                    yield part, header, meta

        units = list(_units())
        matches: list[tuple[str, dict]] = []

        def _cw(header: str) -> set:
            clinic = header.split(" - ", 1)[0]
            return {_CANON.get(w, w)
                    for w in (set(re.findall(r"[a-z0-9]+", clinic.casefold())) - _HUB)}

        def _in_header(t: str, text: str) -> bool:
            return any(a in text for a in (_ALIASES.get(t, {t}) | {t}))

        # Nama hari (selasa, besok...) bukan nama klinik/dokter: buang dari
        # terms agar tidak memblokir (dipakai longgar di pencocokan dokter).
        _DAYWORDS = {"senin", "selasa", "rabu", "kamis", "jumat", "sabtu", "minggu",
                     "besok", "lusa"}
        if terms and any(t in _DAYWORDS for t in terms):
            terms = [t for t in terms if t not in _DAYWORDS]
            query_words = set()
            for t in terms:
                query_words |= (_ALIASES.get(t, {t}) | {t})

        # Istilah asing yang bukan nama klinik & bukan nama dokter (mis.
        # "plastik") TIDAK dibuang: kalau tidak ketemu klinik, ia memicu
        # jaring link resmi (bukan blok nyasar "Bedah" untuk "Bedah Plastik").
        known_words = set()
        for _, header, _m in units:
            known_words |= _cw(header)

        def _known(t):
            return any(a in known_words for a in (_ALIASES.get(t, {t}) | {t}))

        _doctor_tokens = set()
        for _part, _header, _m in units:
            for ln in _part.splitlines()[1:]:
                if ln.strip().startswith("-"):
                    _doctor_tokens |= set(re.findall(r"[a-z0-9]+", ln.split(":", 1)[0].lower()))

        def _is_doctor_name(t):
            return t.lower() in _doctor_tokens

        for part, header, meta in units:
            if len(matches) >= 8:
                break
            hc = header.casefold()
            # Identitas penuh: "anak" -> Klinik Anak (bukan Bedah Anak);
            # guard "semua istilah di header" mencegah "bedah saraf" ikut
            # menarik blok "Klinik Saraf" (neurologi) dan sebaliknya.
            cw = _cw(header)
            if cw and cw <= query_words and all(_in_header(t, hc) for t in terms):
                matches.append((rt._format_jadwal_from_chunk(part), meta))

        if not matches:
            # Nama dokter spesifik: "- dr. TIARA NURLITA,Sp.A: Sabtu"
            for part, header, meta in units:
                if len(matches) >= 8:
                    break
                dl = [ln.strip() for ln in part.splitlines()[1:]
                      if ln.strip().startswith("-")
                      and all(any(a in re.findall(r"[a-z0-9]+", ln.split(":", 1)[0].casefold())
                                  for a in (_ALIASES.get(t, {t}) | {t})) for t in terms)]
                if dl:
                    matches.append((rt._format_jadwal_from_chunk(header + "\n" + "\n".join(dl)), meta))

        if not matches:
            # Subset nama klinik dua-kata ("urologi" -> Bedah Urologi).
            for part, header, meta in units:
                if len(matches) >= 8 or not terms:
                    break
                cw = _cw(header)
                if cw and query_words < cw and not query_words & {"bedah"}:
                    matches.append((rt._format_jadwal_from_chunk(part), meta))

        if not matches:
            # Tidak ada klinik & tidak ada dokter yang cocok. Bila masih ada
            # istilah tak dikenal (mis. "plastik" di "bedah plastik", atau
            # "prostodonsia") -> jaring link resmi, BUKAN blok nyasar Layer 1.
            unknown = [t for t in terms if not _known(t) and not _is_doctor_name(t)]
            if terms and unknown:
                return {
                    "answer": ("Untuk mengetahui Informasi Jadwal Dokter dapat mengakses link website "
                               "https://rsmargono.go.id/daftardokterspesialis"),
                    "sources": [{"document_title": "Informasi Jadwal Dokter",
                                 "source_name": "Portal Admin"}],
                    "intent": "KNOWLEDGE_BASE", "retrieval_status": "DETERMINISTIC",
                }
            if not matches:
                # Lanjut ke Layer 1 (deterministic routing) daripada return NO_CONTEXT
                # di tengah pipeline.
                pass
        else:
            # Satu unit -> jawaban jadwal biasa; beberapa unit -> satu pengantar,
            # blok terformat per unit, satu penutup konfirmasi (tanpa duplikasi).
            body = "\n\n".join(text for text, _ in matches)
            answer = f"Berikut jadwal kliniknya:\n\n{body}\n\n{rt.SCHEDULE_CONFIRM_TAIL}"
            src_seen, sources = set(), []
            for _, meta in matches:
                key = (meta.get("document_title"), meta.get("source_name"))
                if key not in src_seen:
                    src_seen.add(key)
                    sources.append({"document_title": meta.get("document_title"),
                                    "source_name": meta.get("source_name")})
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

    # ---------- Layer 2.5: rewrite LLM hanya untuk query yang lolos layer lokal ----------
    # Layer 0-2 menjawab deterministik tanpa token; rewrite (timeout/4 dtk) baru
    # dibayar oleh pertanyaan bebas yang benar-benar butuh RAG/LLM.
    rewritten = await _rewrite_query_with_llm(question)
    question = rewritten if rewritten != question else question

    if llm_available():
        try:
            result = await rag_fallback(question)
            status = result.get("retrieval_status")
            if status == "NO_CONTEXT":
                # Lanjut ke LLM fallback dengan guardrail
                pass
            elif status == "ERROR":
                record_failure(context="RAG returned ERROR")
                return {
                    "answer": rt.not_found(),
                    "sources": [],
                    "intent": "KNOWLEDGE_BASE",
                    "retrieval_status": "OFFLINE_FALLBACK",
                }
            else:
                record_success()
                return result
        except Exception as exc:
            record_failure(context=str(exc)[:120])
            logger.warning(f"LLM RAG failed, fall back to LLM fallback: {exc}")

    # ---------- Layer 4: LLM fallback dengan guardrail ----------
    fallback = await _llm_fallback_with_guardrail(question)
    if fallback.get("retrieval_status") != "OFFLINE_FALLBACK":
        return fallback

    # ---------- Layer 5: offline fallback ----------
    return {
        "answer": rt.not_found(),
        "sources": [],
        "intent": "KNOWLEDGE_BASE",
        "retrieval_status": "OFFLINE_FALLBACK",
    }
