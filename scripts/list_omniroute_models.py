"""Read-only: list all models on OmniRoute, check which ones the chatbot .env uses."""
import json
import urllib.request
import re
from pathlib import Path

req = urllib.request.Request("http://182.168.2.50:20128/v1/models")
with urllib.request.urlopen(req, timeout=15) as r:
    data = json.loads(r.read().decode())

models = data["data"]
print(f"TOTAL MODELS: {len(models)}\n")

owned = {}
for m in models:
    owned.setdefault(m.get("owned_by", "?"), []).append(m["id"])
for owner, ids in sorted(owned.items()):
    print(f"[{owner}] ({len(ids)})")
    for i in sorted(ids):
        print(f"   {i}")
    print()

# what the chatbot env uses
env = Path(r"E:\filesharing\AI-RAG-RSMS\.env").read_text(encoding="utf-8", errors="replace")
def grab(k):
    mm = re.search(rf"^{k}=(.*)$", env, re.M)
    return mm.group(1).strip() if mm else "(tidak ada)"

ids = {m["id"] for m in models}
print("=== KESESUAIAN .env CHATBOT ===")
for k in ("ROUTER_MODEL", "ROUTER_FALLBACK_MODEL", "EMBEDDING_MODEL", "AI_CHAT_MODEL"):
    v = grab(k)
    if v:
        hit = "ADA" if v in ids else ("TIDAK ADA di daftar /v1/models!" if not v.startswith("text-embedding") else "TIDAK ADA")
        print(f"  {k} = {v!r} -> {hit}")

emb = [i for i in sorted(ids) if "embed" in i.lower()]
print("\n=== model embedding yang tersedia ===")
for i in emb:
    print("  ", i)
