# Read-only diagnosis: why "rawat inap" questions route to rawat jalan
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.hybrid_router import _strip_noise
from app.services.router_service import try_deterministic_kb_route

questions = [
    "jam rawat inap?",
    "jam kunjungan rawat inap?",
    "rawat inap?",
    "jam pelayanan rawat inap?",
    "jam besuk?",
]
for q in questions:
    stripped = _strip_noise(q)
    print(f"Q: {q!r}")
    print(f"  strip_noise -> {stripped!r}")
    print(f"  deterministic route (post-strip) -> {try_deterministic_kb_route(stripped)}")
    # simulasi hasil rewrite LLM yang menambahkan konteks RS
    pseudo = stripped.rstrip("?") + " rsud margono"
    print(f"  if LLM rewrites to {pseudo!r} -> {try_deterministic_kb_route(pseudo)}")
    print()

# also show which rule fires
import re
q = "jam pelayanan rawat inap rsud margono"
print("Rule-check for:", repr(q))
print(" poliklinik-rule (line 87):", bool(re.search(r"\b(rawat\s+jalan|poliklinik|poli)\b", q)))
