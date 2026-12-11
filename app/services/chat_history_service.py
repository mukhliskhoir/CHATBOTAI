"""Layanan analitik & riwayat chat DARA untuk portal admin.

Sumber data tunggal: `rag.chat_audit_logs` (hanya pertanyaan user — jawaban bot
belum tersimpan; riwayat percakapan penuh menyusul di fase 2 lewat
`rag.conversations` / `rag.messages`).

Prinsip desain (terukur di server ini, 3 Des 2026, 9.210 baris / 90 hari):

1. Ambil baris mentah SEKALI, olah di Python.
   Agregasi `SUM(CASE WHEN message_preview LIKE ...)` di SQL = 850-1000 ms,
   sedangkan fetch 90 hari = 98 ms + olah Python = 109 ms. Pola SQL-agregat
   DILARANG di modul ini.
2. `created_at` di DB adalah UTC (`DEFAULT sysutcdatetime()`), sedangkan
   operasional RS memakai WIB (UTC+7). Semua agregasi & filter tanggal
   dikonversi +7 jam secara eksplisit di sini, bukan di JS.
3. Tanpa tabel/kolom baru, tanpa library tambahan, tanpa menyentuh /api/chat.
"""
from __future__ import annotations

import csv
import io
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.repositories.database import db_connection

WIB = timezone(timedelta(hours=7))

# Status retrieval yang dianggap "bot tidak menjawab dengan baik".
FAIL_STATUSES = (
    "NO_CONTEXT",
    "NO_RELEVANT_CONTEXT",
    "TARIF_NOT_AVAILABLE",
    "TIMEOUT",
    "ERROR",
)

# Bucket topik. URUTAN PENTING: pola paling spesifik lebih dulu.
# "Jam Layanan/Besuk" diletakkan sebelum "Info Umum" agar kalimat seperti
# "jam besuk rawat inap" tidak tertangkap sebagai Info Umum.
TOPIC_BUCKETS: tuple[tuple[str, str], ...] = (
    ("Pendaftaran Online", r"daftar|registrasi|booking|reservasi"),
    ("Jadwal Dokter", r"jadwal|jadual|praktek|praktik"),
    ("Tarif/Biaya", r"tarif|biaya|harga|bayar|pembayaran"),
    ("Jam Layanan/Besuk", r"jam pelayanan|jam buka|jam besuk|jam kunjungan|jam operasional|jam (igd|rawat|poli|klinik)|igd|operasional|kunjungan|rawat jalan buka"),
    ("Rujukan/BPJS", r"rujukan|bpjs|jkn|rujukan balik"),
    ("Akun/Aplikasi", r"password|akun|verifikasi|otp|login|aplikasi|kode|sandi|registrasi akun"),
    ("Vaksin", r"vaksin|imunisasi|polio|meningitis"),
    ("Info Umum", r"lokasi|parkir|sejarah|visi|misi|alamat|tipe rumah sakit|profil"),
    ("Lain-lain", r".*"),
)
_COMPILED_BUCKETS = tuple((name, re.compile(pattern, re.I)) for name, pattern in TOPIC_BUCKETS)

NOISE_PATTERN = re.compile(
    r"^(halo+|hi+|hai|hello|tes|test|pagi|siang|sore|malam|assalam\w*|"
    r"selamat (pagi|siang|sore|malam)|terima kasih|makasih|thanks|oke|ok|sip|ya|yaa|y|"
    r"tanya dengan \w+|\?)$",
    re.I,
)
MASK_NAME_PATTERN = re.compile(
    r"(pasien atas nama|nama saya|saya bernama|nama pasien)\s+([A-Za-z][\w'’.-]*)",
    re.I,
)


def _wib(value: datetime) -> datetime:
    """UTC dari DB -> datetime WIB (naive, agar mudah dipakai di JS/CSV)."""
    if isinstance(value, datetime):
        return value + timedelta(hours=7)
    return datetime.fromisoformat(str(value)) + timedelta(hours=7)


def mask_pii(text: str | None) -> str:
    """Sembunyikan nama setelah 'Pasien atas nama'/'Nama saya' -> A****."""
    if not text:
        return ""

    def _mask(match: re.Match) -> str:
        label, name = match.group(1), match.group(2)
        return f"{label} {name[:1]}{'*' * max(len(name) - 1, 1)}"

    return MASK_NAME_PATTERN.sub(_mask, text)


def classify_topic(text: str | None) -> str:
    value = text or ""
    for name, pattern in _COMPILED_BUCKETS:
        if pattern.search(value):
            return name
    return "Lain-lain"


def is_noise(text: str | None) -> bool:
    if not text:
        return True
    return bool(NOISE_PATTERN.match(text.strip()))


def _is_failed(row: dict[str, Any]) -> bool:
    return row.get("response_status") != "SUCCESS" or (row.get("retrieval_status") or "") in FAIL_STATUSES


def _count_sessions(timestamps: list[datetime], gap_minutes: int = 30) -> int:
    """Estimasi sesi: baris berurutan berjarak > gap dianggap sesi baru.

    Tidak ada session_id di tabel audit, jadi ini heuristik — dilabeli
    "estimasi" di UI agar tidak dibaca sebagai angka pasti.
    """
    if not timestamps:
        return 0
    ordered = sorted(timestamps)
    sessions = 1
    previous = ordered[0]
    for current in ordered[1:]:
        if (current - previous).total_seconds() > gap_minutes * 60:
            sessions += 1
        previous = current
    return sessions


_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CACHE_TTL_S = 60.0
_CACHE_LOCK = threading.Lock()


def _fetch_rows(days: int) -> list[dict[str, Any]]:
    """Ambil audit log N hari terakhir (batas dihitung dalam WIB).

    Cache 60 detik: dashboard admin sering di-refresh, sementara data audit
    hanya bertambah beberapa baris/menit. Cache dipisah per jumlah hari.
    """
    key = f"chat-audit:{days}"
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and now - cached[0] < _CACHE_TTL_S:
            return cached[1]

    cutoff_date = date.today() - timedelta(days=max(days, 1))
    sql = """
        SELECT audit_id, created_at, client_ip_hash, message_preview,
               intent, retrieval_status, source_count, response_status, error_code
        FROM rag.chat_audit_logs
        WHERE DATEADD(hour, 7, created_at) >= ?
        ORDER BY audit_id DESC
    """
    with db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, cutoff_date)
        columns = [column[0] for column in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    with _CACHE_LOCK:
        _CACHE[key] = (now, rows)
    return rows


def invalidate_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _build_summary(rows: list[dict[str, Any]], days: int) -> dict[str, Any]:
    messages = len(rows)
    timestamps = [_wib(row["created_at"]) for row in rows]
    questions = [row for row in rows if (row.get("intent") or "") != "NICKNAME"]

    topics: Counter[str] = Counter()
    topic_failures: Counter[str] = Counter()
    for row in questions:
        topic = classify_topic(row.get("message_preview"))
        topics[topic] += 1
        if _is_failed(row):
            topic_failures[topic] += 1
    total_topic = sum(topics.values()) or 1

    daily: Counter[str] = Counter(ts.date().isoformat() for ts in timestamps)
    daily_failed: Counter[str] = Counter(
        _wib(row["created_at"]).date().isoformat() for row in rows if _is_failed(row)
    )
    hourly = [0] * 24
    hourly_failed = [0] * 24
    for row in rows:
        ts = _wib(row["created_at"])
        hourly[ts.hour] += 1
        if _is_failed(row):
            hourly_failed[ts.hour] += 1

    weekday = sum(count for day, count in daily.items() if date.fromisoformat(day).weekday() < 5)
    weekend = sum(count for day, count in daily.items() if date.fromisoformat(day).weekday() >= 5)

    repeat_pool = [
        (row.get("message_preview") or "").strip().lower()
        for row in rows
        if (row.get("intent") or "").startswith("KNOW") and (row.get("message_preview") or "").strip()
    ]
    repeat_counter = Counter(repeat_pool)

    sessions = _count_sessions(timestamps)

    return {
        "period_days": days,
        "generated_at": datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S"),
        "kpi": {
            "messages": messages,
            "messages_today": sum(1 for ts in timestamps if ts.date() == datetime.now(WIB).date()),
            "sessions": sessions,
            "messages_per_session": round(messages / sessions, 1) if sessions else 0,
            "unique_clients": len({row.get("client_ip_hash") for row in rows if row.get("client_ip_hash")}),
            "failed": sum(1 for row in rows if _is_failed(row)),
            "emergency": sum(1 for row in rows if row.get("intent") == "EMERGENCY"),
            "blocked": sum(1 for row in rows if row.get("intent") == "SENSITIVE_INPUT"),
            "unanswered": sum(1 for row in rows if (row.get("retrieval_status") or "") in FAIL_STATUSES),
            "repeat_rate": (
                round(100.0 * (1 - len(repeat_counter) / len(repeat_pool)), 1) if repeat_pool else 0.0
            ),
        },
        "daily": [
            {
                "date": day,
                "count": daily[day],
                "failed": daily_failed[day],
            }
            for day in sorted(daily)
        ],
        "daily_stats": {
            "avg": round(messages / len(daily), 1) if daily else 0.0,
            "peak": max(daily.items(), key=lambda item: item[1])[0] if daily else None,
            "peak_count": max(daily.values()) if daily else 0,
            "days": len(daily),
        },
        "hourly": hourly,
        "hourly_failed": hourly_failed,
        "busiest_hours": sorted(
            [{"hour": hour, "count": count} for hour, count in enumerate(hourly)],
            key=lambda item: item["count"],
            reverse=True,
        )[:3],
        "weekday": weekday,
        "weekend": weekend,
        "topics": [
            {
                "topic": topic,
                "count": count,
                "percent": round(100.0 * count / total_topic, 1),
                "failed": topic_failures[topic],
                "failed_percent": round(100.0 * topic_failures[topic] / count, 1) if count else 0.0,
            }
            for topic, count in topics.most_common()
        ],
        "top_questions": [
            {"question": question, "count": count}
            for question, count in repeat_counter.most_common(15)
            if not is_noise(question)
        ],
        "intents": [
            {"intent": intent, "count": count}
            for intent, count in Counter(row.get("intent") for row in rows).most_common()
        ],
    }


def summary(days: int = 7) -> dict[str, Any]:
    days = min(max(int(days), 1), 90)
    return _build_summary(_fetch_rows(days), days)


def unanswered_groups(days: int = 90, limit: int = 40, mask: bool = True) -> list[dict[str, Any]]:
    """Pertanyaan yang gagal/tanpa konteks, dikelompokkan per teks.

    Fase ini hanya MENAMPILKAN kelompok — belum ada aksi "buat dokumen".
    """
    days = min(max(int(days), 1), 90)
    groups: dict[str, dict[str, Any]] = {}
    for row in _fetch_rows(days):
        if not _is_failed(row):
            continue
        text = (row.get("message_preview") or "").strip()
        if len(text) < 6 or is_noise(text):
            continue
        key = text.lower()
        entry = groups.setdefault(
            key,
            {
                "question": mask_pii(text) if mask else text,
                "count": 0,
                "last_seen": None,
                "statuses": Counter(),
                "topic": classify_topic(text),
            },
        )
        entry["count"] += 1
        entry["statuses"][row.get("retrieval_status") or "-"] += 1
        seen = _wib(row["created_at"])
        if entry["last_seen"] is None or seen > entry["last_seen"]:
            entry["last_seen"] = seen

    ordered = sorted(groups.values(), key=lambda item: item["count"], reverse=True)[:limit]
    return [
        {
            "question": item["question"],
            "count": item["count"],
            "topic": item["topic"],
            "last_seen": item["last_seen"].strftime("%Y-%m-%d %H:%M"),
            "statuses": dict(item["statuses"]),
        }
        for item in ordered
    ]


def history(
    *,
    days: int = 7,
    limit: int = 50,
    cursor: int | None = None,
    keyword: str | None = None,
    intent: str | None = None,
    status: str | None = None,
    unique_only: bool = False,
    mask: bool = True,
) -> dict[str, Any]:
    """Riwayat pertanyaan dengan keyset pagination (audit_id menurun).

    Keyset (audit_id < cursor) dipilih karena stabil & 8-9 ms/halaman bahkan
    di halaman ke-200; OFFSET memburuk seiring kedalaman.
    """
    days = min(max(int(days), 1), 90)
    limit = min(max(int(limit), 1), 200)
    rows = _fetch_rows(days)

    def keep(row: dict[str, Any]) -> bool:
        if cursor is not None and row["audit_id"] >= cursor:
            return False
        if keyword and keyword.lower() not in (row.get("message_preview") or "").lower():
            return False
        if intent and (row.get("intent") or "") != intent:
            return False
        if status == "gagal" and not _is_failed(row):
            return False
        if status == "sukses" and _is_failed(row):
            return False
        if status == "darurat" and row.get("intent") != "EMERGENCY":
            return False
        if unique_only and is_noise(row.get("message_preview")):
            return False
        return True

    matched = [row for row in rows if keep(row)]
    total = len(matched)
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    last_id = None
    for row in matched:
        key = (row.get("message_preview") or "").strip().lower()
        if unique_only:
            if key in seen:
                continue
            seen.add(key)
        items.append(
            {
                "audit_id": row["audit_id"],
                "created_at_wib": _wib(row["created_at"]).strftime("%Y-%m-%d %H:%M:%S"),
                "question": mask_pii(row.get("message_preview")) if mask else (row.get("message_preview") or ""),
                "intent": row.get("intent"),
                "retrieval_status": row.get("retrieval_status"),
                "response_status": row.get("response_status"),
                "error_code": row.get("error_code"),
                "source_count": row.get("source_count") or 0,
                "topic": classify_topic(row.get("message_preview")),
                "client": (row.get("client_ip_hash") or "")[:8],
                "failed": _is_failed(row),
            }
        )
        last_id = row["audit_id"]
        if len(items) >= limit:
            break

    has_more = len(items) == limit and last_id is not None
    return {
        "items": items,
        "total_matched": total,
        "next_cursor": last_id if has_more else None,
        "period_days": days,
        "masked": mask,
    }


def export_csv(**kwargs: Any) -> bytes:
    """Export riwayat sesuai filter aktif (maks 5.000 baris agar ringan)."""
    kwargs.pop("limit", None)
    kwargs.setdefault("limit", 200)
    payload = history(**{**kwargs, "limit": 5000})
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["waktu_wib", "pertanyaan", "topik", "intent", "jalur_retrieval", "status_respons", "chunk", "client"]
    )
    for item in payload["items"]:
        writer.writerow(
            [
                item["created_at_wib"],
                item["question"],
                item["topic"],
                item["intent"] or "",
                item["retrieval_status"] or "",
                item["response_status"] or "",
                item["source_count"],
                item["client"],
            ]
        )
    return buffer.getvalue().encode("utf-8-sig")
