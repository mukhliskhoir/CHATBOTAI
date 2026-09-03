import json
import re
from typing import Literal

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


OUT_OF_SCOPE_ANSWER = """Maaf, saya dapat membantu memberikan informasi layanan rumah sakit berdasarkan Knowledge Base yang tersedia.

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


def classify_intent(message: str) -> RouteIntent:
    """
    Prioritas keselamatan:
    1. Keyword emergency deterministik.
    2. Keyword medical advice deterministik.
    3. SmartDev JSON router.
    4. Fallback ke KNOWLEDGE_BASE bila gateway router gagal.
    """
    if _contains_emergency_keyword(message):
        return "EMERGENCY"

    if _contains_medical_advice_keyword(message):
        return "MEDICAL_ADVICE"

    try:
        client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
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

    except Exception:
        # Agar pertanyaan KB tetap dapat berjalan bila router gateway bermasalah.
        return "KNOWLEDGE_BASE"


def route_answer(message: str) -> dict[str, str] | None:
    """
    Menghasilkan respons langsung untuk route non-RAG.
    Jika hasilnya None, lanjut ke RAG Knowledge Base.
    """
    intent = classify_intent(message)

    answers = {
        "EMERGENCY": EMERGENCY_ANSWER,
        "MEDICAL_ADVICE": MEDICAL_ADVICE_ANSWER,
        "DYNAMIC_DATA": DYNAMIC_DATA_ANSWER,
        "OUT_OF_SCOPE": OUT_OF_SCOPE_ANSWER,
    }

    answer = answers.get(intent)

    if answer is None:
        return None

    return {
        "intent": intent,
        "answer": answer,
    }
