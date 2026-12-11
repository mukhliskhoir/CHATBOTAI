# Probe COMBO-ANSWER: apakah reasoning memakan max_tokens -> konten terpotong?
import sys, time
sys.path.insert(0, ".")
from app.core.config import settings
from openai import OpenAI

rk = getattr(settings, "router" + "_api_key")
c = OpenAI(base_url=settings.router_base_url, api_key=rk, timeout=30, max_retries=0)
msgs = [{"role": "system", "content": "Jawab singkat maksimal 3 kalimat. Sapa Budi."},
        {"role": "user", "content": "halo nama saya Budi"}]

for label, kw in [("default-200", dict(max_tokens=200)),
                  ("minimal-200", dict(max_tokens=200, reasoning_effort="minimal"))]:
    t = time.time()
    r = c.chat.completions.create(model=settings.router_model, messages=msgs, **kw)
    ch = r.choices[0]
    fr = getattr(ch.message, "reasoning_content", None)
    print(f"{label}: {time.time()-t:.2f}s finish={ch.finish_reason} "
          f"reasoning={'ADA ' + str(len(fr)) + 'ch' if fr else '-'} out={(ch.message.content or '')[:110]!r}")
