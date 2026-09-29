import asyncio
import hashlib
import json
import re
from functools import lru_cache
from typing import Any

from app.services import response_templates as rt
from app.services.rag_service import _fetch_chunks_by_category


def _extract_clinic_terms(question: str) -> list[str]:
    """Ambil token yang kemungkinan nama klinik/dokter (bukan stopword)."""
    stop = {
        "jadwal", "dokter", "poli", "klinik", "praktek", "praktik", "jam",
        "hari", "besok", "rsms", "rsud", "margono", "soekarjo",
        "apakah", "bagaimana", "dimana", "berapa", "siapa", "kapan",
        "spesialis", "tolong", "saya", "ingin", "tahu", "untuk", "ada", "drg",
        "apa", "saja", "yang", "dengan", "untuk", "dari", "ke", "di", "pada",
        "adalah", "ini", "itu", "bisa", "mau", "tanya", "bertanya", "nanya",
        "terkait", "info", "informasi", "mohon", "tolong", "apakah", "ya",
        "dong", "nih", "sih", "ga", "gimana", "bagaimana", "kok", "tentang",
        "punya", "nama", "kamu", "anda",
    }
    tokens = re.findall(r"[a-z0-9]+", question.lower())
    return [t for t in tokens if len(t) >= 3 and t not in stop]


def _template_for_chunk(chunk: dict[str, Any], question: str) -> str | None:
    """Pilih template dari category_code dan isi chunk."""
    category = (chunk.get("category_code") or "").upper()
    title = (chunk.get("document_title") or "").casefold()
    text = chunk.get("chunk_text") or ""
    q = question.lower()

    try:
        metadata = chunk.get("metadata_json") or {}
        metadata = json.loads(metadata) if isinstance(metadata, str) else metadata
        metadata = metadata if isinstance(metadata, dict) else {}
    except (ValueError, TypeError):
        metadata = {}
    if (
        metadata.get("type") == "faq"
        or category == "FAQ_RSMS"
        or re.search(r"(?im)^\s*Pertanyaan\s*:.*\n\s*Jawaban\s*:", text)
    ):
        return rt.faq_fallback(text, metadata.get("topic", ""))

    if metadata.get("type") == "doctor_schedule":
        if text:
            doctor_terms = _extract_clinic_terms(question)
            lines = [line for line in text.splitlines() if line.strip()]
            header = lines[0] if lines else "Jadwal dokter"
            matches = [
                line for line in lines[1:]
                if all(term in line.casefold() for term in doctor_terms)
            ]
            if matches:
                focused = header + "\n" + "\n".join(matches)
                return rt.jadwal_dokter(focused)
        return rt.jadwal_klinik(text)

    if category == "JAM_PELAYANAN":
        if re.search(r"\b(besuk|kunjung|rawat inap)\b", title):
            return rt.jam_kunjung(text)
        if re.search(r"\b(loket|pendaftaran|registrasi)\b", title):
            return rt.jam_pendaftaran(text)
        if re.search(r"\b(rawat jalan|poliklinik|poli)\b", title):
            return rt.jam_pelayanan(text)

    if category == "INFO_RS" and re.search(r"\b(igd|gawat darurat)\b", title):
        return rt.igd(text)

    if category == "INFO_RS" and re.search(r"\bparkir\b", title):
        return rt.parkir(text)

    if category == "INFO_RS" and re.search(r"\b(lokasi|alamat|dimana)\b", q):
        return rt.lokasi(text)

    if category == "BPJS":
        return rt.bpjs(text)

    if metadata.get("type") == "tarif_naik_kelas":
        return rt.tarif_naik_kelas(text)

    return rt.generic_answer(text)


class DispatcherService:
    """Dispatcher berbasis metadata + sinonim + prioritas kategori.

    Tujuan: tangkap pertanyaan yang lewat dari deterministic route existing,
    tapi sebenarnya ada jawaban deterministic di KB, tanpa masuk LLM.
    """

    CATEGORY_PRIORITY = [
        "FAQ_RSMS",
        "HARGA_TARIF",
        "JADWAL_DOKTER",
        "JAM_PELAYANAN",
        "BPJS",
        "INFO_RS",
        "PENDAFTARAN_ONLINE",
    ]

    SYNONYMS = {
        "alamat": "lokasi",
        "telepon": "kontak",
        "no telp": "kontak",
        "nomor telp": "kontak",
        "hp": "kontak",
        "whatsapp": "kontak",
        "wa": "kontak",
        "parkir": "parkir",
        "tempat parkir": "parkir",
        "lokasi parkir": "parkir",
        "jadwal": "jadwal",
        "praktik": "jadwal",
        "praktek": "jadwal",
        "rawat jalan": "jadwal",
        "poli": "jadwal",
        "klinik": "jadwal",
        "besuk": "jam_besuk",
        "jenguk": "jam_besuk",
        "kunjung": "jam_besuk",
        "kunjungan": "jam_besuk",
        "rawat inap": "rawat_inap",
        "igd": "igd",
        "gawat darurat": "igd",
        "emergency": "igd",
        "bpjs": "bpjs",
        "jaminan kesehatan": "bpjs",
        "jkn": "bpjs",
        "daftar": "pendaftaran",
        "pendaftaran": "pendaftaran",
        "registrasi": "pendaftaran",
        "online": "online",
        "aplikasi": "online",
        "app": "online",
        "website": "online",
        "situs": "online",
        "akun": "online",
        "password": "online",
        "lupa password": "online",
        "tarif": "tarif",
        "biaya": "tarif",
        "harga": "tarif",
        "pembayaran": "pembayaran",
        "bayar": "pembayaran",
        "cash": "pembayaran",
        "non tunai": "pembayaran",
        "qris": "pembayaran",
        "debit": "pembayaran",
        "kartu": "pembayaran",
    }

    SHORT_AMBIGUOUS = {
        "rujukan",
        "bayar",
        "kamar",
        "daftar",
        "online",
        "password",
        "akun",
        "kontak",
        "alamat",
        "tarif",
        "biaya",
    }

    def _normalize(self, question: str) -> str:
        q = question.lower()
        for syn, canonical in sorted(self.SYNONYMS.items(), key=lambda x: -len(x[0])):
            q = re.sub(r"\b" + re.escape(syn) + r"\b", canonical, q)
        return q

    def _question_hash(self, question: str) -> str:
        norm = self._normalize(question)
        return hashlib.sha1(norm.encode()).hexdigest()

    def _parse_metadata(self, metadata_json: Any) -> dict[str, Any]:
        if not metadata_json:
            return {}
        if isinstance(metadata_json, dict):
            return metadata_json
        try:
            parsed = json.loads(metadata_json)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    def _category_for_question(self, normalized_q: str) -> str | None:
        # "naik kelas / kenaikan kelas / iur / VIP" = pertanyaan tarif rute kelas:
        # JANGAN direbut FAQ_RSMS/BPJS, arahkan ke dokumen HARGA_TARIF.
        if re.search(r"\b(naik kelas|kenaikan kelas|iur)\b", normalized_q) or (
                re.search(r"\bnaik\b", normalized_q) and re.search(r"\bkelas\b", normalized_q)) or (
                re.search(r"\b(vip|vvip)\b", normalized_q) and re.search(r"\b(biaya|tarif|naik|iur)\b", normalized_q)):
            return "HARGA_TARIF"
        if re.search(r"\b(lokasi|kontak|alamat|telepon|nomor)\b", normalized_q):
            return "INFO_RS"
        if re.search(r"\b(parkir)\b", normalized_q):
            return "INFO_RS"
        if re.search(r"\b(jadwal|dokter|dr|drg|spesialis|klinik|poli)\b", normalized_q):
            return "JADWAL_DOKTER"
        if re.search(r"\b(jam_besuk|kunjung|rawat_inap)\b", normalized_q):
            return "JAM_PELAYANAN"
        if re.search(r"\b(igd|gawat_darurat|emergency)\b", normalized_q):
            return "INFO_RS"
        if re.search(r"\b(bpjs|jaminan_kesehatan|jkn)\b", normalized_q):
            return "BPJS"
        if re.search(r"\b(pendaftaran|online|aplikasi|app|website|situs)\b", normalized_q):
            return "PENDAFTARAN_ONLINE"
        if re.search(r"\b(tarif|biaya|harga)\b", normalized_q):
            return "FAQ_RSMS"
        if re.search(r"\b(pembayaran|bayar|cash|non_tunai|qris|debit|kartu)\b", normalized_q):
            return "FAQ_RSMS"
        return None

    _ROMAN_ALT = {"1": "i", "2": "ii", "3": "iii", "i": "1", "ii": "2", "iii": "3"}

    def _cls_in_q(self, cls: str, q: str) -> bool:
        """Kelas 'II'/'I'/'VIP A'/'VVIP B' muncul tidaknya di pertanyaan (roman|angka)."""
        m = re.match(r"^(VVIP|VIP)?\s*([IVX]+|[1-9])?\s*([AB])?$", cls.strip().upper())
        if not m or not (m.group(1) or m.group(2) or m.group(3)):
            return False
        lv, base, var = m.groups()
        if lv and not re.search(rf"(?<![a-z]){lv.lower()}(?![a-z])", q):
            return False
        if base:
            b = base.lower()
            alts = {b, self._ROMAN_ALT.get(b, b)}
            if not any(re.search(rf"(?<![a-z0-9]){a}(?![a-z0-9])", q) for a in alts):
                return False
        if var and not re.search(rf"(?<![a-z]){var.lower()}(?![a-z])", q):
            return False
        return True

    def _tarif_route_asked(self, question: str) -> bool:
        """Pertanyaan menyebut rute tujuan spesifik (ke kelas X / ke VIP / ke 1)?"""
        return bool(re.search(r"\bke\s+(?:kelas\s+)?([ivx]{1,4}|[1-9]|vip|vvip)\b", question.casefold()))

    def _match_tarif_routes(self, question: str, rute_chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Semua chunk tarif yang rute-TUJUAN-nya disebut SETELAH kata 'ke'."""
        q = re.sub(r"[^\w\s]", " ", question.casefold())
        ks = list(re.finditer(r"\bke\b", q))
        tail = q[ks[-1].end():] if ks else ""
        scored = []
        for c in rute_chunks:
            meta = self._parse_metadata(c.get("metadata_json"))
            route = meta.get("route") or ""
            if "->" not in route:
                continue
            frm, to = route.split("->", 1)
            if not tail or not self._cls_in_q(to, tail):
                continue
            scored.append((2 + (1 if self._cls_in_q(frm, q) else 0), c))
        scored.sort(key=lambda x: -x[0])
        if not scored:
            return []
        top = scored[0][0]
        return [c for s, c in scored if s == top]

    @staticmethod
    def _tarif_iur_of(chunk: dict[str, Any]) -> str:
        m = re.search(r"Total Iur naik kelas:\s*(.+)", chunk.get("chunk_text") or "")
        return m.group(1).strip() if m else "?"

    def _tarif_routes_brief(self, chunks: list[dict[str, Any]]) -> list[str]:
        out = []
        for c in chunks:
            route = (self._parse_metadata(c.get("metadata_json")).get("route") or "").replace("->", " ke ")
            if route:
                out.append(f"{route} → iur ± {self._tarif_iur_of(c)}")
        return out

    def _is_ambiguous(self, normalized_q: str) -> bool:
        tokens = set(re.findall(r"[a-z0-9_]+", normalized_q))
        return any(tok in self.SHORT_AMBIGUOUS for tok in tokens) and len(tokens) <= 3

    def dispatch(self, question: str, chunks: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Jika ada deterministic match berbasis metadata/kategori, langsung jawab.

        Mengembalikan dict jawaban siap pakai, atau None jika tidak ada.
        """
        if not chunks:
            return None

        normalized_q = self._normalize(question)

        category_hint_early = self._category_for_question(normalized_q)
        if category_hint_early != "HARGA_TARIF" and self._is_ambiguous(normalized_q):
            return None

        category_hint = category_hint_early
        if not category_hint:
            return None

        buckets: dict[str, list[dict[str, Any]]] = {}
        for chunk in chunks:
            cat = chunk.get("category_code") or ""
            meta = self._parse_metadata(chunk.get("metadata_json"))
            chunk_type = (meta.get("type") or "").lower()

            if cat == category_hint:
                buckets.setdefault(category_hint, []).append(chunk)
                continue

            if category_hint == "JADWAL_DOKTER" and chunk_type == "doctor_schedule":
                buckets.setdefault("JADWAL_DOKTER", []).append(chunk)
                continue

        if not buckets:
            return None

        chosen_cat = None
        for cat in self.CATEGORY_PRIORITY:
            if cat in buckets:
                chosen_cat = cat
                break
        if not chosen_cat:
            chosen_cat = next(iter(buckets))
        candidates = buckets[chosen_cat]

        best = None
        if chosen_cat == "FAQ_RSMS":
            for chunk in candidates:
                meta = self._parse_metadata(chunk.get("metadata_json"))
                topic = (meta.get("topic") or "").lower()
                if any(tag in topic for tag in re.findall(r"[a-z0-9_]+", normalized_q)):
                    best = chunk
                    break
            if not best:
                best = candidates[0]
        elif chosen_cat == "JADWAL_DOKTER":
            terms = re.findall(r"[a-z0-9]+", normalized_q)
            scored = []
            for chunk in candidates:
                text = (chunk.get("chunk_text") or "").lower()
                first_line = text.splitlines()[0] if text else ""
                score = sum(4 if t in first_line else 1 for t in terms if t in text)
                scored.append((score, chunk))
            scored.sort(key=lambda x: x[0], reverse=True)
            best = scored[0][1] if scored and scored[0][0] > 0 else candidates[0]
        elif chosen_cat == "HARGA_TARIF":
            rute = [c for c in candidates
                    if (self._parse_metadata(c.get("metadata_json")).get("type") == "tarif_naik_kelas")]
            if rute:
                matches = self._match_tarif_routes(question, rute)
                if len(matches) == 1:
                    best = matches[0]
                elif matches:
                    # beberapa rute cocok (mis. "ke VIP" tanpa asal) -> daftar ringkas
                    ans = rt.tarif_naik_kelas_list(self._tarif_routes_brief(matches))
                    return {"answer": ans,
                            "sources": [{"document_title": candidates[0].get("document_title"),
                                         "source_name": candidates[0].get("source_name")}],
                            "intent": "KNOWLEDGE_BASE", "retrieval_status": "DISPATCHED"}
                elif not self._tarif_route_asked(question):
                    # pertanyaan generik: daftar semua rute + iurnya
                    ans = rt.tarif_naik_kelas_list(self._tarif_routes_brief(rute))
                    return {"answer": ans,
                            "sources": [{"document_title": rute[0].get("document_title"),
                                         "source_name": rute[0].get("source_name")}],
                            "intent": "KNOWLEDGE_BASE", "retrieval_status": "DISPATCHED"}
                else:
                    return None  # tujuan disebut tapi tak dikenal -> biarkan RAG/LLM
                best = matches[0] if matches else rute[0]
            else:
                best = candidates[0]
        else:
            best = candidates[0]

        answer = _template_for_chunk(best, question)
        if not answer:
            answer = rt.generic_answer(best.get("chunk_text") or "")
        return {
            "answer": answer,
            "sources": [
                {
                    "document_title": best.get("document_title"),
                    "source_name": best.get("source_name"),
                }
            ],
            "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "DISPATCHED",
        }


    async def fetch_and_dispatch(self, question: str, max_chunks: int = 24) -> dict[str, Any] | None:
        """Ambil chunks dari kategori relevan dan lakukan dispatch.

        Lebih hemat daripada fetch seluruh KB karena hanya mengecek kategori
        yang sesuai sinonim pertanyaan.
        """
        normalized_q = self._normalize(question)
        category_hint = self._category_for_question(normalized_q)
        # Ambiguitas kata tunggal tidak menghalangi rute tarif naik kelas —
        # dispatcher punya pencocok rute sendiri yang lebih ketat dari "_is_ambiguous".
        if category_hint != "HARGA_TARIF" and self._is_ambiguous(normalized_q):
            return None

        if not category_hint:
            return None

        # Ambil semua kategori prioritas yang mungkin relevan, tapi batasi query DB.
        # Gunakan indeks prioritas untuk urutan fetch; stop jika sudah dapat kandidat kuat.
        categories_to_try = []
        for cat in self.CATEGORY_PRIORITY:
            if cat == category_hint or self._category_matches(cat, normalized_q):
                categories_to_try.append(cat)
        if not categories_to_try:
            categories_to_try = [category_hint]

        # Batasi jumlah kategori agar tidak over-fetch.
        categories_to_try = categories_to_try[:3]
        # Kategori yang paling sesuai pertanyaan di-fetch DULUAN: jangan sampai
        # kuota max_chunks habis dipakai kategori lain sebelum hint utama terbaca.
        categories_to_try.sort(key=lambda c: c != category_hint)

        chunks: list[dict[str, Any]] = []
        for cat in categories_to_try:
            try:
                cat_chunks = await asyncio.to_thread(_fetch_chunks_by_category, cat, None)
            except Exception:
                continue
            chunks.extend(cat_chunks)
            if len(chunks) >= max_chunks:
                break

        return self.dispatch(question, chunks)

    def _category_matches(self, category: str, normalized_q: str) -> bool:
        if category == "FAQ_RSMS":
            return bool(re.search(r"\b(tarif|biaya|harga|pembayaran|bayar|cash|qris|debit|kartu)\b", normalized_q))
        if category == "HARGA_TARIF":
            return bool(re.search(r"\b(naik kelas|kenaikan kelas|iur)\b", normalized_q))
        if category == "JADWAL_DOKTER":
            return bool(re.search(r"\b(jadwal|dokter|dr|drg|spesialis|klinik|poli)\b", normalized_q))
        if category == "JAM_PELAYANAN":
            return bool(re.search(r"\b(jam_besuk|kunjung|rawat_inap|pendaftaran|loket|registrasi|rawat jalan|poliklinik)\b", normalized_q))
        if category == "BPJS":
            return bool(re.search(r"\b(bpjs|jaminan_kesehatan|jkn)\b", normalized_q))
        if category == "INFO_RS":
            return bool(re.search(r"\b(lokasi|kontak|alamat|telepon|nomor|parkir|igd|gawat_darurat|emergency)\b", normalized_q))
        if category == "PENDAFTARAN_ONLINE":
            return bool(re.search(r"\b(daftar|online|aplikasi|app|website|situs|akun|password|lupa password)\b", normalized_q))
        return False


dispatcher_service = DispatcherService()
