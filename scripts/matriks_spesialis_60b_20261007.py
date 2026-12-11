# PR#5 lanjutan: varian "jadwal dokter X" + "X" polos utk semua klinik KB (60+ kasus)
import asyncio
import json
import os
import re
import sys

sys.path.insert(0, ".")
import pyodbc
from dotenv import load_dotenv

load_dotenv(".env")
import app.services.hybrid_router as hr

hr.llm_available = lambda: False


async def _fb(q):
    return {"answer": "F", "sources": [], "retrieval_status": "LLM_FALLBACK"}


def clinic_headers():
    conn = pyodbc.connect(
        f"DRIVER={{{os.getenv('DB_DRIVER')}}};SERVER={os.getenv('DB_SERVER')};"
        f"DATABASE={os.getenv('DB_DATABASE')};UID={os.getenv('DB_USER')};"
        f"PWD={os.getenv('DB_PASSWORD')};TrustServerCertificate=yes", timeout=15)
    cur = conn.cursor()
    texts = [r[0] for r in cur.execute(
        "SELECT chunk_text FROM rag.kb_chunks WHERE document_id IN (15,22) AND is_active=1 ORDER BY document_id, chunk_index").fetchall()]
    conn.close()
    seen, out = set(), []
    for t in texts:
        for m in re.finditer(r"(?m)^Klinik[^\r\n]*", t):
            clinic = m.group(0).split(" - ")[0].strip()
            if clinic not in seen:
                seen.add(clinic)
                out.append(clinic)
    return out


STOP = {"klinik", "rsud", "prof", "dr", "margono", "soekarjo", "dan"}


def term_of(clinic: str) -> str:
    toks = [w for w in re.findall(r"[a-z0-9]+", clinic.casefold()) if w not in STOP and len(w) > 1]
    return " ".join(toks)


def _related(found: str, expect: str) -> bool:
    f, e = found.casefold(), expect.casefold()
    if e in f or f in e:
        return True
    ft = set(re.findall(r"[a-z0-9]+", f)) - {"klinik"}
    et = set(re.findall(r"[a-z0-9]+", e)) - {"klinik"}
    return bool(et) and et <= ft


async def check(q, expect, expect_link=False):
    try:
        r = await hr.answer_question_hybrid(q, _fb)
    except Exception as exc:
        return {"q": q, "expect": expect, "ok": False, "status": "EXC", "err": str(exc)[:120]}
    a = r.get("answer", "")
    got = sorted({ln.split(" - ")[0].strip() for ln in a.splitlines() if ln.startswith("Klinik")})
    if expect_link:
        ok = "daftardokterspesialis" in a
    else:
        ok = expect.upper() in a.upper() and all(_related(g, expect) for g in got) and bool(got)
    return {"q": q, "expect": expect, "got": got, "status": r.get("retrieval_status"), "ok": ok,
            "ans": a[:70]}


async def main():
    clinics = clinic_headers()
    cases = []
    for c in clinics:
        t = term_of(c)
        if not t:
            continue
        cases.append((f"jadwal dokter {t}", c, False))
    # istilah awam yang mungkin ditanya pasien tapi tidak ada di KB -> link resmi
    NOT_IN_KB = ["prostodonsia", "bedah plastik", "anestesi", "radiologi", "patologi klinik",
                 "kedokteran forensik", "nutrisi", "reproduksi", "hipertensi",
                 "infertilitas"]
    for t in NOT_IN_KB:
        cases.append((f"jadwal dokter {t}", None, True))
    cases.append(("jadwal dokter gizi", "Klinik Gizi", False))
    cases.append(("jadwal dokter hematologi", "Klinik Hematologi Onkologi", False))
    cases.append(("jadwal dokter geriatri", "Klinik Neuro Behavior Geriatri", False))
    out = []
    fails = 0
    for q, exp, want_link in cases:
        res = await check(q, exp or "", want_link)
        out.append(res)
        if not res["ok"]:
            fails += 1
            print(f"[X] {res}")
    print(f"\nTOTAL: {len(cases)} | GAGAL: {fails}")
    with open("scripts/matriks5b_results_20261007.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


asyncio.run(main())
