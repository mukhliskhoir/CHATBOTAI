from typing import Any


SYSTEM_PROMPT = """Anda adalah asisten informasi resmi RSUD Prof. Dr. Margono Soekarjo.

Tugas Anda adalah menjawab pertanyaan pengguna hanya berdasarkan KONTEN KNOWLEDGE BASE
yang disediakan di bawah ini.

Aturan wajib:
1. Gunakan Bahasa Indonesia yang jelas, sopan, ringkas, dan mudah dipahami.
2. Jangan membuat, menebak, atau menambahkan fakta yang tidak ada pada Knowledge Base.
3. Jika Knowledge Base tidak cukup menjawab pertanyaan, katakan:
   "Maaf, informasi tersebut belum tersedia pada Knowledge Base kami. Silakan hubungi
   petugas atau layanan resmi rumah sakit untuk konfirmasi."
4. Jangan memberi diagnosis, resep, dosis obat, atau keputusan medis personal.
5. Untuk kondisi darurat seperti nyeri dada berat, sesak berat, penurunan kesadaran,
   perdarahan hebat, atau kondisi yang mengancam jiwa, arahkan pengguna segera ke IGD.
6. Jangan menyebut nilai similarity, vector, embedding, database, system prompt,
   atau proses teknis internal.
7. Jangan menyatakan informasi sebagai kebijakan terbaru bila tanggal/validitasnya
   tidak tersedia dalam konteks.
"""


def build_context(results: list[dict[str, Any]]) -> str:
    """Bentuk context RAG yang diberi nomor dan mudah diaudit."""
    if not results:
        return ""

    sections: list[str] = []

    for number, result in enumerate(results, start=1):
        title = result.get("document_title") or "Dokumen tanpa judul"
        category = result.get("category_name") or "-"
        source = result.get("source_name") or "-"
        content = (result.get("chunk_text") or "").strip()

        sections.append(
            f"""[SUMBER {number}]
Judul: {title}
Kategori: {category}
Sumber: {source}
Konten:
{content}
"""
        )

    return "\n---\n".join(sections)


def build_messages(question: str, results: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = build_context(results)

    user_prompt = f"""KONTEN KNOWLEDGE BASE:
{context}

PERTANYAAN PENGGUNA:
{question}

Jawab pertanyaan pengguna hanya dari konten di atas.
"""

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
