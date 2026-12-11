import re
from dataclasses import dataclass


SENSITIVE_INPUT_ANSWER = (
    "Untuk keamanan data pribadi, jangan kirimkan NIK, nomor rekam medis, "
    "nomor kartu, kata sandi, atau data identitas sensitif melalui chatbot. "
    "Silakan hapus data tersebut dan ajukan pertanyaan layanan secara umum."
)


@dataclass(frozen=True)
class GuardrailResult:
    is_allowed: bool
    is_sensitive: bool
    safe_preview: str
    reason: str | None = None
    nickname: str | None = None


NOT_NAMES = {
    "ya", "iya", "tidak", "nggak", "gak", "test", "tes", "halo", "hai", "hi",
    "oke", "ok", "makasih", "terima kasih", "apa", "apaan", "help", "bantuan",
    "menu", "pagi", "siang", "sore", "malam", "permisi", "maaf", "mohon",
    "info", "informasi", "boleh", "bisa", "cara", "syarat", "lokasi", "alamat",
    "kontak", "nomor", "jagak", "p", "ping", "haha", "hahaha", "hehe", "o",
    "ou", "yoi", "yoo", "y", "g", "gg", "hmm", "hm", "nih", "sini",
    "apa kabar", "siapa kamu", "kamu siapa", "assalamualaikum", "shalom",
}

# Kata gejala / situasi darurat. Pesan yang memuat kata ini BUKAN nama orang —
# jangan diroute ke balasan perkenalan (kasus 6 Okt 2026: "nyeri dada" dijawab
# "Halo, Nyeri Dada. Senang berkenalan dengan Anda."). Biar pesan lewat pipeline
# normal -> router keyword/LLM menanganinya (EMERGENCY / KNOWLEDGE_BASE).
# Catatan: tetap sinkron dengan _contains_emergency_keyword di router_service.
SYMPTOM_PATTERN = re.compile(
    r"\b(nyeri|sakit|sesak|demam|pusing|mual|muntah|lemas|lelah|pingsan|"
    r"kejang|berdarah|pendarahan|perdarahan|darah|stroke|darurat|gawat|"
    r"bunuh|keracunan|overdosis|kecelakaan|sulit\s+bernapas|tidak\s+sadar)\b",
    re.IGNORECASE,
)


def _looks_like_symptom(text: str) -> bool:
    return bool(SYMPTOM_PATTERN.search(text))


# Kata informational/topik: jika pesan berisi salah satunya, pesan itu
# pertanyaan layanan (mis. "jadwal dokter mata", "poli paru", "dokter anak"),
# BUKAN nama panggilan. Sinkron dengan QUESTION_WORDS di chat.js — namun
# backend harus setara karena klien mengirim pertanyaan semacam ini ke /api/chat
# dan extract_nickname tidak boleh menelannya (kasus 6 Okt 2026:
# "jadwal dokter anak" dijawab "Halo, Jadwal Dokter Anak...").
INFORMATIONAL_WORDS = {
    # topik layanan
    "jadwal", "dokter", "dr", "drg", "spesialis", "praktik", "praktek",
    "klinik", "poli", "poliklinik", "unit", "geriatri", "paviliun", "abiyasa",
    "eksekutif", "bpjs", "igd", "rawat", "inap", "jalan", "kontrol", "periksa",
    "kunjungan", "besuk", "jam", "hari", "buka", "tutup", "biaya", "tarif",
    "harga", "parkir", "lokasi", "alamat", "kontak", "nomor", "telepon",
    "pendaftaran", "daftar", "antrean", "antrian", "layanan", "pelayanan",
    "surat", "rekam", "medis", "kelas", "kamar", "rujuk", "rujukan", "obat",
    "tindakan", "hasil", "lab", "laboratorium", "pasien",
    # nama spesialisasi (doc jadwal dokter RSMS + umum; "mata","jantung"
    # disertakan atas persetujuan user 6 Okt 2026)
    "jawdal", "jadal", "jadwl",
    "anak", "mata", "jantung", "bedah", "orthopedi", "ortopedi", "saraf",
    "urologi", "kulit", "kelamin", "paru", "tht", "telinga", "hidung",
    "tenggorokan", "jiwa", "psikologi", "kandungan", "kebidanan", "obstetri",
    "ginekologi", "gizi", "gigi", "mulut", "konservasi", "ortodonti",
    "prostodonsia", "periodonsia", "implant", "onkologi", "hematologi",
    "gastro", "enterologi", "hepatologi", "digestive", "digestif", "endokrin",
    "diabetes", "dm", "ginjal", "hipertensi", "dialisis", "hemodialisis",
    "infertil", "kesuburan", "reproduksi", "fetomaternal", "fetal", "maternal",
    "toraks", "torak", "kardiak", "vaskular", "btkv", "andrologi", "okupasi",
    "forensik", "anestesi", "radiologi", "patologi", "mikrobiologi",
    "kardiologi",
}


def _token_informational(text: str) -> bool:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for t in tokens:
        # lemaskan sufiks ringan Indonesia (jadwalnya, dokternya, polinya)
        for suf in ("nya", "lah", "pun", "kah"):
            if t.endswith(suf) and len(t) > len(suf):
                t = t[: -len(suf)]
                break
        if t in INFORMATIONAL_WORDS:
            return True
    return False


# Subset topik yang TAK mungkin menjadi nama orang — dipakai juga untuk
# memfilter kandidat pada jalur eksplisit ("nama saya ..."). Kata spesialisasi
# seperti "anak"/"mata" sengaja TIDAK masuk sini agar nama riil ("Nama saya
# Anak Agung", "Matahari") tetap diterima.
STRONG_TOPIC_WORDS = {
    "jadwal", "dokter", "drg", "spesialis", "praktik", "praktek", "klinik",
    "poli", "poliklinik", "igd", "bpjs", "rawat", "besuk", "kunjungan",
    "parkir", "biaya", "tarif", "harga", "antrean", "antrian", "pendaftaran",
    "daftar", "rujuk", "rujukan", "rekam", "medis", "laboratorium", "jam",
    "layanan", "pelayanan", "hemodialisis", "dialisis", "fetomaternal",
    "gastroenterologi", "hepatologi", "orthopedi", "ortopedi", "urologi",
    "kardiologi", "hematologi", "onkologi", "endokrin", "konservasi",
    "prostodonsia", "periodonsia", "ortodonti", "okupasi", "anestesi",
    "radiologi", "patologi", "mikrobiologi", "forensik", "andrologi",
}


def _strong_topic(text: str) -> bool:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return any(t in STRONG_TOPIC_WORDS for t in tokens)

EXPLICIT_NAME_PATTERN = re.compile(
    r"^(?:perkenalkan[ ,]*)?(?:nama saya|nama ku|namaku|panggil saya|saya)\s+"
    r"([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’ -]{1,30})$",
    re.IGNORECASE | re.UNICODE,
)

SKIP_NAME_PATTERN = re.compile(
    r"^(lewati|skip|langsung(?: saja)?|tidak perlu|ga perlu|gak perlu|nggak perlu|tanpa nama)$",
    re.IGNORECASE,
)


def _title_case_name(value: str) -> str:
    value = value.strip()
    parts = value.split()
    return " ".join(part.capitalize() for part in parts)


def extract_nickname(message: str) -> str | None:
    cleaned = message.strip()
    if not cleaned:
        return None

    if SKIP_NAME_PATTERN.match(cleaned):
        return None

    # Keselamatan: pesan memuat kata gejala/darurat (mis. "nyeri dada",
    # "saya sesak napas", "mau bunuh diri") BUKAN nama — biarkan pipeline
    # normal meroute-nya ke EMERGENCY/KNOWLEDGE_BASE, bukan ke greeting.
    if _looks_like_symptom(cleaned):
        return None

    explicit = EXPLICIT_NAME_PATTERN.match(cleaned)
    if explicit:
        candidate = explicit.group(1).strip()
        if _strong_topic(candidate):
            return None
        candidate = _title_case_name(candidate)
        if 2 <= len(candidate) <= 40:
            return candidate
        return None

    lowered = cleaned.lower()
    if lowered in NOT_NAMES:
        return None

    # Pertanyaan layanan pendek ("jadwal dokter mata", "poli paru",
    # "dokter anak", "bpjs") bukan nama — biarkan pipeline normal menjawab.
    if _token_informational(cleaned):
        return None

    tokens = lowered.split()
    if len(tokens) == 1 and len(cleaned) <= 20 and cleaned.isalpha():
        return None

    if len(tokens) > 3:
        return None

    if not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’ .-]{1,30}", cleaned):
        return None

    if "?" in cleaned:
        return None

    return _title_case_name(cleaned)


def redact_sensitive_text(text: str) -> str:
    result = text

    # NIK Indonesia: 16 digit, boleh dipisahkan spasi atau tanda hubung.
    result = re.sub(
        r"\b(?:\d[\s-]?){16}\b",
        "[NIK_DISEMBUNYIKAN]",
        result,
    )

    # Label nomor rekam medis / nomor kartu.
    result = re.sub(
        r"(?i)\b(no\.?|nomor)?\s*(rm|rekam\s*medis|kartu\s*bpjs)\s*[:#-]?\s*\d{5,}",
        "[DATA_MEDIS_DISEMBUNYIKAN]",
        result,
    )

    # Email.
    result = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[EMAIL_DISEMBUNYIKAN]",
        result,
    )

    # Nomor telepon Indonesia sederhana.
    result = re.sub(
        r"\b(?:\+62|62|0)8\d{8,12}\b",
        "[NOMOR_TELEPON_DISEMBUNYIKAN]",
        result,
    )

    return result


def contains_sensitive_input(original: str, redacted: str) -> bool:
    return original != redacted


def validate_chat_message(message: str, max_length: int) -> GuardrailResult:
    cleaned = message.strip()

    if len(cleaned) < 1:
        return GuardrailResult(
            is_allowed=False,
            is_sensitive=False,
            safe_preview="",
            reason="Pesan tidak boleh kosong.",
        )

    if len(cleaned) > max_length:
        return GuardrailResult(
            is_allowed=False,
            is_sensitive=False,
            safe_preview=cleaned[:500],
            reason=f"Pesan maksimal {max_length} karakter.",
        )

    redacted = redact_sensitive_text(cleaned)
    sensitive = contains_sensitive_input(cleaned, redacted)

    if sensitive:
        return GuardrailResult(
            is_allowed=False,
            is_sensitive=True,
            safe_preview=redacted[:500],
            reason=SENSITIVE_INPUT_ANSWER,
        )

    nickname = extract_nickname(cleaned)

    return GuardrailResult(
        is_allowed=True,
        is_sensitive=False,
        safe_preview=redacted[:500],
        nickname=nickname,
    )
