import re
from dataclasses import dataclass

from app.core.config import settings


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    text: str
    token_count: int


def estimate_token_count(text: str) -> int:
    """
    Estimasi token sederhana untuk audit dan monitoring.

    Ini bukan tokenizer resmi Gemini. Nilainya cukup untuk metadata,
    sedangkan batas chunk pada Fase 4 menggunakan jumlah karakter.
    """
    return len(re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE))


def _find_split_position(text: str, target: int) -> int:
    """
    Cari batas chunk terbaik sebelum target:
    paragraf -> akhir kalimat -> spasi -> target keras.
    """
    if len(text) <= target:
        return len(text)

    candidates = [
        text.rfind("\n\n", 0, target),
        text.rfind(". ", 0, target),
        text.rfind("? ", 0, target),
        text.rfind("! ", 0, target),
        text.rfind("; ", 0, target),
        text.rfind(": ", 0, target),
        text.rfind(" ", 0, target),
    ]

    position = max(candidates)

    # Hindari chunk terlalu kecil bila pemisah ditemukan terlalu awal.
    minimum_acceptable = int(target * 0.55)
    if position < minimum_acceptable:
        return target

    if text[position:position + 2] == "\n\n":
        return position + 2

    if position < len(text) and text[position] in ".?!;:":
        return position + 1

    return position


def chunk_text(
    text: str,
    chunk_size_chars: int | None = None,
    overlap_chars: int | None = None,
) -> list[TextChunk]:
    """
    Pecah teks menjadi chunk dengan overlap.

    Default:
    - CHUNK_SIZE_CHARS=1600
    - CHUNK_OVERLAP_CHARS=250
    """
    chunk_size = chunk_size_chars or settings.chunk_size_chars
    overlap = overlap_chars if overlap_chars is not None else settings.chunk_overlap_chars

    if chunk_size < 200:
        raise ValueError("chunk_size_chars minimal 200.")
    if overlap < 0:
        raise ValueError("chunk_overlap_chars tidak boleh negatif.")
    if overlap >= chunk_size:
        raise ValueError("chunk_overlap_chars harus lebih kecil dari chunk_size_chars.")

    source = text.strip()
    if not source:
        raise ValueError("Tidak dapat melakukan chunking pada teks kosong.")

    result: list[TextChunk] = []
    start = 0
    source_length = len(source)

    while start < source_length:
        remaining = source[start:]

        if len(remaining) <= chunk_size:
            end = source_length
        else:
            split_relative = _find_split_position(remaining, chunk_size)
            end = start + split_relative

        chunk_value = source[start:end].strip()

        if chunk_value:
            result.append(
                TextChunk(
                    chunk_index=len(result),
                    text=chunk_value,
                    token_count=estimate_token_count(chunk_value),
                )
            )

        if end >= source_length:
            break

        next_start = end - overlap

        # Pastikan proses selalu bergerak maju.
        if next_start <= start:
            next_start = end

        # Hindari awalan spasi/newline.
        while next_start < source_length and source[next_start].isspace():
            next_start += 1

        # Jika overlap mendarat di tengah kata (karakter sebelumnya bukan
        # spasi/newline), mundur ke awal kata tersebut agar chunk berikutnya
        # tidak dimulai dari potongan kata (mis. "wa Tengah" alih-alih "Jawa Tengah").
        if 0 < next_start < source_length and not source[next_start - 1].isspace():
            word_start = next_start
            while word_start > start and not source[word_start - 1].isspace():
                word_start -= 1
            if word_start > start:
                next_start = word_start

        start = next_start

    if not result:
        raise ValueError("Chunking tidak menghasilkan chunk.")

    return result
