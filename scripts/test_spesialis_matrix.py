# test_spesialis_matrix.py — matriks uji: tiap spesialisasi tanya jadwal -> jawaban benar?
# Read-only terhadap DB; hanya POST /api/chat. Jalankan setelah restart infolist.
# .venv/Scripts/python.exe scripts/test_spesialis_matrix.py
import json, sys, time, urllib.request

BASE = "http://127.0.0.1:8002/api/chat"
# (spesialisasi, contoh dokter yang HARUS muncul di jawaban, ada-di-doc15?)
SPECS = [
    ("anak",            "TIARA NURLITA",              True),
    ("bedah",           "SYAMSUL ANAM",               True),
    ("bedah anak",      "MUKHAMAD ARIF MUNANDAR",     True),
    ("bedah digestive", "FERDI WIWEKO",               True),
    ("bedah mulut",     "LUCAS PEDRO",                True),
    ("bedah onkologi",  "YAMSUN",                     True),
    ("orthopedi",       "ARIS HANDOKO",               True),
    ("bedah saraf",     "MOH TARGIB",                 True),
    ("urologi",         "TRI BUDIYANTO",              True),
    ("btkv",            "TAUFAN HIDAYAT",             True),
    ("endokrin",        "PUGUD SAMODRO",              True),
    ("fetomaternal",    "HERMAN SUMAWAN",             True),
    ("gastroenterologi","I GEDE ARINTON",             True),
    ("gigi",            "ROSANNA MARIA",              True),
    ("gizi",            "JORIANDHITA",                True),
    ("hematologi",      "WAHYU DJATMIKO",             True),
    ("hemodialisa",     "ADITIAWARMAN",               True),
    ("ginjal",          "YUNANTO DWI",                True),
    ("infertil",        "EDI PRIYANTO",               True),
    ("jantung",         "ABRAHAM AVICENNA",           True),
    ("kardiologi anak", "TRIO BUWONO",                True),
    ("kebidanan",       "SETYA DIAN KARTIKA",         True),
    ("kesehatan jiwa",  "WIHARTO",                    True),
    ("konservasi gigi", "INA PERMATA",                True),
    # tidak ada di DB -> harus diarahkan, BUKAN nama & BUKAN mengarang hari
    ("mata",            None,                         False),
    ("paru",            None,                         False),
    ("kulit",           None,                         False),
    ("tht",             None,                         False),
]

def post(q, t=45):
    req = urllib.request.Request(BASE, data=json.dumps({"message": q}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=t) as r:
        return json.load(r)

fails = []
for spec, must, in_db in SPECS:
    q = f"jadwal dokter {spec}"
    try:
        t0 = time.time()
        d = post(q)
        dt = time.time() - t0
        intent, st = d.get("intent"), d.get("retrieval_status")
        ans = d.get("answer", "")
        if intent == "NICKNAME" or "Senang berkenalan" in ans:
            fails.append((q, "masih jadi NICKNAME")); print(f"[X] {q!r:32} NICKNAME"); continue
        if in_db:
            ok = must in ans.upper()
            print(f"[{'V' if ok else 'X'}] {q!r:32} {intent}/{st} {dt:.1f}s | '{must}' {'ADA' if ok else 'TIDAK di jawaban'}")
            if not ok: fails.append((q, f"jawan tak memuat {must}"))
        else:
            # mata/paru/kulit/tht: tidak boleh mengarang dokter; link/penjelasan diterima
            made_up = bool(json.dumps(d.get("sources"))) and "Jadwal Dokter RSMS" in ans
            print(f"[{'V' if not made_up else 'X'}] {q!r:32} {intent}/{st} {dt:.1f}s | (tidak di DB) -> {ans[:70]!r}")
    except Exception as e:
        fails.append((q, str(e)[:80])); print(f"[E] {q!r}: {e}")

print("=" * 60)
print(f"TOTAL {len(SPECS)} | GAGAL {len(fails)}")
for q, why in fails: print("  FAIL", q, "->", why)
sys.exit(1 if fails else 0)
