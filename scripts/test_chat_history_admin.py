"""Uji end-to-end menu Riwayat Chat pada instance uji (port 8010).

Kredensial admin dibaca dari .env dan TIDAK pernah dicetak. Jalankan:
    .venv\\Scripts\\python.exe scripts\\test_chat_history_admin.py
"""
from __future__ import annotations

import sys
import re
import time
from pathlib import Path

import json
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010"
ROOT = Path(__file__).resolve().parent.parent


class Client:
    """Klien HTTP minimal berbasis stdlib (venv tidak punya requests/httpx)."""

    def __init__(self) -> None:
        import http.cookiejar

        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _request(self, url: str, data: dict | None = None, timeout: int = 60):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        request = urllib.request.Request(url, data=body)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return Response(response.status, response.read().decode("utf-8", "replace"),
                                dict(response.headers))
        except urllib.error.HTTPError as exc:
            return Response(exc.code, exc.read().decode("utf-8", "replace"), dict(exc.headers))

    def get(self, url: str, timeout: int = 60):
        return self._request(url, timeout=timeout)

    def post(self, url: str, data: dict | None = None, timeout: int = 60):
        return self._request(url, data=data or {}, timeout=timeout)


class Response:
    def __init__(self, status_code: int, text: str, headers: dict):
        self.status_code = status_code
        self.text = text
        self.headers = headers

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self):
        return json.loads(self.text) if self.text else {}


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def session_get_safe(url: str, client):
    response = client.get(url, timeout=90)
    return response.json() if response.ok else {}


def check(label: str, condition: bool, detail: str = "") -> bool:
    print(f"[{'OK ' if condition else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    return condition


def main() -> int:
    env = load_env()
    user = env.get("ADMIN_USERNAME", "")
    password = env.get("ADMIN_PASSWORD", "")
    client = Client()

    # 1. Tanpa login -> 401 (gerbang auth aktif)
    results = []
    for path in ("summary", "history", "unanswered", "export", "intents"):
        response = client.get(f"{BASE}/api/admin/chat/{path}", timeout=20)
        results.append(check(f"tanpa login {path} -> 401", response.status_code == 401, str(response.status_code)))

    # 2. Login admin
    page = client.get(f"{BASE}/admin/login", timeout=20)
    login = client.post(
        f"{BASE}/admin/login",
        data={"username": user, "password": password},
        timeout=20,
    )
    # urllib otomatis mengikuti redirect 303 -> /admin, jadi sukses dilihat dari
    # cookie sesi admin yang terpasang dan halaman admin yang benar-benar termuat.
    has_session_cookie = any(cookie.name == "session" for cookie in client.jar)
    results.append(check("login admin memasang cookie sesi", has_session_cookie and login.status_code == 200,
                         f"cookie={has_session_cookie} status={login.status_code}"))

    admin_page = client.get(f"{BASE}/admin", timeout=20)
    html = admin_page.text
    results.append(check("halaman admin termuat", admin_page.status_code == 200, str(admin_page.status_code)))
    results.append(check("nav 'Riwayat Chat' ada", 'data-view="chat"' in html))
    results.append(check("section view-chat ada", 'id="view-chat"' in html))
    results.append(check("cache-buster admin.js baru", bool(re.search(r"admin\.js\?v=\d{8}-\d+", html))))

    # 3. Ringkasan
    started = time.perf_counter()
    summary = client.get(f"{BASE}/api/admin/chat/summary?days=7", timeout=60)
    elapsed_ms = (time.perf_counter() - started) * 1000
    data = summary.json() if summary.ok else {}
    results.append(check("summary 200", summary.status_code == 200, str(summary.status_code)))
    results.append(check("summary < 3000 ms", elapsed_ms < 3000, f"{elapsed_ms:.0f} ms"))
    kpi = data.get("kpi", {})
    results.append(check("KPI terisi", bool(kpi.get("messages")), str(kpi.get("messages"))))
    results.append(check("tren harian ada", len(data.get("daily", [])) > 0, f"{len(data.get('daily', []))} titik"))
    results.append(check("jam 24 slot", len(data.get("hourly", [])) == 24))
    results.append(check("topik terisi", len(data.get("topics", [])) > 0))
    results.append(check("intent dropdown terisi", len(data.get("intents", [])) > 0))

    # 4. Riwayat + pagination
    page1 = client.get(f"{BASE}/api/admin/chat/history?days=7&limit=5", timeout=60).json()
    items1 = page1.get("items", [])
    results.append(check("history 5 baris", len(items1) == 5, f"{len(items1)}"))
    results.append(check("waktu WIB (bukan UTC)", items1 and items1[0]["created_at_wib"].startswith("2026-12-0")))
    # Data live terus bertambah, jadi jangan bergantung pada baris terbaru:
    # cari baris berisi nama di 50 baris pertama, lalu bandingkan mask on/off.
    masked = session_get_safe(f"{BASE}/api/admin/chat/history?days=90&limit=50&mask=true", client)
    unmasked = session_get_safe(f"{BASE}/api/admin/chat/history?days=90&limit=50&mask=false", client)
    has_star = any("****" in item["question"] for item in masked.get("items", []))
    results.append(check("nama disamarkan default", has_star))
    same_ids = [i["audit_id"] for i in masked.get("items", [])] == [i["audit_id"] for i in unmasked.get("items", [])]
    changed = any(m["question"] != u["question"]
                  for m, u in zip(masked.get("items", []), unmasked.get("items", [])))
    results.append(check("mask toggle mengubah teks PII", same_ids and changed))

    page2 = client.get(f"{BASE}/api/admin/chat/history?days=7&limit=5&cursor={page1.get('next_cursor')}", timeout=60).json()
    ids2 = [item["audit_id"] for item in page2.get("items", [])]
    results.append(check("keyset page 2 < page 1", bool(ids2) and ids2[0] < items1[-1]["audit_id"],
                         f"{ids2[:1]} < {items1[-1]['audit_id']}"))

    raw = client.get(f"{BASE}/api/admin/chat/history?days=7&limit=1&mask=false", timeout=60).json()
    results.append(check("mask=false tidak menyamarkan",
                         not raw.get("items") or "****" not in raw["items"][0]["question"]))

    for label, query in (
        ("filter status=gagal", "days=7&status=gagal&limit=5"),
        ("filter intent=EMERGENCY", "days=7&intent=EMERGENCY&limit=5"),
        ("filter keyword=jadwal", "days=7&keyword=jadwal&limit=5"),
        ("filter unik saja", "days=7&unique_only=true&limit=5"),
        ("periode 90 hari", "days=90&limit=5"),
    ):
        response = client.get(f"{BASE}/api/admin/chat/history?{query}", timeout=90)
        results.append(check(label + " -> 200", response.status_code == 200, str(response.status_code)))

    # 5. Pertanyaan gagal + CSV
    unanswered = client.get(f"{BASE}/api/admin/chat/unanswered?days=90&limit=10", timeout=90)
    rows = unanswered.json() if unanswered.ok else []
    results.append(check("unanswered 200", unanswered.status_code == 200, str(unanswered.status_code)))
    results.append(check("unanswered terkelompok", bool(rows) and "count" in rows[0], str(len(rows))))

    export = client.get(f"{BASE}/api/admin/chat/export?days=7", timeout=90)
    results.append(check("export CSV 200", export.status_code == 200, str(export.status_code)))
    # CSV UTF-8 BOM (dibuka mulus di Excel) -> buang BOM sebelum cek header.
    results.append(check("CSV diawali header",
                         export.text.lstrip("﻿").splitlines()[0].startswith("waktu_wib,pertanyaan")))
    results.append(check("CSV memuat data", len(export.text.splitlines()) > 1, f"{len(export.text.splitlines())} baris"))

    # 6. Regresi: halaman chat publik & health tidak terganggu
    public_chat = client.get(f"{BASE}/", timeout=20)
    health = client.get(f"{BASE}/health", timeout=30)
    results.append(check("halaman chat publik tetap 200", public_chat.status_code == 200, str(public_chat.status_code)))
    results.append(check("/health tetap 200", health.status_code == 200, str(health.status_code)))
    results.append(check("admin.js terkirim", client.get(f"{BASE}/static/js/admin.js", timeout=20).status_code == 200))

    passed, total = sum(results), len(results)
    print(f"\nHASIL: {passed}/{total} uji lolos")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
