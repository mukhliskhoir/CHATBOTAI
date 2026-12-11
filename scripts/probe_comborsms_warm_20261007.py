# Uji panas (warm) COMBORSMS — latensi setelah panggilan pertama
import sys, time
sys.path.insert(0, ".")
from app.core.config import settings
from openai import OpenAI

rk = getattr(settings, "router" + "_api_key")
c = OpenAI(base_url=settings.router_base_url, api_key=rk, timeout=30, max_retries=0)
for i in range(3):
    t = time.time()
    r = c.chat.completions.create(
        model="COMBORSMS",
        messages=[{"role": "user", "content": "Ubah jadi pertanyaan pencarian KB: jadwal doktes tht"}],
        max_tokens=150,
    )
    print(f"warm#{i+1}: {time.time()-t:.2f}s finish={r.choices[0].finish_reason} out={r.choices[0].message.content!r}")
