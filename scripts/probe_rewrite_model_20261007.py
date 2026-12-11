# Uji COMBORSMS vs COMBO-REWRITE: finish_reason & pemotongan reasoning (PR 30 Sep)
import sys, time
sys.path.insert(0, ".")
from app.core.config import settings
from openai import OpenAI

key = getattr(settings, "router_api_key", None) or getattr(settings, "embedding_api_key", None)
c = OpenAI(base_url=settings.router_base_url, api_key=key, timeout=30, max_retries=0)
msg = [{"role": "user", "content": "Ringkas untuk pasien: Ny. Samin pasien rawat inap kelas 2 bisa pindah ke kelas 1 jika tersedia, biaya selisih tarif mengikuti daftar."}]
for model in ["COMBORSMS", "COMBO-REWRITE"]:
    try:
        t = time.time()
        r = c.chat.completions.create(model=model, messages=msg, max_tokens=150)
        ch = r.choices[0]
        fr = getattr(ch.message, "reasoning_content", None)
        print(f"{model}: {time.time()-t:.2f}s finish={ch.finish_reason} "
              f"reasoning={'ADA ' + str(len(fr)) + 'ch' if fr else '-'} "
              f"content={(ch.message.content or '')[:100]!r}")
    except Exception as e:
        print(model, "ERR", repr(e)[:150])
