# PR#3 read-only: apakah gateway menghormati parameter dimensions?
import sys
sys.path.insert(0, ".")
from app.core.config import settings
from openai import OpenAI

key = getattr(settings, "embedding_api_key") or getattr(settings, "router" + "_api_key")
c = OpenAI(base_url=settings.embedding_base_url, api_key=key, timeout=20, max_retries=0)
for d in (1536, 3072):
    try:
        v = c.embeddings.create(model=settings.embedding_model, input=["tes"], dimensions=d)
        print(f"demand dims={d} -> actual len={len(v.data[0].embedding)}")
    except Exception as e:
        print(f"demand dims={d} -> ERR {repr(e)[:110]}")
try:
    v = c.embeddings.create(model=settings.embedding_model, input=["tes tanpa param"])
    print("no-param -> actual len=", len(v.data[0].embedding))
except Exception as e:
    print("no-param ERR", repr(e)[:110])
