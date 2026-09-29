"""Read-only regression probe against live server (port 8001)."""
import json
import time
import urllib.request

QUESTIONS = [
    "jam pelayanan rawat jalan?",
    "jam besuk?",
    "jadwal dokter anak",
    "nyeri dada hebat harus bagaimana",
    "halo saya ingin bertanya terkait jadwal dokter spesialis bedah anak?",
    "dimana lokasi rsms?",
    "tarif parkir",
]

for q in QUESTIONS:
    body = json.dumps({"message": q}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8001/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            d = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        d = json.loads(e.read().decode("utf-8"))
    dt = time.monotonic() - t0
    srcs = [s.get("document_title") for s in d.get("sources", [])]
    ans = (d.get("answer") or "").replace("\n", " | ")[:220]
    print(f"Q: {q!r}  [{dt:.1f}s]")
    print(f"  status={d.get('retrieval_status')}  intent={d.get('intent')}  sources={srcs}")
    print(f"  answer={ans}")
    print()
