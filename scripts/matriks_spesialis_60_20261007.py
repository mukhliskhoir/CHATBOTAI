# Matriks PR#5: ±60+ pertanyaan sub-spesialis terhadap pipeline lokal DARA.
# Memanggil answer_question_hybrid LANGSUNG (tanpa HTTP): tidak kena rate-limit,
# tidak menyentuh gateway (llm_available dimatikan) -> yang diuji murni layer
# deterministik/keyword yang memang menjawab jadwal dokter.
import asyncio
import os
import re
import sys

sys.path.insert(0, ".")
import pyodbc
from dotenv import load_dotenv

load_dotenv(".env")

import app.services.hybrid_router as hr

hr.llm_available = lambda: False


def clinic_headers():
    conn = pyodbc.connect(
        f"DRIVER={{{os.getenv('DB_DRIVER')}}};SERVER={os.getenv('DB_SERVER')};"
        f"DATABASE={os.getenv('DB_DATABASE')};UID={os.getenv('DB_USER')};"
        f"PWD={os.getenv('DB_PASSWORD')};TrustServerCertificate=yes", timeout=15)
    cur = conn.cursor()
    texts = [r[0] for r in cur.execute(
        "SELECT chunk_text FROM rag.kb_chunks WHERE document_id IN (15,22) AND is_active=1 ORDER BY document_id, chunk_index").fetchall()]
    conn.close()
    headers = []
    seen = set()
    for t in texts:
        for m in re.finditer(r"(?m)^Klinik[^\r\n]*", t):
            h = m.group(0).strip()
            clinic = h.split(" - ")[0].strip()
            if clinic not in seen:
                seen.add(clinic)
                headers.append((clinic, h))
    return headers


def clinic_query_terms(clinic: str) -> list[str]:
    """Kata kunci pencarian utk satu klinik (tanpa stopword umum)."""
    stop = {"klinik", "rsud", "prof", "dr", "margono", "soekarjo", "dan"}
    toks = [w for w in re.findall(r"[a-z0-9]+", clinic.casefold()) if w not in stop and len(w) > 1]
    return toks


def expected_headers(clinic: str) -> list[str]:
    return [clinic]


async def run_case(question: str, must_clinic: str) -> dict:
    try:
        res = await hr.answer_question_hybrid(question, _fallback)
    except Exception as exc:
        res = {"answer": f"EXC {exc}", "retrieval_status": "EXC", "sources": []}
    a = res.get("answer", "")
    clinics_found = sorted({ln.split(" - ")[0].strip()
                            for ln in a.splitlines() if ln.startswith("Klinik")})
    ok = (must_clinic.upper() in a.upper() and "senang berkenalan" not in a.lower())
    if clinics_found:
        bad = [c for c in clinics_found if not _related(c, must_clinic)]
        if bad:
            ok = False
    return {"q": question, "expect": must_clinic, "got": clinics_found,
            "status": res.get("retrieval_status"), "ok": ok, "ans": a[:90]}


def _related(found: str, expect: str) -> bool:
    """'Klinik Paru Dan Medik Kritis' terkait utk expect 'Klinik Paru'."""
    f = found.casefold()
    e = expect.casefold()
    if e in f or f in e:
        return True
    ft = set(re.findall(r"[a-z0-9]+", f)) - {"klinik"}
    et = set(re.findall(r"[a-z0-9]+", e)) - {"klinik"}
    return bool(et) and et <= ft


async def _fallback(question):
    return {"answer": "FALLBACK-LLM", "sources": [], "intent": "KNOWLEDGE_BASE",
            "retrieval_status": "LLM_FALLBACK"}


def build_cases(headers):
    cases = []
    variants = [
        "jadwal dokter {t}",
        "poli {t}",
        "klinik {t}",
    ]
    for clinic, header in headers:
        toks = clinic_query_terms(clinic)
        if not toks:
            continue
        term = " ".join(toks)
        v = variants[hash(clinic) % len(variants)]
        cases.append((v.format(t=term), clinic))
        # varian kedua utk klinik penting (multi-word: pakai kata terakhir yg khas)
    return cases


async def main():
    headers = clinic_headers()
    print(f"klinik unik di KB: {len(headers)}")
    cases = build_cases(headers)
    print(f"kasus matriks: {len(cases)}\n")
    fails = []
    for q, exp in cases:
        r = await run_case(q, exp)
        mark = "V" if r["ok"] else "X"
        if not r["ok"]:
            fails.append(r)
        if not r["ok"]:
            print(f"[X] {r['q']!r:45} exp={exp!r} got={r['got']} {r['status']} | {r['ans']!r}")
    print(f"\nLULUS: {len(cases)-len(fails)}/{len(cases)}, GAGAL: {len(fails)}")
    import json
    with open("scripts/matriks5_results_20261007.json", "w", encoding="utf-8") as f:
        json.dump({"total": len(cases), "fails": fails}, f, ensure_ascii=False, indent=1)


asyncio.run(main())
