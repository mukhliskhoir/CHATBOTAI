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


def _format_rawat_jalan_tarif(question: str, text: str) -> str | None:
    """Jawaban deterministik untuk pilot dokumen TARIF RAWAT JALAN.

    Angka dipilih hanya bila variasi layanan disebut cukup jelas; ini mencegah
    seluruh tabel atau tarif variasi lain ikut terkirim sebagai jawaban.
    """
    q = question.casefold()
    if "konsul" in q and "reguler" in q:
        return "Tarif Konsul Rawat Jalan Reguler:\n- Jasa Pelayanan: Rp66.000\n- Jumlah total: Rp66.000 per kunjungan/pemeriksaan."
    if "sub spesialis" in q or "subspesialis" in q:
        if "eksekutif" in q and "sore" in q:
            return "Untuk rawat jalan eksekutif sore, tarif subspesialis dihitung Rp210.000 + 50% dari jasa pelayanan Rp147.000, sehingga ilustrasinya Rp283.500 per kunjungan."
        if "reguler" in q:
            return "Untuk rawat jalan reguler, tarif subspesialis ditambah 50% dari jasa pelayanan. Dari tarif reguler Rp110.000 dan jasa pelayanan Rp66.000, ilustrasinya Rp143.000 per kunjungan."
        return "Tarif subspesialis ditambah 50% dari jasa pelayanan sesuai ketentuan yang ditetapkan dengan SK Direktur. Sebutkan jenis rawat jalannya agar nominalnya tepat."
    if "eksekutif" in q and "sore" in q:
        return "Tarif Pemeriksaan Rawat Jalan Eksekutif Sore:\n- Jasa Sarana: Rp63.000\n- Jasa Pelayanan: Rp147.000\n- Jumlah total: Rp210.000 per kunjungan/pemeriksaan."
    if "reguler" in q and "sore" in q:
        return "Tarif Pemeriksaan Rawat Jalan Reguler Sore:\n- Jasa Sarana: Rp64.000\n- Jasa Pelayanan: Rp96.000\n- Jumlah total: Rp160.000 per kunjungan/pemeriksaan."
    if "eksekutif" in q:
        return "Tarif Pemeriksaan Rawat Jalan Eksekutif Non-Reguler:\n- Jasa Sarana: Rp64.000\n- Jasa Pelayanan: Rp96.000\n- Jumlah total: Rp160.000 per kunjungan/pemeriksaan."
    if "reguler" in q:
        return "Tarif Pemeriksaan Rawat Jalan Reguler:\n- Jasa Sarana: Rp44.000\n- Jasa Pelayanan: Rp66.000\n- Jumlah total: Rp110.000 per kunjungan/pemeriksaan."
    if "sore" in q:
        return "Tersedia dua pilihan tarif pemeriksaan rawat jalan sore:\n- Reguler Sore: Rp160.000 per kunjungan/pemeriksaan.\n- Eksekutif Sore: Rp210.000 per kunjungan/pemeriksaan.\nSebutkan layanan yang dimaksud agar DARA dapat memberi rincian yang tepat."
    if "eksekutif" in q:
        return "Tarif Pemeriksaan Rawat Jalan Eksekutif:\n- Reguler Eksekutif: Rp160.000 per kunjungan/pemeriksaan.\n- Eksekutif Sore: Rp210.000 per kunjungan/pemeriksaan."
    return (
        "Berikut ringkasan tarif pemeriksaan Rawat Jalan RSUD Prof. Dr. Margono Soekarjo:\n\n"
        "1. Rawat Jalan Reguler: Rp110.000 (Sarana Rp44.000 + Pelayanan Rp66.000)\n"
        "2. Rawat Jalan Reguler (Sore): Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
        "3. Rawat Jalan Eksekutif: Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
        "4. Rawat Jalan Eksekutif (Sore): Rp210.000 (Sarana Rp63.000 + Pelayanan Rp147.000)\n\n"
        "Satuan: per kunjungan/pemeriksaan. Sebutkan jenis layanan yang lebih spesifik (mis. reguler sore atau konsul) jika membutuhkan rincian lebih detail."
    )



def _template_for_chunk(chunk: dict[str, Any], question: str) -> str | None:
    """Pilih template dari category_code dan isi chunk."""
    category = (chunk.get("category_code") or "").upper()
    title = (chunk.get("document_title") or "").casefold()
    text = chunk.get("chunk_text") or ""
    q = question.lower()

    if category == "HARGA_TARIF" and "tarif rawat jalan" in title:
        # Panggilan dispatcher sudah men-dispatch khusus reguler/sore/dll.
        # Bila masuk kemari tanpa spesifik, kembalikan format ringkas.
        return _format_rawat_jalan_tarif(question, text)

    if category == "HARGA_TARIF" and "tarif rawat inap" in title:
        return f"Berikut adalah rincian tarif dan fasilitas Rawat Inap RSUD Prof. Dr. Margono Soekarjo:\n\n{text.strip()}"

    if category == "HARGA_TARIF" and ("tarif gawat darurat" in title or "gawat darurat" in title):
        return (
            "Berikut adalah rincian Tarif Pelayanan Instalasi Gawat Darurat (IGD) RSUD Prof. Dr. Margono Soekarjo:\n\n"
            "1. **Pemeriksaan Dokter Umum**: Rp85.000\n"
            "   - Jasa Sarana: Rp34.000\n"
            "   - Jasa Pelayanan: Rp51.000\n\n"
            "2. **Pemeriksaan Dokter Spesialis (On Site)**: Rp160.000\n"
            "   - Jasa Sarana: Rp64.000\n"
            "   - Jasa Pelayanan: Rp96.000\n\n"
            "3. **Konsultasi Dokter Spesialis**: Rp90.000\n"
            "   - Jasa Pelayanan: Rp90.000\n\n"
            "**Catatan:**\n"
            "- Untuk konsultasi per telepon, jasa sarana dan jasa pelayanan sebesar 30%.\n"
            "- Sumber: Pergub No. 34 Tahun 2024 Tarif RSUD Prof. Dr. Margono Soekarjo."
        )

    if category == "HARGA_TARIF" and ("tarif rawat intensif" in title or "intensif" in title or "icu" in title):
        return (
            "Berikut adalah rincian Tarif Pelayanan Rawat Intensif RSUD Prof. Dr. Margono Soekarjo:\n\n"
            "1. **Rawat Intermediate (HCU)**: Rp750.000\n"
            "   - Jasa Sarana: Rp450.000\n"
            "   - Jasa Pelayanan: Rp300.000\n\n"
            "2. **Rawat Intensif (ICU/ICCU/PICU/NICU)**: Rp1.000.000\n"
            "   - Jasa Sarana: Rp600.000\n"
            "   - Jasa Pelayanan: Rp400.000\n\n"
            "3. **Konsultan**: Rp300.000\n"
            "   - Jasa Pelayanan: Rp300.000\n\n"
            "**Catatan:**\n"
            "- Jumlah = Jasa Sarana + Jasa Pelayanan.\n"
            "- Sumber: Pergub No. 34 Tahun 2024 Tarif RSUD Prof. Dr. Margono Soekarjo."
        )

    if category == "HARGA_TARIF" and ("tarif tindakan medik" in title or "tindakan medik" in title or "tindakan" in title):
        return (
            "Berikut adalah ringkasan Tarif Pelayanan Tindakan Medik RSUD Prof. Dr. Margono Soekarjo:\n\n"
            "1. **Tindakan Medik Operatif (Anestesi Lokal)**:\n"
            "   - Sederhana A s.d. D: Rp250.000 s.d. Rp500.000\n"
            "   - Kecil A s.d. D: Rp550.000 s.d. Rp900.000\n"
            "   - Sedang A s.d. E: Rp1.000.000 s.d. Rp5.000.000\n\n"
            "2. **Tindakan Medik Operatif (Anestesi Umum)**:\n"
            "   - Kecil A s.d. C: Rp1.200.000 s.d. Rp2.000.000\n"
            "   - Sedang A s.d. B: Rp2.500.000 s.d. Rp3.000.000\n"
            "   - Besar A s.d. D: Rp3.500.000 s.d. Rp6.500.000\n"
            "   - Khusus A s.d. K: Rp7.500.000 s.d. Rp30.000.000\n\n"
            "3. **Tindakan Medik Non Operatif**:\n"
            "   - Sederhana A s.d. J: Rp50.000 s.d. Rp700.000\n"
            "   - CRRT: Rp2.500.000\n\n"
            "4. **Tindakan Invasif**:\n"
            "   - Invasive Kecil A s.d. C: Rp750.000 s.d. Rp1.500.000\n"
            "   - Invasive Sedang A s.d. C: Rp3.000.000 s.d. Rp5.000.000\n"
            "   - Invasive Besar A s.d. C: Rp6.500.000 s.d. Rp8.500.000\n"
            "   - Invasive Khusus A s.d. E: Rp9.500.000 s.d. Rp15.000.000\n\n"
            "**Catatan Penting:**\n"
            "- Tindakan CITO: Biaya ditambah 35% dari jasa pelayanan.\n"
            "- Operasi lebih dari 1: Operasi pertama 100%, operasi berikutnya sesuai jasa pelayanan.\n"
            "- Sumber: Pergub No. 34 Tahun 2024 Tarif RSUD Prof. Dr. Margono Soekarjo."
        )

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
        _DAYS = {"senin", "selasa", "rabu", "kamis", "jumat", "jum_at", "sabtu", "minggu", "besok", "lusa", "hari"}
        doctor_terms = [t for t in _extract_clinic_terms(question) if t not in _DAYS]
        if text and doctor_terms:
            # Cocokkan per-TOKEN nama dokter (di depan tanda ':'), bukan
            # substring — "mata" tidak boleh mengenai "PERMATA" (6 Okt 2026).
            # Kata hari (senin/sabtu/dst) dikeluarkan agar tidak memaksa
            # cocok di bagian nama: hari dicek longgar di ekor baris.
            day_terms = [t for t in _extract_clinic_terms(question) if t in _DAYS and t != "hari"]
            lines = [line for line in text.splitlines() if line.strip()]
            header = lines[0] if lines else "Jadwal dokter"
            def _line_ok(line: str) -> bool:
                name_toks = set(re.findall(r"[a-z0-9]+", line.split(":", 1)[0].casefold()))
                if not set(doctor_terms) <= name_toks:
                    return False
                if day_terms:
                    tail = line.split(":", 1)[1].casefold() if ":" in line else ""
                    if not any(d in tail for d in day_terms):
                        return False
                return True
            matches = [line for line in lines[1:] if _line_ok(line)]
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
        # "rawat jalan": "jadwal",  <-- SUDAH DIHAPUS
        "poli": "jadwal",
        "klinik": "jadwal",
        "besuk": "jam_besuk",
        "jenguk": "jam_besuk",
        "menjenguk": "jam_besuk",
        "membesuk": "jam_besuk",
        "menengok": "jam_besuk",
        "tilik": "jam_besuk",
        "kunjung": "jam_besuk",
        "kunjungan": "jam_besuk",
        # "rawat inap": "rawat_inap", <-- DIHAPUS agar sinonim dispatcher tidak memaksa "rawat inap" jadi token internal rawat_inap yang salah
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
        # Tarif/biaya/harga layanan selalu mengalahkan kata yang sama-sama
        # dipakai jalur lain (dokter, rawat inap, IGD, sore). Tanpa guard ini,
        # "tarif dokter spesialis" salah menjadi jadwal dan "biaya rawat inap"
        # salah menjadi jam besuk. Pertanyaan metode bayar tidak masuk tarif.
        if re.search(r"\b(tarif|biaya|harga)\b", normalized_q):
            return "HARGA_TARIF"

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
        if re.search(r"\b(igd|gawat\s*darurat|emergency)\b", normalized_q):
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
        """Pertanyaan menyebut rute tujuan spesifik (ke / jadi / pindah kelas X / ke VIP / ke 1)?"""
        return bool(re.search(r"\b(ke|jadi|pindah\s+ke)\s+(?:kelas\s+)?([ivx]{1,4}|[1-9]|vip|vvip)\b", question.casefold()))

    def _match_tarif_routes(self, question: str, rute_chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Semua chunk tarif yang rute-TUJUAN-nya disebut SETELAH kata 'ke', 'jadi', atau 'pindah ke'."""
        q = re.sub(r"[^\w\s]", " ", question.casefold())
        ks = list(re.finditer(r"\b(ke|jadi|pindah\s+ke)\b", q))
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

        # Prioritaskan pencocokan grup eksplisit (rawat inap, IGD, dll) sebelum pengecekan rawat jalan umum
        requested_group = None
        group_patterns = {
            "rawat_inap": r"\b(rawat\s*inap|inap|kamar)\b",
            "igd": r"\b(igd|gawat\s*darurat|emergency)\b",
            "icu": r"\b(rawat\s*intensif|intensif|icu|iccu|picu|nicu|hcu)\b",
            "tindakan_medik": r"\b(tindakan\s*medik|medik|tindakan|operasi|invasif)\b",
            "radiologi": r"\b(radiologi|ct\s*scan|mri|rontgen)\b",
            "laboratorium": r"\b(laboratorium|lab)\b",
            "persalinan": r"\b(persalinan|kebidanan)\b",
        }
        for group, pattern in group_patterns.items():
            if re.search(pattern, normalized_q):
                requested_group = group
                break

        if requested_group in ("rawat_inap", "igd", "icu", "tindakan_medik"):
            group_docs = []
            for c in candidates:
                t_norm = self._normalize(c.get("document_title") or "")
                if requested_group == "rawat_inap" and ("rawat inap" in t_norm or "inap" in t_norm):
                    group_docs.append(c)
                elif requested_group == "igd" and re.search(group_patterns["igd"], t_norm):
                    group_docs.append(c)
                elif requested_group == "icu" and ("intensif" in t_norm or "icu" in t_norm):
                    group_docs.append(c)
                elif requested_group == "tindakan_medik" and ("tindakan medik" in t_norm or "medik" in t_norm or "tindakan" in t_norm or "operasi" in t_norm or "invasif" in t_norm):
                    group_docs.append(c)
            if group_docs:
                best = group_docs[0]
                answer = _template_for_chunk(best, question)
                if not answer:
                    answer = rt.generic_answer(best.get("chunk_text") or "")
                return {
                    "answer": answer,
                    "sources": [{"document_title": best.get("document_title"), "source_name": best.get("source_name")}],
                    "intent": "KNOWLEDGE_BASE",
                    "retrieval_status": "DISPATCHED",
                }
        elif any(k in normalized_q for k in ["naik kelas", "kenaikan kelas", "iur"]):
            # Jangan intercept kueri kenaikan kelas dengan rawat inap umum atau rawat jalan
            rute = [c for c in candidates if self._parse_metadata(c.get("metadata_json")).get("type") == "tarif_naik_kelas"]
            if rute:
                matches = self._match_tarif_routes(question, rute)
                if len(matches) == 1:
                    best = matches[0]
                    answer = _template_for_chunk(best, question)
                    if not answer:
                        answer = rt.generic_answer(best.get("chunk_text") or "")
                    return {
                        "answer": answer,
                        "sources": [{"document_title": best.get("document_title"), "source_name": best.get("source_name")}],
                        "intent": "KNOWLEDGE_BASE",
                        "retrieval_status": "DISPATCHED",
                    }
                elif matches:
                    ans = rt.tarif_naik_kelas_list(self._tarif_routes_brief(matches))
                    return {
                        "answer": ans,
                        "sources": [{"document_title": candidates[0].get("document_title"), "source_name": candidates[0].get("source_name")}],
                        "intent": "KNOWLEDGE_BASE",
                        "retrieval_status": "DISPATCHED",
                    }
                else:
                    ans = rt.tarif_naik_kelas_list(self._tarif_routes_brief(rute))
                    return {
                        "answer": ans,
                        "sources": [{"document_title": rute[0].get("document_title"), "source_name": rute[0].get("source_name")}],
                        "intent": "KNOWLEDGE_BASE",
                        "retrieval_status": "DISPATCHED",
                    }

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
        elif chosen_cat == "INFO_RS":
            if any(k in normalized_q for k in ["igd", "gawat darurat", "emergency"]):
                igd_chunk = next((c for c in candidates if "igd" in self._normalize(c.get("document_title") or "") or "gawat darurat" in self._normalize(c.get("document_title") or "")), None)
                if igd_chunk:
                    best = igd_chunk
            if not best:
                best = candidates[0]
        elif chosen_cat == "JADWAL_DOKTER":
            terms = _extract_clinic_terms(normalized_q)
            scored = []
            for chunk in candidates:
                text = (chunk.get("chunk_text") or "").lower()
                first_line = text.splitlines()[0] if text else ""
                # Token utuh: "mata" tidak boleh mencocokkan "permata".
                hdr_toks = set(re.findall(r"[a-z0-9]+", first_line))
                txt_toks = set(re.findall(r"[a-z0-9]+", text))
                score = sum(4 if t in hdr_toks else 1 if t in txt_toks else 0 for t in terms)
                if terms and score == 0:
                    continue
                scored.append((score, chunk))
            if not scored:
                if terms:
                    # Spesialisasi ditanya tapi tidak ada di KB (mis. mata/paru,
                    # 6 Okt) -> arahkan ke dokumen "Informasi Jadwal Dokter"
                    # (link resmi) bila ada; kalau tidak, jangan jawab karangan.
                    link = [c for c in candidates
                            if (self._parse_metadata(c.get("metadata_json")).get("type") or "") != "doctor_schedule"]
                    if not link:
                        return None
                    best = link[0]
                else:
                    best = candidates[0]
            else:
                scored.sort(key=lambda x: x[0], reverse=True)
                best = scored[0][1]
        elif chosen_cat == "HARGA_TARIF":
            q_clean = normalized_q
            unloaded_terms = ["rawat inap", "igd", "gawat darurat", "emergency", "radiologi", "laboratorium", "lab", "persalinan", "kebidanan"]
            if any(term in q_clean for term in unloaded_terms):
                matched_group = False
                for chunk in candidates:
                    title_norm = self._normalize(chunk.get("document_title") or "")
                    if any(term in q_clean and term in title_norm for term in unloaded_terms):
                        matched_group = True
                        break
                if not matched_group:
                    # Cek apakah dokumen dengan judul exact/partial ada di DB tapi terfilter
                    all_db_chunks = _fetch_chunks_by_category("HARGA_TARIF", None)
                    for chunk in all_db_chunks:
                        title_norm = self._normalize(chunk.get("document_title") or "")
                        if any(term in q_clean and term in title_norm for term in unloaded_terms):
                            matched_group = True
                            break
                if not matched_group:
                    return {
                        "answer": "Maaf, tarif untuk layanan tersebut belum tersedia di basis informasi DARA. Silakan hubungi petugas rumah sakit untuk konfirmasi.",
                        "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "TARIF_NOT_AVAILABLE",
                    }

            # Kelompok yang disebut eksplisit (IGD, Rawat Inap, ICU, dll.) dicek DI AWAL
            # sebelum pengecekan fallback Rawat Jalan umum.
            requested_group = None
            group_patterns = {
                "rawat_inap": r"\b(rawat\s*inap|kamar)\b",
                "igd": r"\b(igd|gawat\s*darurat|emergency)\b",
                "icu": r"\b(rawat\s*intensif|intensif|icu|iccu|picu|nicu|hcu)\b",
                "tindakan_medik": r"\b(tindakan\s*medik|medik|tindakan|operasi|invasif)\b",
                "radiologi": r"\b(radiologi|ct\s*scan|mri|rontgen)\b",
                "laboratorium": r"\b(laboratorium|lab)\b",
                "persalinan": r"\b(persalinan|kebidanan)\b",
            }
            for group, pattern in group_patterns.items():
                if re.search(pattern, normalized_q):
                    requested_group = group
                    break

            if requested_group:
                group_docs = []
                for chunk in candidates:
                    title_normalized = self._normalize(chunk.get("document_title") or "")
                    if requested_group == "rawat_inap":
                        if "rawat inap" in title_normalized or "inap" in title_normalized:
                            group_docs.append(chunk)
                    else:
                        if re.search(group_patterns[requested_group], title_normalized):
                            group_docs.append(chunk)
                if not group_docs:
                    return {
                        "answer": "Maaf, tarif untuk layanan tersebut belum tersedia di basis informasi DARA. Silakan hubungi petugas rumah sakit untuk konfirmasi.",
                        "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "TARIF_NOT_AVAILABLE",
                    }
                candidates = group_docs
            else:
                # Jika pertanyaan umum tentang rawat jalan tanpa menyebut spesifik layanan
                # (mis. "tarif rawat jalan?"), kembalikan template ringkas rapi tanpa lewat LLM/RAG.
                if "rawat jalan" in normalized_q and not any(k in normalized_q for k in ["reguler", "sore", "eksekutif", "konsul", "subspesialis", "sub spesialis", "inap"]) and "rawat inap" not in normalized_q:
                    rj_chunk = next((c for c in candidates if "tarif rawat jalan" in (c.get("document_title") or "").casefold()), candidates[0] if candidates else None)
                    if rj_chunk:
                        summary_ans = (
                            "Berikut ringkasan tarif pemeriksaan Rawat Jalan RSUD Prof. Dr. Margono Soekarjo:\n\n"
                            "1. Rawat Jalan Reguler: Rp110.000 (Sarana Rp44.000 + Pelayanan Rp66.000)\n"
                            "2. Rawat Jalan Reguler (Sore): Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
                            "3. Rawat Jalan Eksekutif: Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
                            "4. Rawat Jalan Eksekutif (Sore): Rp210.000 (Sarana Rp63.000 + Pelayanan Rp147.000)\n\n"
                            "Satuan: per kunjungan/pemeriksaan. Sebutkan jenis layanan yang lebih spesifik (mis. reguler sore atau konsul) jika membutuhkan rincian lebih detail."
                        )
                        return {
                            "answer": summary_ans,
                            "sources": [{"document_title": rj_chunk.get("document_title"), "source_name": rj_chunk.get("source_name")}],
                            "intent": "KNOWLEDGE_BASE",
                            "retrieval_status": "DISPATCHED",
                        }
                else:
                    # Coba cari dokumen tarif rawat jalan walau query tidak mengandung kata persis "rawat jalan"
                    # tetapi masuk kategori HARGA_TARIF dengan istilah umum
                    rj_chunk = next((c for c in candidates if "tarif rawat jalan" in (c.get("document_title") or "").casefold()), None)
                    if rj_chunk and not any(k in normalized_q for k in ["reguler", "sore", "eksekutif", "konsul", "subspesialis", "sub spesialis", "inap"]) and "rawat inap" not in normalized_q:
                        summary_ans = (
                            "Berikut ringkasan tarif pemeriksaan Rawat Jalan RSUD Prof. Dr. Margono Soekarjo:\n\n"
                            "1. Rawat Jalan Reguler: Rp110.000 (Sarana Rp44.000 + Pelayanan Rp66.000)\n"
                            "2. Rawat Jalan Reguler (Sore): Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
                            "3. Rawat Jalan Eksekutif: Rp160.000 (Sarana Rp64.000 + Pelayanan Rp96.000)\n"
                            "4. Rawat Jalan Eksekutif (Sore): Rp210.000 (Sarana Rp63.000 + Pelayanan Rp147.000)\n\n"
                            "Satuan: per kunjungan/pemeriksaan. Sebutkan jenis layanan yang lebih spesifik (mis. reguler sore atau konsul) jika membutuhkan rincian lebih detail."
                        )
                        return {
                            "answer": summary_ans,
                            "sources": [{"document_title": rj_chunk.get("document_title"), "source_name": rj_chunk.get("source_name")}],
                            "intent": "KNOWLEDGE_BASE",
                            "retrieval_status": "DISPATCHED",
                        }

                # Kelompok yang disebut eksplisit wajib cocok pada judul dokumen.
                # "rawat inap" tidak boleh mengembalikan TARIF RAWAT JALAN dan
                # kelompok yang belum diunggah (IGD/ICU) tidak boleh memakai tarif lain.
                if any(term in normalized_q for term in ["rawat inap", "igd", "gawat darurat", "emergency", "icu", "iccu", "picu", "nicu", "hcu", "radiologi", "laboratorium", "lab", "operasi", "persalinan", "kebidanan"]):
                    return {
                        "answer": "Maaf, tarif untuk layanan tersebut belum tersedia di basis informasi DARA. Silakan hubungi petugas rumah sakit untuk konfirmasi.",
                        "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "TARIF_NOT_AVAILABLE",
                    }
                candidates = [c for c in candidates if (self._parse_metadata(c.get("metadata_json")).get("type") != "tarif_naik_kelas")]
                if not candidates or not any("rawat jalan" in (c.get("document_title") or "").casefold() for c in candidates):
                    return {
                        "answer": "Maaf, tarif untuk layanan tersebut belum tersedia di basis informasi DARA. Silakan hubungi petugas rumah sakit untuk konfirmasi.",
                        "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "TARIF_NOT_AVAILABLE",
                    }

            # Dokumen tarif layanan umum dipilih berdasar kecocokan token pada
            # judul+isi; jangan selalu mengambil chunk pertama (kenaikan kelas)
            # untuk pertanyaan seperti "biaya rawat jalan sore".
            q_tokens = set(re.findall(r"[a-z0-9]+", normalized_q))
            tariff_terms = q_tokens - {"tarif", "biaya", "harga", "berapa", "rp", "rsms", "rsud", "margono", "soekarjo"}
            scored_docs = []
            rute: list[dict[str, Any]] = []
            for chunk in candidates:
                meta = self._parse_metadata(chunk.get("metadata_json"))
                if meta.get("type") == "tarif_naik_kelas":
                    continue
                title_tokens = set(re.findall(r"[a-z0-9]+", (chunk.get("document_title") or "").casefold()))
                text_tokens = set(re.findall(r"[a-z0-9]+", (chunk.get("chunk_text") or "").casefold()))
                score = sum(4 if term in title_tokens else 1 for term in tariff_terms if term in text_tokens)
                if score:
                    scored_docs.append((score, chunk))

            if scored_docs:
                scored_docs.sort(key=lambda item: item[0], reverse=True)
                best = scored_docs[0][1]
            elif requested_group and candidates:
                best = candidates[0]
            else:
                if any(term in normalized_q for term in ["rawat inap", "igd", "gawat darurat", "emergency", "icu", "iccu", "picu", "nicu", "hcu", "radiologi", "laboratorium", "lab", "operasi", "persalinan", "kebidanan"]):
                    return {
                        "answer": "Maaf, tarif untuk layanan tersebut belum tersedia di basis informasi DARA. Silakan hubungi petugas rumah sakit untuk konfirmasi.",
                        "sources": [], "intent": "KNOWLEDGE_BASE", "retrieval_status": "TARIF_NOT_AVAILABLE",
                    }
                service_terms = tariff_terms - {"kelas", "i", "ii", "iii", "vip", "vvip", "naik", "kenaikan", "iur"}
                if service_terms:
                    return None
                rute = [c for c in candidates
                    if (self._parse_metadata(c.get("metadata_json")).get("type") == "tarif_naik_kelas")]
            if rute and not scored_docs:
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
            elif not scored_docs:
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
        categories_to_try.sort(key=lambda c: (c != category_hint, c != "HARGA_TARIF"))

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
            return bool(re.search(r"\b(tarif|biaya|harga|naik kelas|kenaikan kelas|iur)\b", normalized_q))
        if category == "JADWAL_DOKTER":
            return bool(re.search(r"\b(jadwal|dokter|dr|drg|spesialis|klinik|poli)\b", normalized_q))
        if category == "JAM_PELAYANAN":
            return bool(re.search(r"\b(jam_besuk|kunjung|rawat_inap|pendaftaran|loket|registrasi|rawat jalan|poliklinik)\b", normalized_q))
        if category == "BPJS":
            return bool(re.search(r"\b(bpjs|jaminan_kesehatan|jkn)\b", normalized_q))
        if category == "INFO_RS":
            return bool(re.search(r"\b(lokasi|kontak|alamat|telepon|nomor|parkir|igd|gawat\s*darurat|emergency)\b", normalized_q))
        if category == "PENDAFTARAN_ONLINE":
            return bool(re.search(r"\b(daftar|online|aplikasi|app|website|situs|akun|password|lupa password)\b", normalized_q))
        return False


dispatcher_service = DispatcherService()
