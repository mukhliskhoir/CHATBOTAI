import re
import unicodedata


def normalize_text(text: str) -> str:
    """
    Normalisasi ringan untuk teks Knowledge Base.

    Tidak mengubah makna substantif:
    - normalisasi Unicode;
    - menyamakan line ending;
    - menghapus karakter kontrol;
    - mengurangi spasi berlebih;
    - mempertahankan pemisah paragraf.
    """
    if not text or not text.strip():
        raise ValueError("Teks dokumen kosong.")

    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ")  # non-breaking space

    # Hapus karakter kontrol, kecuali newline dan tab.
    normalized = "".join(
        char
        for char in normalized
        if char in ("\n", "\t") or ord(char) >= 32
    )

    # Spasi/tab berlebih dalam satu baris.
    normalized = re.sub(r"[ \t]+", " ", normalized)

    # Maksimum dua newline agar struktur paragraf tetap ada.
    normalized = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", normalized)

    normalized = normalized.strip()

    if len(normalized) < 10:
        raise ValueError("Teks dokumen terlalu pendek setelah normalisasi.")

    return normalized
