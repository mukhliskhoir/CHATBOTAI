"""Timing + accuracy probe for rewrite tuning (read-only, hits live server)."""
import json, time, urllib.request

CASES = [
    ("jam besuk rawat inap?", "DETERMINISTIC(besuk)"),
    ("rawat inap?", "DETERMINISTIC(besuk)"),
    ("nyeri dada berat", "ROUTED(EMERGENCY)"),
    ("tarif parkir", "DETERMINISTIC/KEYWORD(parkir)"),
    ("jadwal dokter anak", "DETERMINISTIC(jadwal)"),
    ("saya mau nanya soalnya adik mau periksa tapi bingung harus bagaimana dan kemana dulu ya dok", "rewrite->RAG/LLM"),
    ("bpjs bisa langsung periksa tanpa surat rujukan ga", "rewrite->RAG/LLM"),
]
for q, expect in CASES:
    body = json.dumps({"message": q}).encode()
    req = urllib.request.Request("http://127.0.0.1:8001/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode())
        dt = time.monotonic() - t0
        print(f"[{dt:5.1f}s] {q[:52]!r}")
        print(f"          -> {d.get('retrieval_status')} | src={ [s.get('document_title') for s in d.get('sources',[])][:2] }")
        print(f"          > {d['answer'][:130].replace(chr(10),' ')}")
    except Exception as e:
        print(f"[ERR] {q[:52]!r}: {e}")
    print()
