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

    if len(cleaned) < 3:
        return GuardrailResult(
            is_allowed=False,
            is_sensitive=False,
            safe_preview="",
            reason="Pertanyaan minimal terdiri dari 3 karakter.",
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

    return GuardrailResult(
        is_allowed=True,
        is_sensitive=False,
        safe_preview=redacted[:500],
    )
