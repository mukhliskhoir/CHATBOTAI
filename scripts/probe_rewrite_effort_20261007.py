# Uji COMBO-REWRITE dengan reasoning_effort=minimal vs default (PR 30 Sep)
import sys, time
sys.path.insert(0, ".")
from app.core.config import settings
from openai import OpenAI

rk = getattr(settings, "router" + "_api_key")
c = OpenAI(base_url=settings.router_base_url, api_key=rk, timeout=30, max_retries=0)
msgs = [{"role": "user", "content": "Ringkas untuk pasien: Ny. Samin pasien rawat inap kelas 2 bisa pindah ke kelas 1 jika tersedia, biaya selisih tarif mengikuti daftar."}]

for label, kw in [
    ("minimal-150", dict(reasoning_effort="minimal", max_tokens=150)),
    ("minimal-400", dict(reasoning_effort="minimal", max_tokens=400)),
    ("default-150", dict(max_tokens=150)),
]:
    for i in range(2):
        try:
            t = time.time()
            r = c.chat.completions.create(model="COMBO-REWRITE", messages=msgs, **kw)
            ch = r.choices[0]
            fr = getattr(ch.message, "reasoning_content", None)
            print(f"{label} try{i+1}: {time.time()-t:.2f}s finish={ch.finish_reason} "
                  f"reasoning={'ADA ' + str(len(fr)) + 'ch' if fr else '-'} out={(ch.message.content or '')[:80]!r}")
        except Exception as e:
            print(f"{label} try{i+1}: ERR {repr(e)[:120]}")
