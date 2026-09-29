"""Rangkaian template respons hybrid untuk setiap topik KB.

Setiap fungsi menerima satu chunk (atau data terstruktur) lalu menghasilkan
teks yang siap dikirim ke pengguna — tanpa memanggil LLM.

Sumber data utama:
  - jadwal: website_sync_service (parse terstruktur per klinik/dokter)
  - faq: faq_import_service (satu baris Excel = satu chunk)
  - generic: dokumen teks PDF/teks admin (chunk_text dari DB)
"""

import re

EMERGENCY_TAIL = (
    "Untuk kondisi darurat, jangan tunda dan segera datang "
    "ke Instalasi Gawat Darurat (IGD) RSUD Prof. Dr. Margono Soekarjo."
)


# --------------------------------------------------------------------------- #
#  formatter utilitas
# --------------------------------------------------------------------------- #

def _bullet(name: str, days: list[str] | str) -> str:
    if isinstance(days, list):
        d = ", ".join(days) if days else "Jadwal tidak tersedia"
    else:
        d = str(days) if days else "Jadwal tidak tersedia"
    return f"• {name} — {d}"


def _format_jadwal_from_chunk(chunk_text: str) -> str:
    """Ambil nama klinik + daftar dokter dari chunk terstruktur."""
    lines = [ln.strip() for ln in chunk_text.strip().splitlines() if ln.strip()]
    if not lines:
        return chunk_text
    header = lines[0]
    bullets = []
    for ln in lines[1:]:
        if ln.startswith("-"):
            # pola "- dr. X: Senin, Selasa, ..."
            parts = ln.lstrip("- ").split(":", 1)
            name = parts[0].strip()
            days_raw = parts[1].strip() if len(parts) > 1 else ""
            days = [d.strip() for d in days_raw.split(",") if d.strip()]
            bullets.append(_bullet(name, days))
        else:
            bullets.append(ln)
    return header + "\n\n" + "\n".join(bullets)


# --------------------------------------------------------------------------- #
#  topik → template
# --------------------------------------------------------------------------- #

SCHEDULE_CONFIRM_TAIL = (
    "Jadwal dapat berubah sewaktu-waktu; silakan konfirmasi kembali "
    "ke bagian pendaftaran RSUD Prof. Dr. Margono Soekarjo."
)


def jadwal_klinik(chunk_text: str) -> str:
    formatted = _format_jadwal_from_chunk(chunk_text)
    return f"Berikut jadwal kliniknya:\n\n{formatted}\n\n{SCHEDULE_CONFIRM_TAIL}"


def jadwal_dokter(chunk_text: str, nama_dokter: str = "") -> str:
    """Satu dokter dari satu klinik/unit."""
    formatted = _format_jadwal_from_chunk(chunk_text)
    return f"Berikut jadwal praktik dokter yang Anda cari:\n\n{formatted}\n\n{SCHEDULE_CONFIRM_TAIL}"


def jam_pelayanan(chunk_text: str) -> str:
    """Ambil hanya blok rawat jalan, tanpa blok IGD atau penutup pendaftaran."""
    text = chunk_text.strip()
    marker = re.search(r"(?im)^[ \t]*Jam Operasional Rawat Jalan[ \t]*:[ \t]*$", text)
    if marker:
        lines = text[marker.start():].splitlines()
        focused = [lines[0].strip()]
        for line in lines[1:]:
            stripped = line.strip()
            if not stripped:
                break
            if re.match(r"^(?:[*•-]\s*)?(?:Senin|Selasa|Rabu|Kamis|Jumat|Sabtu|Minggu)\b", stripped, re.I):
                focused.append(stripped)
            else:
                break
        text = "\n".join(focused)
    return "Berikut informasi jam pelayanan rawat jalan:\n\n" + _normalize_hour_bullets(text)


def jam_kunjung(chunk_text: str) -> str:
    return "Berikut informasi jam kunjung pasien rawat inap:\n\n" + _normalize_hour_bullets(chunk_text)


def jam_pendaftaran(chunk_text: str) -> str:
    return "Berikut informasi jam loket pendaftaran:\n\n" + _normalize_hour_bullets(chunk_text)


def igd(chunk_text: str) -> str:
    return "Berikut informasi jam layanan IGD:\n\n" + _normalize_hour_bullets(chunk_text)


def _normalize_hour_bullets(chunk_text: str) -> str:
    """Rapikan marker daftar tanpa mengubah fakta/jam dari KB."""
    return re.sub(r"(?m)^\s*\*\s+", "• ", chunk_text.strip())


def lokasi(chunk_text: str) -> str:
    """Tampilkan blok lokasi dan kontak resmi dalam format yang mudah dibaca."""
    text = chunk_text.strip()
    marker = re.search(r"(?im)^\s*Kedudukan Rumah Sakit\s*$", text)
    if marker:
        prefix = text[:marker.start()]
        if re.search(r"(?im)^\s*Profil\s*$", prefix):
            text = text[marker.end():].strip()
        else:
            after = text[marker.end():]
            text = (text[marker.start():marker.end()] + "\n" + after).strip()
            text = re.sub(r"(?im)^\s*Kedudukan Rumah Sakit\s*\n?", "", text, count=1).strip()
    # Nama rumah sakit sudah tercantum di header formatter; buang baris nama
    # yang identik di awal blok agar tidak redundan.
    text = re.sub(r"(?im)^\s*RSUD Prof\. Dr\. Margono Soekarjo\s*\n?", "", text, count=1).strip()
    blocks = re.split(r"\n\s*(?=(?:Unit Paviliun|Saran untuk perbaikan layanan)\b)", text)
    if not blocks:
        return text
    lines = ["Informasi lokasi dan kontak RSUD Prof. Dr. Margono Soekarjo:", "", "Pusat", blocks[0].strip()]
    for block in blocks[1:]:
        block = block.strip()
        if block.startswith("Unit Paviliun"):
            lines.extend(["", "Unit Paviliun Abiyasa dan Pusat Geriatri", block.removeprefix("Unit Paviliun Abiyasa dan Pusat Geriatri").strip()])
        elif block.startswith("Saran untuk perbaikan layanan"):
            lines.extend(["", "Kontak saran perbaikan layanan", block.removeprefix("Saran untuk perbaikan layanan").strip()])
    return "\n".join(lines)


def bpjs(chunk_text: str) -> str:
    """Rapikan informasi BPJS tanpa menambahkan ketentuan di luar KB."""
    url = re.search(r"https?://\S+", chunk_text)
    if url:
        return "Informasi BPJS Kesehatan dapat dilihat melalui tautan resmi berikut:\n" + url.group(0)
    return "Informasi BPJS Kesehatan:\n" + chunk_text.strip()


def parkir(chunk_text: str) -> str:
    """Pecah informasi parkir yang naratif menjadi poin yang mudah dipindai."""
    sentences = [s.strip() for s in re.split(r"(?<=\.)\s+", chunk_text.strip()) if s.strip()]
    return "Informasi parkir pengunjung:\n\n" + "\n".join(f"• {sentence}" for sentence in sentences)


FAQ_HEADINGS = {
    "PENDAFTARAN RAWAT JALAN": "Informasi pendaftaran rawat jalan:",
    "PENDAFTARAN ONLINE": "Informasi pendaftaran online:",
    "JADWAL DOKTER": "Informasi jadwal dokter:",
    "PELAYANAN RAWAT JALAN": "Informasi pelayanan rawat jalan:",
    "TARIF PELAYANAN": "Informasi tarif pelayanan:",
    "PELAYANAN RAWAT INAP": "Informasi pelayanan rawat inap:",
    "JAM KUNJUNG PASIEN": "Informasi kunjungan pasien:",
    "INSTALASI GAWAT DARURAT (IGD)": "Informasi layanan IGD:",
    "METODE PEMBAYARAN": "Informasi pembayaran:",
    "ASURANSI/ KERJA SAMA": "Informasi asuransi dan kerja sama:",
    "LAYANAN PENGADUAN": "Informasi layanan pengaduan:",
}

# Penutup singkat khusus per topik; tidak menambah fakta baru, hanya
# mengarahkan konfirmasi ke kanal yang tepat untuk topik tersebut.
FAQ_TAILS = {
    "TARIF PELAYANAN": "Tarif dapat berubah; silakan konfirmasi nominal terbaru ke bagian pendaftaran.",
    "INSTALASI GAWAT DARURAT (IGD)": EMERGENCY_TAIL,
    "LAYANAN PENGADUAN": "Untuk menyampaikan pengaduan, silakan gunakan kanal resmi RSMS yang tersedia atau hubungi layanan informasi rumah sakit.",
    "JADWAL DOKTER": SCHEDULE_CONFIRM_TAIL,
}


def _format_tarif_answer(answer: str) -> str:
    """Susun tarif kamar per kelas tanpa mengubah fakta dari FAQ."""
    first_class = re.search(r"\s+(?=Kelas III\s+—)", answer)
    if not first_class:
        return answer

    intro = answer[:first_class.start()].strip()
    # Importer FAQ menormalkan whitespace, termasuk newline URL. Pulihkan
    # daftar tautan tarif pada tampilan tanpa mengubah isi faktualnya.
    if "tautan berikut ini:" in intro:
        lead, links = intro.split("tautan berikut ini:", 1)
        urls = re.findall(r"https://[^\s]+", links)
        if urls:
            intro = f"{lead}tautan berikut ini:\n" + "\n".join(urls)
    details = answer[first_class.end():].strip()
    blocks = re.split(r"\s+(?=(?:Kelas (?:III|II|I|VIP|VVIP A|VVIP B)|ICU/ICCU)\s+—)", details)
    formatted = []
    for block in blocks:
        block = block.strip()
        match = re.match(
            r"^(Kelas (?:III|II|I|VIP|VVIP A|VVIP B)|ICU/ICCU)\s+—\s+"
            r"(?:(Tarif Rp[\d.]+)\.\s+)?Fasilitas:\s*(.*)$",
            block,
        )
        if not match:
            formatted.append(block)
            continue
        room_class, rate, facilities = match.groups()
        lines = [room_class]
        if rate:
            lines.append(rate.replace("Tarif ", "Tarif: "))
        lines.append(f"Fasilitas: {facilities}")
        formatted.append("\n".join(lines))
    return f"{intro}\n\n" + "\n\n".join(formatted)


def faq_fallback(chunk_text: str, topic: str = "") -> str:
    """Tampilkan hanya isi Jawaban FAQ; label metadata tidak ditampilkan."""
    marker = re.search(r"(?im)^[ \t]*Jawaban[ \t]*:", chunk_text)
    if marker:
        answer = chunk_text[marker.end():].strip()
        if answer:
            topic_key = str(topic).strip().upper()
            if topic_key == "TARIF PELAYANAN":
                answer = _format_tarif_answer(answer)
            heading = FAQ_HEADINGS.get(topic_key)
            tail = FAQ_TAILS.get(topic_key)
            body = f"{heading}\n\n{answer}" if heading else answer
            return f"{body}\n\n{tail}" if tail else body
    return chunk_text.strip()


_TARIF_FIELD_LABELS = [
    ("rata-rata total iur naik kelas", "Rata-rata iur (tambahan bayar)"),
    ("rata-rata biaya rs", "Rata-rata biaya RS"),
    ("rata-rata biaya cbg", "Rata-rata biaya CBG INA-CBGs"),
    ("rata-rata los", "Rata-rata lama perawatan"),
    ("jumlah pasien", "Basis data"),
]


def tarif_naik_kelas(chunk_text: str) -> str:
    """Format satu kartu rute naik kelas jadi jawaban ringkas per-field."""
    fields = {}
    for line in chunk_text.splitlines():
        m = re.match(r"^\s*([^:]+):\s*(.+)$", line)
        if m:
            fields[m.group(1).strip().lower()] = m.group(2).strip()
    route = fields.get("rute", "").replace("KELAS ", "")
    combos = fields.get("kombinasi diagnosis", "")
    lines = [f"Estimasi biaya naik kelas {route} di RSUD Margono:"]
    for key, label in _TARIF_FIELD_LABELS:
        val = fields.get(key)
        if not val:
            continue
        if key == "jumlah pasien":
            val = f"{val} pasien ({combos} kombinasi diagnosis)" if combos else f"{val} pasien"
        lines.append(f"• {label}: {val}")
    lines.append("\nCatatan: rata-rata tertimbang data April-Juni 2026. ESTIMASI - BUKAN TAGIHAN FINAL; biaya pasti tergantung penyakit/diagnosis dan tindakan.")
    return "\n".join(lines)


def tarif_naik_kelas_list(rute: list[str]) -> str:
    lines = ["Estimasi iur rata-rata naik kelas di RSUD Margono (data April-Juni 2026):"]
    lines += [f"• {r}" for r in rute]
    lines.append("\nSebutkan rutenya (mis. naik kelas II ke VIP B) untuk detail biaya RS, CBG, iur, dan lama perawatan. ESTIMASI - BUKAN TAGIHAN FINAL.")
    return "\n".join(lines)


def generic_answer(chunk_text: str) -> str:
    # Preserve narrative fragments verbatim; do not invent or truncate summaries.
    return chunk_text.strip()


def not_found() -> str:
    return (
        "Maaf, saya belum menemukan informasi mengenai hal tersebut "
        "di Knowledge Base kami.\n\n"
        "Silakan hubungi bagian pendaftaran atau layanan informasi "
        "RSUD Prof. Dr. Margono Soekarjo untuk bantuan lebih lanjut."
    )
