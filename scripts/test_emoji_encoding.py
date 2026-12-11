"""Uji emoji: kirim pesan ber-emoji ke instance tertentu dan laporkan statusnya."""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8021"

CASES = [
    "🤖",
    "📝",
    "📢 kanal pengaduan",
    "💬",
    "🎉",
    "Selamat malam kak ijin kak ini mau daftar online, caranya gimana ya kak🙏🏻",
    "Maaf kak untuk biaya tambal gigi pasien mandiri berapa ya ..mksih 🙏🙏",
    "Selamat Sore kak. Saya Desta, mohon ijin bertanya. USG Doppler tanggal 25 november 🙏🏻",
    "Assalamualaikum 🙏\u202fSaya mau mendaftarkan kontrol pasca operasi",
    "👨\u200d⚕️ Jadwal dokter dan poliklinik",
    "jadwal dokter anak",     # kontrol: tanpa emoji harus tetap normal
    "jam besuk rawat inap",   # kontrol
]

gagal = 0
for q in CASES:
    body = json.dumps({"message": q}).encode()
    req = urllib.request.Request(f"{BASE}/api/chat", data=body,
                                headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            d = json.loads(resp.read())
            code = resp.status
    except Exception as exc:
        print(f"[EXC ] {q[:40]!r} -> {exc}")
        gagal += 1
        continue
    st = d.get("retrieval_status")
    bad = st in {"ERROR", "TIMEOUT"}
    gagal += 1 if bad else 0
    print(f"[{'GAGAL' if bad else ' ok  '}] {code} {st:<20} | {q[:52]!r}")

print(f"\nHASIL: {len(CASES)-gagal}/{len(CASES)} tidak error")
sys.exit(0 if gagal == 0 else 1)
