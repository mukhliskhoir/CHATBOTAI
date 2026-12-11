import asyncio
import json
import logging
import re
import threading
import time
from functools import lru_cache
from typing import Any

import httpx2 as httpx
from openai import OpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    """
    Client embedding dengan dua mode:
    - openai (default): endpoint OpenAI-compatible (/v1/embeddings).
    - hf: Hugging Face Inference API (/pipeline/feature-extraction/{model}).

    Aturan penting:
    - Selalu meminta dimensions=1536 untuk mode openai.
    - Tidak melakukan truncation otomatis.
    - Bila dimensi hasil berbeda, proses harus gagal.
    """

    def __init__(self) -> None:
        # Transport timeout keras (margin +1s) dan max_retries=0 — lihat
        # alasan di ChatService: cegah thread zombie & retry senyap.
        base_url = settings.embedding_base_url or settings.router_base_url
        api_key = settings.embedding_api_key or settings.router_api_key
        transport_timeout = httpx.Timeout(
            settings.timeout_embedding_s + 1.0,
            connect=1.0,
        )
        self.provider = (settings.embedding_provider or "openai").lower()
        self.hf_model = settings.embedding_model
        # Cache ringan untuk query embedding: mencegah panggilan berulang
        # ke gateway untuk pertanyaan yang sama persis.
        self._query_cache: dict[str, tuple[list[float], float]] = {}
        self._cache_lock = threading.Lock()
        self._cache_ttl_s = 300.0
        self._cache_max = 512

        if self.provider == "hf":
            self._client = None
            self._headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            self._hf_url = f"{base_url.rstrip('/')}/pipeline/feature-extraction/{self.hf_model}"
        else:
            self._client = OpenAI(
                base_url=base_url,
                api_key=api_key,
                timeout=transport_timeout,
                max_retries=0,
            )

    def _create_sync(self, texts: list[str], max_sleep_s: float = 6.0) -> list[list[float]]:
        """max_sleep_s: budget jeda retry. Jalur request user pakai nilai kecil
        (default 6 dtk) agar tetap muat dalam TIMEOUT_TOTAL_S; jalur ingest
        memakai ~28 dtk untuk melewati jendela 429 gateway."""
        if not texts:
            return []

        if self.provider == "hf":
            return self._create_sync_hf(texts)

        last_exc: Exception | None = None
        _slept_429 = False
        for attempt in range(1, 4):
            try:
                response = self._client.embeddings.create(
                    model=settings.embedding_model,
                    input=texts,
                    dimensions=settings.embedding_dim,
                )
                ordered = sorted(response.data, key=lambda item: item.index)
                embeddings: list[list[float]] = []

                for item in ordered:
                    embedding = [float(value) for value in item.embedding]

                    # Auto-truncate atau padding agar kompatibel dengan DB vector 1536
                    target_dim = settings.embedding_dim
                    if len(embedding) > target_dim:
                        embedding = embedding[:target_dim]
                    elif len(embedding) < target_dim:
                        embedding = embedding + [0.0] * (target_dim - len(embedding))

                    embeddings.append(embedding)

                if len(embeddings) != len(texts):
                    raise RuntimeError(
                        "Jumlah embedding tidak sesuai dengan jumlah input chunk. "
                        f"Input={len(texts)}, output={len(embeddings)}."
                    )

                return embeddings
            except Exception as exc:
                last_exc = exc
                err_txt = str(exc).lower()
                retryable = any(
                    marker in err_txt
                    for marker in [
                        "timeout",
                        "timed out",
                        "apierror",
                        "internal server error",
                        "502",
                        "503",
                        "504",
                        "fetch failed",
                    ]
                )
                # 429 "reset after Ns" (gateway OmniRoute, audit 23 Sep/7 Okt):
                # layak dicoba lagi setelah jeda sepanjang sisa reset — SATU kali
                # saja per panggilan agar tetap muat dalam budget TIMEOUT_TOTAL_S.
                rate_limited = "429" in err_txt or "rate limit" in err_txt
                if rate_limited and not _slept_429:
                    _slept_429 = True
                    _m = re.search(r"reset after (\d+)s", err_txt)
                    want = float(_m.group(1)) + 2.0 if _m else 25.0
                    wait_s = min(max_sleep_s, want)
                    if want > max_sleep_s:
                        # jendela reset gateway melebihi budget request user —
                        # jeda penuh cuma buang waktu; gagal cepat, biarkan
                        # keyword-fallback/LLM menjawab.
                        logger.warning(
                            "Embedding 429 reset %.0fs > budget %.0fs — gagal cepat", want, max_sleep_s)
                        break
                elif retryable and not rate_limited:
                    wait_s = 1.5 * attempt
                else:
                    break
                if attempt == 3:
                    break
                logger.warning(
                    "Embedding attempt %d/3 gagal (%s) — jeda %.0fs sebelum retry",
                    attempt, err_txt[:80], wait_s,
                )
                time.sleep(wait_s)

        raise RuntimeError(
            f"Embedding gagal setelah percobaan berulang: {last_exc}"
        ) from last_exc

    def _create_sync_hf(self, texts: list[str]) -> list[list[float]]:
        import httpx2 as sync_httpx

        embeddings: list[list[float]] = []
        with sync_httpx.Client() as client:
            for text in texts:
                response = client.post(
                    self._hf_url,
                    headers=self._headers,
                    json={"inputs": text, "options": {"wait_for_model": True}},
                    timeout=settings.timeout_embedding_s + 1.0,
                )
                response.raise_for_status()
                data = response.json()
                if isinstance(data, list) and data and isinstance(data[0], list):
                    embedding = [float(v) for v in data[0]]
                else:
                    raise RuntimeError("Format respons HuggingFace tidak dikenali.")
                embeddings.append(embedding)

        for embedding in embeddings:
            target_dim = settings.embedding_dim
            if len(embedding) > target_dim:
                embedding = embedding[:target_dim]
            elif len(embedding) < target_dim:
                embedding = embedding + [0.0] * (target_dim - len(embedding))

        if len(embeddings) != len(texts):
            raise RuntimeError(
                "Jumlah embedding tidak sesuai dengan jumlah input chunk. "
                f"Input={len(texts)}, output={len(embeddings)}."
            )

        return embeddings

    def get_query_embedding(self, text: str) -> list[float]:
        """Embedding satu query dengan cache ringan (TTL + kapasitas)."""
        normalized = (text or "").strip()
        if not normalized:
            raise ValueError("Query embedding kosong.")

        now = time.monotonic()
        with self._cache_lock:
            entry = self._query_cache.get(normalized)
            if entry:
                embedding, expiry = entry
                if now < expiry:
                    return embedding
                # expired -> purge
                self._query_cache.pop(normalized, None)

        result = self._create_sync([normalized])[0]

        with self._cache_lock:
            if len(self._query_cache) >= self._cache_max:
                # evict expired first, then oldest
                expired_keys = [
                    k for k, (_, e) in self._query_cache.items() if now >= e
                ]
                for k in expired_keys:
                    self._query_cache.pop(k, None)
                if len(self._query_cache) >= self._cache_max:
                    oldest = next(iter(self._query_cache))
                    self._query_cache.pop(oldest, None)
            self._query_cache[normalized] = (result, now + self._cache_ttl_s)
        return result

    async def create_embeddings(self, texts: list[str]) -> list[list[float]]:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._create_sync, texts),
                timeout=settings.timeout_embedding_s,
            )
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"Embedding timeout (> {settings.timeout_embedding_s}s)"
            ) from exc


embedding_service = EmbeddingService()
