import asyncio
import threading
import time
from functools import lru_cache

import httpx2 as httpx
from openai import OpenAI

from app.core.config import settings


class EmbeddingService:
    """
    Client embedding OpenAI-compatible gateway.

    Aturan penting:
    - Selalu meminta dimensions=1536.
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
        self.client = OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=transport_timeout,
            max_retries=0,
        )
        # Cache ringan untuk query embedding: mencegah panggilan berulang
        # ke gateway untuk pertanyaan yang sama persis.
        self._query_cache: dict[str, tuple[list[float], float]] = {}
        self._cache_lock = threading.Lock()
        self._cache_ttl_s = 300.0
        self._cache_max = 512

    def _create_sync(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self.client.embeddings.create(
            model=settings.embedding_model,
            input=texts,
            dimensions=settings.embedding_dim,
        )

        ordered = sorted(response.data, key=lambda item: item.index)
        embeddings: list[list[float]] = []

        for item in ordered:
            embedding = [float(value) for value in item.embedding]

            if len(embedding) != settings.embedding_dim:
                raise RuntimeError(
                    "Dimensi embedding tidak sesuai. "
                    f"Diharapkan {settings.embedding_dim}, "
                    f"diterima {len(embedding)}. "
                    "Embedding tidak akan disimpan."
                )

            embeddings.append(embedding)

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
