import asyncio
import json
import logging
import re
from typing import Any

from app.core.config import settings
from app.services.chat_service import ChatService

logger = logging.getLogger(__name__)

KNOWN_INTENTS = [
    "JADWAL_DOKTER",
    "JAM_PELAYANAN",
    "INFO_RS",
    "BPJS",
    "FAQ_RSMS",
    "PENDAFTARAN_ONLINE",
    "EMERGENCY",
    "MEDICAL_ADVICE",
    "OUT_OF_SCOPE",
]

_INTENT_ALIASES = {
    "JADWAL": "JADWAL_DOKTER",
    "JAM_LAYANAN": "JAM_PELAYANAN",
    "LOKASI": "INFO_RS",
    "PARKIR": "INFO_RS",
    "IGD": "INFO_RS",
    "TARIF": "FAQ_RSMS",
    "PEMBAYARAN": "FAQ_RSMS",
    "DAFTAR": "PENDAFTARAN_ONLINE",
    "APLIKASI": "PENDAFTARAN_ONLINE",
    "ONLINE": "PENDAFTARAN_ONLINE",
    "PENDAFTARAN": "PENDAFTARAN_ONLINE",
}

# Local pattern matcher: cepat, deterministik, tidak butuh LLM.
_LOCAL_PATTERNS = [
    (
        "JADWAL_DOKTER",
        re.compile(
            r"\b(jadwal|praktek|praktik)\b.*\b(dokter|dr|drg|spesialis|klinik|poli)\b"
        ),
    ),
    (
        "JADWAL_DOKTER",
        re.compile(
            r"\b(dokter|dr|drg|spesialis|klinik|poli)\b.*\b(jadwal|praktek|praktik)\b"
        ),
    ),
    ("JAM_PELAYANAN", re.compile(r"\b(jam\s+)?(buka|tutup|tutup|kunjung|daftar|pendaftaran)\b")),
    ("INFO_RS", re.compile(r"\b(alamat|lokasi|parkir|igd|gawat\s+darurat|kontak|telepon|posyandu|unit\s+rawat\s+intensif|rujuk|kamar|fasilitas|letak|prosedur|tata\s+cara|cara\s+berobat|masuk\s+rs|pulang|pasien\s+baru)\b")),
    ("BPJS", re.compile(r"\b(bpjs|jkn|jaminan\s+kesehatan|rujukan\s+bpjs)\b")),
    ("FAQ_RSMS", re.compile(r"\b(tarif|harga|biaya|komplain|pengaduan|asuransi|kelas\s+kamar|pembayaran|non-tunai|debit|kredit|qris|cashless|obat|diagnosa|gejala|sakit|tindakan|biaya)\b")),
    ("PENDAFTARAN_ONLINE", re.compile(r"\b(daftar\s+online|registrasi\s+online|aplikasi\s+rsms|website\s+rsms|situs\s+rsms|akun|password|lupa\s+password|login|daftar|registrasi)\b")),
    ("EMERGENCY", re.compile(r"\b(darurat|kecelakaan|ambulans|gawat|cegah|urgensi|segera|tolong\s+segera|mengalami\s+kecelakaan)\b")),
    ("MEDICAL_ADVICE", re.compile(r"\b(obat\s+apa|diagnosa|gejala\s+saya|sakit\s+apa|tindakan\s+medis|perawatan\s+medis|sakit\s+bagian|konsultasi\s+medis)\b")),
    ("OUT_OF_SCOPE", re.compile(r"\b(halo|hai|hi|selamat\s+(pagi|siang|sore|malam)|terima\s+kasih|makasih|maaf|permisi|boleh\s+saya|ada\s+yang\s+bisa|bisa\s+bantu|lelucon|joke|gimmick|rejeki|love|jodoh)\b")),
]


def _local_classify(question: str) -> dict[str, Any] | None:
    q = re.sub(r"\s+", " ", question.casefold()).strip(" .?!")
    for intent, pattern in _LOCAL_PATTERNS:
        if pattern.search(q):
            return {"intent": intent, "entity": q, "confidence": 0.85}
    return None


_SYSTEM_PROMPT = """Kamu adalah classifier untuk chatbot RSUD Prof. Dr. Margono Soekarjo (RSMS).
Tugas: klasifikasikan pertanyaan pasien menjadi ONE intent dan ekstrak entity utama.

Intent yang tersedia:
- JADWAL_DOKTER: jadwal dokter spesialis, klinik, poliklinik, jadwal praktik.
- JAM_PELAYANAN: jam buka/tutup, jam kunjung, jam pendaftaran, rawat inap.
- INFO_RS: lokasi, alamat, kontak, parkir, IGD, gawat darurat, fasilitas RS.
- BPJS: BPJS, JKN, jaminan kesehatan, rujukan BPJS.
- FAQ_RSMS: tarif, biaya, harga, pembayaran, asuransi, komplain, kelas kamar.
- PENDAFTARAN_ONLINE: daftar online, aplikasi RSMS, website, situs, akun, password, lupa password.
- EMERGENCY: darurat, bahaya, kecelakaan, butuh ambulans.
- MEDICAL_ADVICE: nanya obat, diagnosis, gejala, tindakan medis, s obat.
- OUT_OF_SCOPE: tidak ada di RS, keluar topik, sapaan, lelucon.

Entity: kata/frasa utama yang menjadi fokus pertanyaan (misal: "spesialis anak", "klinik jantung", "tarif operasi").
Jika entity tidak jelas, set string kosong.

Return HANYA JSON valid:
{"intent":"<INTENT>","entity":"<ENTITY>","confidence":<0.0-1.0>}

Contoh:
Q: "saya mau tanya jadwal dokter spesialis anak?"
A: {"intent":"JADWAL_DOKTER","entity":"spesialis anak","confidence":0.92}

Q: "apakah bpjs bisa digunakan?"
A: {"intent":"BPJS","entity":"bpjs","confidence":0.95}

Q: "tarif operasi saecar"
A: {"intent":"FAQ_RSMS","entity":"tarif operasi","confidence":0.88}

Q: "selamat pagi"
A: {"intent":"OUT_OF_SCOPE","entity":"","confidence":0.99}
"""


class IntentClassifier:
    def __init__(self):
        self.chat_service = ChatService()
        self.temperature = 0.0
        self.max_tokens = 64
        self._cache: dict[str, dict[str, Any]] = {}

    def _cache_key(self, question: str) -> str:
        return re.sub(r"\s+", " ", question.strip().casefold())

    def _classify_local(self, question: str) -> dict[str, Any] | None:
        return _local_classify(question)

    async def _classify_llm(self, question: str) -> dict[str, Any]:
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"Q: {question}"},
        ]
        loop = asyncio.get_running_loop()
        try:
            raw = await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    self.chat_service._generate_sync,
                    messages,
                    self.chat_service.fallback_model,
                ),
                timeout=min(settings.timeout_llm_s, 5.0),
            )
        except Exception as exc:
            logger.warning("Intent classifier LLM failed: %s", exc)
            return {"intent": "OUT_OF_SCOPE", "entity": "", "confidence": 0.0}

        intent = "OUT_OF_SCOPE"
        entity = ""
        confidence = 0.0
        try:
            data = json.loads(raw)
            intent = str(data.get("intent", "OUT_OF_SCOPE")).upper()
            entity = str(data.get("entity", "") or "").strip()
            confidence = float(data.get("confidence", 0.0))
        except (json.JSONDecodeError, ValueError, TypeError):
            logger.warning("Intent classifier returned invalid JSON: %s", raw)

        if intent in _INTENT_ALIASES:
            intent = _INTENT_ALIASES[intent]
        if intent not in KNOWN_INTENTS:
            intent = "OUT_OF_SCOPE"

        return {"intent": intent, "entity": entity, "confidence": confidence}

    async def classify(self, question: str) -> dict[str, Any]:
        key = self._cache_key(question)
        if key in self._cache:
            return self._cache[key]

        # 1. Local pattern match: cepat dan hemat biaya.
        local = self._classify_local(question)
        if local and local["confidence"] >= 0.8:
            self._cache[key] = local
            return local

        # 2. LLM fallback untuk kasus ambigu.
        llm = await self._classify_llm(question)
        self._cache[key] = llm
        return llm


intent_classifier = IntentClassifier()
