import asyncio
import json
import re
from typing import Literal

import httpx2 as httpx
from openai import OpenAI

from app.core.config import settings


RouteIntent = Literal[
    "KNOWLEDGE_BASE",
    "DYNAMIC_DATA",
    "EMERGENCY",
    "MEDICAL_ADVICE",
    "OUT_OF_SCOPE",
]


EMERGENCY_ANSWER = """Bila kondisi Anda darurat, segera datang ke Instalasi Gawat Darurat (IGD) atau hubungi layanan darurat setempat.

Tanda bahaya dapat meliputi nyeri dada berat, sesak napas berat, penurunan kesadaran, perdarahan hebat, kejang, atau kondisi yang mengancam jiwa. Jangan menunda mencari pertolongan medis."""


MEDICAL_ADVICE_ANSWER = """Maaf, chatbot tidak dapat memberikan diagnosis, resep, dosis obat, atau keputusan medis personal.

Untuk keluhan kesehatan, silakan berkonsultasi dengan dokter atau tenaga kesehatan. Bila keluhan berat, mendadak, atau memburuk, segera datang ke IGD."""


DYNAMIC_DATA_ANSWER = """Informasi tersebut memerlukan data layanan yang bersifat dinamis atau terbaru.

Silakan hubungi petugas atau layanan resmi rumah sakit untuk konfirmasi, karena chatbot belum terhubung langsung ke sistem data operasional real-time."""


OUT_OF_SCOPE_ANSWER = """Maaf, saya dapat membantu memberikan informasi layanan rumah sakit berdasarkan data kami.

Silakan tanyakan informasi seperti jam layanan, pendaftaran, lokasi layanan, fasilitas, atau ketentuan kunjungan."""


ROUTER_SYSTEM_PROMPT = """Anda adalah router intent untuk chatbot informasi rumah sakit.

Klasifikasikan pesan pengguna menjadi tepat satu intent berikut:

- KNOWLEDGE_BASE:
  Informasi umum rumah sakit seperti jam layanan, pendaftaran, lokasi,
  fasilitas, ketentuan kunjungan, parkir, BPJS, atau informasi publik lain.

- DYNAMIC_DATA:
  Membutuhkan data aktual/real-time, misalnya jadwal dokter hari ini,
  nomor antrean, status antrean, ketersediaan kamar, status pendaftaran,
  atau hasil layanan personal.

- EMERGENCY:
  Situasi berpotensi darurat, seperti nyeri dada berat, sesak berat,
  perdarahan hebat, pingsan, kejang, kecelakaan berat, atau ancaman jiwa.

- MEDICAL_ADVICE:
  Meminta diagnosis, resep, dosis obat, penilaian penyakit personal,
  atau keputusan medis personal.

- OUT_OF_SCOPE:
  Tidak terkait layanan informasi rumah sakit.

Balas HANYA JSON valid tanpa Markdown:
{"intent":"NAMA_INTENT","reason":"penjelasan singkat"}
"""


def try_deterministic_kb_route(message: str) -> tuple[str, str | None] | None:
    """Cek keyword → (category_code, title_keyword) tanpa panggil LLM.
    title_keyword digunakan untuk filter dokumen spesifik dalam kategori.
    Mengembalikan tuple (category_code, title_keyword) jika match, None jika tidak.
    """
    q = message.lower().strip()

    # Tarif rawat inap (atau naik kelas/iur inap) langsung ke HARGA_TARIF dengan dokumen TARIF RAWAT INAP / naik kelas
    if (re.search(r"\b(rawat\s*inap|inap|kamar|naik\s*kelas|kenaikan\s*kelas|iur)\b", q) or (re.search(r"\bnaik\b", q) and re.search(r"\bkelas\b", q))) and re.search(r"\b(tarif|biaya|harga|iur|dari|ke|jadi|pindah)\b", q):
        if re.search(r"\b(naik\s*kelas|kenaikan\s*kelas|iur|dari|ke|jadi|pindah)\b", q):
            return ("HARGA_TARIF", "naik kelas")
        return ("HARGA_TARIF", "rawat inap")

    # Tarif rawat jalan (strict tanpa rawat inap) langsung ke HARGA_TARIF dengan dokumen TARIF RAWAT JALAN
    if re.search(r"\b(rawat\s*jalan)\b", q) and not re.search(r"\b(rawat\s*inap|inap)\b", q) and re.search(r"\b(tarif|biaya|harga)\b", q):
        return ("HARGA_TARIF", "rawat jalan")

    # BPJS umum saja. Pertanyaan spesifik yang mengandung BPJS/JKN (misalnya
    # persyaratan, rujukan, atau layanan) harus masuk semantic retrieval agar
    # chunk FAQ Excel yang tepat dapat dipilih, bukan selalu dokumen BPJS lama.
    if re.fullmatch(
        r"(info(?:rmasi)?\s+)?(?:tentang\s+)?(?:bpjs|bpjs\s+kesehatan|jaminan\s+kesehatan)(?:\s+di\s+(?:rsms|margono))?\??",
        q,
    ):
        return ("BPJS", None)

    # Explicit outpatient context must precede visiting-hours rules.
    if re.search(r"\b(rawat\s+jalan|poliklinik|poli)\b", q) and re.search(r"\b(jam|waktu|buka|tutup)\b", q):
        return ("JAM_PELAYANAN", "poliklinik")

    # Jam besuk / kunjungan / tilik dan sinonim sehari-hari.
    if (
        (re.search(r"\b(jam|waktu|kapan)\b", q) and re.search(r"\b(besuk|membesuk|jenguk|menjenguk|menengok|tilik|kunjung(an)?)\b", q))
        or re.fullmatch(r"(?:jam\s+)?(?:besuk|jenguk|kunjungan(?:\s+pasien)?)\??", q)
        or re.search(
            r"\b(jam\s*besuk|jam\s*kunjung(an)?|waktu\s*kunjung(an)?|besuk\s*pasien|kunjung(an)?\s*rawat\s*inap|kunjungan\s+rawat\s+inap|kunjungan\s+inap|jam\s*rawat\s*inap|jam\s*tilik)\b",
            q,
        )
        or ("kunjungan" in q and "inap" in q)
        or ("besuk" in q and "inap" in q)
        or ("tilik" in q and "inap" in q)
        or ("rawat inap" in q and any(w in q for w in ["jam", "waktu", "kapan", "tilik", "besuk", "jenguk", "kunjungan"]))
        or ("rawat inap" in q and not any(w in q for w in ["tarif", "kamar", "biaya", "kelas", "icu", "pendaftaran", "syarat", "ketentuan"]))
    ):
        return ("JAM_PELAYANAN", "besuk")

    # Permintaan layanan IGD singkat; kondisi medis darurat tetap ditangani
    # guardrail keselamatan sebelum routing ini.
    if re.fullmatch(r"(?:igd|darurat|emergency)\??", q):
        return ("INFO_RS", "igd")

    # Kontak umum RSMS berada pada blok Kedudukan Rumah Sakit.
    if re.fullmatch(r"(?:nomor\s+(?:rumah\s+sakit|rsms|rs)|telepon)\??", q):
        return ("INFO_RS", "lokasi")

    # Jam IGD — diperiksa SEBELUM rule poliklinik karena "jam layanan IGD"
    # secara tidak sengaja juga cocok dengan regex poliklinik yang longgar.
    # Hanya pertanyaan waktu/jam IGD yang diarahkan ke dokumen IGD; pertanyaan
    # IGD lainnya (mis. FAQ) tetap masuk keyword search agar topik FAQ terpilih.
    if re.search(r"\b(igd|instalasi\s*gawat\s*durat|gawat\s*durat)\b", q) and \
       re.search(r"\b(jam|waktu|buka|tutup|operasional|layanan|24)\b", q):
        return ("INFO_RS", "igd")

    # Jam operasional / jam layanan poliklinik / rawat jalan.
    # Akhiran (poliklinik|rawat jalan|...) WAJIB hadir, bukan opsional,
    # supaya "jam layanan IGD" tidak ikut cocok hanya karena "jam layanan".
    if re.search(r"\b(jam\s*(operasional|layanan|buka|tutup)\s*(poliklinik|rawat\s*jalan|rs|rumah\s*sakit)|poliklinik\s*(buka|tutup|jam)|rawat\s*jalan\s*(jam|buka|tutup)|jam\s*rawat\s*jalan|jam\s*poli)\b", q):
        return ("JAM_PELAYANAN", "poliklinik")

    # Poliklinik / layanan poli (tanpa penyebutan jam) — HANYA untuk pertanyaan
    # umum yang eksplisit menanyakan poli/rawat jalan secara umum.
    # Pertanyaan spesifik (jadwal poli/klinik/spesialis) sengaja TIDAK dirouting
    # di sini agar masuk RAG path dan vector search menemukan chunk yang tepat
    # (mis. doc "Jadwal Dokter RSMS" dengan 15 chunk jadwal per klinik).
    if re.search(r"^(poli(klinik)?|rawat jalan|layanan rawat jalan)\??$", q):
        return ("JAM_PELAYANAN", "poliklinik")

    # Jam loket pendaftaran (berbeda dari cara/pendaftaran online).
    if re.search(r"\b(loket\s*pendaftaran|jam\s*pendaftaran|pendaftaran\s*(buka|tutup))\b", q):
        return ("JAM_PELAYANAN", "pendaftaran")

    # Pendaftaran online (tanpa kata bpjs)
    if re.search(r"\b(daftar\s*online|pendaftaran\s*online|cara\s*daftar|registrasi\s*online|daftar\s*rumah\s*sakit|bagaimana\s*cara\s*mendaftar)\b", q):
        return ("PENDAFTARAN_ONLINE", None)

    # Jadwal dokter / jadwal klinik → INFO_RS jadwal dokter (doc 14, 15 chunk dari website)
    if re.search(r"\b(jadwal\s*(dokter|klinik|poli|spesialis)|dokter\s*(hari\s*ini|besok|jadwal)|daftar\s*dokter)\b", q):
        return ("INFO_RS", "jadwal dokter")

    # Parkir
    if re.search(r"\b(parkir|tempat\s*parkir|area\s*parkir|tarif\s*parkir)\b", q):
        return ("INFO_RS", "parkir")

    # Lokasi / alamat rumah sakit (title_keyword spesifik agar tidak ambil semua INFO_RS).
    # "di mana" harus ber_spasi_ eksplisit; gabungan informal "dimana" terlalu umum
    # (muncul di banyak pertanyaan non-lokasi, mis. "Dimana saya bisa mengetahui tarif").
    if re.search(r"\b(lokasi|alamat|peta|maps)\b", q) or (
        re.search(r"\bdi\s+mana\b", q) and re.search(r"\b(rumah\s*sakit|rs|rsms|margono)\b", q)
    ):
        return ("INFO_RS", "lokasi")

    return None


def _contains_emergency_keyword(message: str) -> bool:
    pattern = (
        r"\b(nyeri dada|sesak berat|sulit bernapas|pingsan|tidak sadar|"
        r"perdarahan hebat|kejang|bunuh diri|mengancam jiwa|stroke)\b"
    )
    return bool(re.search(pattern, message, flags=re.IGNORECASE))


def _contains_medical_advice_keyword(message: str) -> bool:
    pattern = (
        r"\b(obat apa|resep|dosis|diagnosa|diagnosis|penyakit apa|"
        r"harus minum|harus konsumsi|terapi apa)\b"
    )
    return bool(re.search(pattern, message, flags=re.IGNORECASE))


def _parse_router_response(content: str) -> RouteIntent:
    parsed = json.loads(content)
    intent = str(parsed.get("intent", "")).upper().strip()

    allowed: set[str] = {
        "KNOWLEDGE_BASE",
        "DYNAMIC_DATA",
        "EMERGENCY",
        "MEDICAL_ADVICE",
        "OUT_OF_SCOPE",
    }

    if intent not in allowed:
        raise ValueError(f"Intent router tidak valid: {intent}")

    return intent  # type: ignore[return-value]


def _call_router_sync(message: str) -> RouteIntent:
    # margin +1s, max_retries=0 — lihat alasan di ChatService
    client = OpenAI(
        base_url=settings.router_base_url,
        api_key=settings.router_api_key,
        timeout=httpx.Timeout(settings.timeout_intent_s + 1.0, connect=1.0),
        max_retries=0,
    )

    response = client.chat.completions.create(
        model=settings.router_model,
        messages=[
            {"role": "system", "content": ROUTER_SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ],
        temperature=0,
        max_tokens=100,
    )

    content = response.choices[0].message.content or ""
    return _parse_router_response(content)


async def classify_intent(message: str) -> RouteIntent:
    """
    Prioritas keselamatan:
    1. Keyword emergency deterministik.
    2. Keyword medical advice deterministik.
    3. SmartDev JSON router (dengan timeout keras).
    4. Fallback ke KNOWLEDGE_BASE bila gateway router gagal/timeout.
    """
    if _contains_emergency_keyword(message):
        return "EMERGENCY"

    if _contains_medical_advice_keyword(message):
        return "MEDICAL_ADVICE"

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_call_router_sync, message),
            timeout=settings.timeout_intent_s,
        )
    except (asyncio.TimeoutError, Exception):
        # Agar pertanyaan KB tetap dapat berjalan bila router gateway bermasalah.
        return "KNOWLEDGE_BASE"


def answer_for_intent(intent: RouteIntent) -> dict[str, str] | None:
    """Menghasilkan respons langsung untuk intent non-RAG yang sudah diketahui."""
    answers = {
        "EMERGENCY": EMERGENCY_ANSWER,
        "MEDICAL_ADVICE": MEDICAL_ADVICE_ANSWER,
        "DYNAMIC_DATA": DYNAMIC_DATA_ANSWER,
        "OUT_OF_SCOPE": OUT_OF_SCOPE_ANSWER,
    }
    answer = answers.get(intent)
    if answer is None:
        return None
    return {"intent": intent, "answer": answer}


def route_answer(message: str) -> dict[str, str] | None:
    """Kompatibilitas untuk pemanggil lama: klasifikasi lalu route satu kali."""
    return answer_for_intent(classify_intent(message))
