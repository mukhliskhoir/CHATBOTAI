import html as html_lib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen

BASE_URL = "https://rsmargono.go.id/daftardokterspesialis/"
STARTS = [0, 5, 10, 15, 20, 25, 30, 35, 40]
DAYS = {"Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"}


def clean_html_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = html_lib.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def parse_page(page_html: str, url: str) -> list[dict]:
    start = page_html.find('<div id="listdr">')
    if start < 0:
        raise ValueError(f"Kontainer listdr tidak ditemukan: {url}")
    # Berita dan arsip berada di luar daftar dokter; hanya parse area listdr.
    segment = page_html[start:]
    markers = list(re.finditer(
        r'<p\s+class="klinik-badge-medico"[^>]*>(.*?)</p>|'
        r'<b\s+class="dokter-name-text"[^>]*>(.*?)</b>',
        segment,
        flags=re.I | re.S,
    ))
    clinics: list[dict] = []
    current: dict | None = None
    for index, match in enumerate(markers):
        if match.group(1) is not None:
            clinic_name = clean_html_text(match.group(1))
            current = {"clinic": clinic_name, "doctors": [], "source_url": url}
            clinics.append(current)
            continue
        if current is None:
            continue
        doctor = clean_html_text(match.group(2))
        end = markers[index + 1].start() if index + 1 < len(markers) else min(len(segment), match.end() + 2500)
        block = segment[match.end():end]
        schedule_match = re.search(
            r'<div\s+class="jadwal-horizontal-medico"[^>]*>(.*?)</div>',
            block,
            flags=re.I | re.S,
        )
        days = []
        if schedule_match:
            days = [clean_html_text(x) for x in re.findall(r"<span[^>]*>(.*?)</span>", schedule_match.group(1), flags=re.I | re.S)]
            days = [d for d in days if d in DAYS]
        current["doctors"].append({"name": doctor, "days": days})
    return [c for c in clinics if c["doctors"]]


def main() -> None:
    all_clinics: list[dict] = []
    page_stats = []
    for start in STARTS:
        url = BASE_URL if start == 0 else f"{BASE_URL}?start={start}"
        req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; RSMSBot/1.0)"})
        with urlopen(req, timeout=40) as response:
            page_html = response.read().decode("utf-8", errors="replace")
        clinics = parse_page(page_html, url)
        doctors = sum(len(c["doctors"]) for c in clinics)
        empty = sum(1 for c in clinics for d in c["doctors"] if not d["days"])
        page_stats.append({"start": start, "url": url, "clinics": len(clinics), "doctors": doctors, "doctors_without_days": empty})
        all_clinics.extend(clinics)

    # Deduplikasi record identik tanpa menggabungkan klinik/unit yang berbeda.
    deduped = []
    seen = set()
    for clinic in all_clinics:
        doctors = []
        for doctor in clinic["doctors"]:
            key = (clinic["clinic"].casefold(), doctor["name"].casefold(), tuple(doctor["days"]))
            if key in seen:
                continue
            seen.add(key)
            doctors.append(doctor)
        if doctors:
            deduped.append({**clinic, "doctors": doctors})

    output = {
        "pages": page_stats,
        "summary": {
            "page_count": len(page_stats),
            "clinic_sections": len(deduped),
            "doctor_schedule_records": sum(len(c["doctors"]) for c in deduped),
            "unique_doctor_names": len({d["name"].casefold() for c in deduped for d in c["doctors"]}),
            "records_without_days": sum(1 for c in deduped for d in c["doctors"] if not d["days"]),
        },
        "clinics": deduped,
    }
    out = Path("doctor_schedule_preview.json")
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output["summary"], ensure_ascii=False))
    for page in page_stats:
        print(f"start={page['start']:>2}: clinics={page['clinics']:>2}, doctors={page['doctors']:>2}, tanpa_hari={page['doctors_without_days']:>2}")
    print("CLINIC_NAMES")
    for clinic in deduped:
        print(f"{clinic['clinic']} | {len(clinic['doctors'])}")
    print(f"OUTPUT={out.resolve()}")


if __name__ == "__main__":
    main()
