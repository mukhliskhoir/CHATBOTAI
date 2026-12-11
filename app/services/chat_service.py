import asyncio
import logging

import httpx2 as httpx
from openai import APIError, APIConnectionError, APIStatusError, OpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

# Transient error types yang layak di-retry dengan model cadangan.
_TRANSIENT_ERRORS = (
    asyncio.TimeoutError,
    TimeoutError,
    httpx.TimeoutException,
    APIConnectionError,
    APIStatusError,  # 5xx
)


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, _TRANSIENT_ERRORS):
        return True
    if isinstance(exc, APIStatusError) and exc.status_code >= 500:
        return True
    return False


class ChatService:
    def __init__(self):
        # Transport timeout keras (margin +1s dari timeout asyncio) dan
        # max_retries=0: koneksi lambat mati sendiri, bukan meninggalkan
        # thread zombie di threadpool setelah wait_for membatalkan;
        # tanpa retry senyap yang mengalikan latensi.
        transport_timeout = httpx.Timeout(
            settings.timeout_llm_s + 1.0,
            connect=settings.timeout_llm_s,
        )
        self.client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
            timeout=transport_timeout,
            max_retries=0,
        )
        self.primary_model = settings.router_model
        self.fallback_model = settings.router_fallback_model
        self.temperature = settings.chat_temperature
        self.max_tokens = settings.chat_max_tokens

    def _generate_sync(self, messages: list, model: str, max_tokens: int | None = None,
                       reasoning_effort: str | None = None) -> str:
        kwargs = {}
        if reasoning_effort:
            kwargs["reasoning_effort"] = reasoning_effort
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=max_tokens or self.max_tokens,
            **kwargs,
        )
        choice = response.choices[0]
        # Gateway kadang menghabiskan token pada reasoning lalu mengembalikan
        # content parsial dengan finish=length. Jangan pernah kirim kalimat
        # terpotong itu ke pasien; biarkan pemanggil memakai raw KB/fallback.
        if getattr(choice, "finish_reason", None) == "length":
            raise RuntimeError("Jawaban LLM terpotong (finish_reason=length)")
        content = choice.message.content
        return content.strip() if content else "Maaf, gagal menghasilkan jawaban."

    def for_timeout(self, timeout_s: float) -> "ChatService":
        """Salinan ringan service dengan transport timeout keras sendiri.

        Dipakai jalur yang butuh deadline lebih pendek dari timeout_llm_s
        (mis. rewrite query) agar thread worker tidak menggantung lama
        setelah asyncio.wait_for membatalkan task.
        """
        clone = ChatService.__new__(ChatService)
        clone.client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
            timeout=httpx.Timeout(timeout_s + 0.5, connect=min(2.0, timeout_s)),
            max_retries=0,
        )
        clone.primary_model = self.primary_model
        clone.fallback_model = self.fallback_model
        clone.temperature = self.temperature
        clone.max_tokens = self.max_tokens
        return clone

    async def _call_with_model(self, messages: list, model: str) -> str:
        return await asyncio.wait_for(
            asyncio.to_thread(self._generate_sync, messages, model),
            timeout=settings.timeout_llm_s,
        )

    async def generate_answer(self, messages: list) -> str:
        """Panggil LLM dengan fallback model jika primary gagal."""
        last_error = None
        for attempt_idx, model in enumerate(self._candidate_models(), start=1):
            try:
                answer = await self._call_with_model(messages, model)
                if attempt_idx > 1:
                    logger.warning(
                        "LLM fallback succeeded: model=%s after primary=%s failed",
                        model,
                        self.primary_model,
                    )
                return answer
            except Exception as exc:
                last_error = exc
                if not _is_transient(exc):
                    # Error permanen (mis. auth/4xx) → jangan retry.
                    raise RuntimeError(f"LLM generation failed: {exc}") from exc
                logger.warning(
                    "LLM transient error on %s: %s", model, exc
                )
        # Semua kandidat gagal.
        raise RuntimeError(
            f"LLM generation failed after fallback: {last_error}"
        ) from last_error

    def _candidate_models(self):
        models = [self.primary_model]
        if self.fallback_model and self.fallback_model not in models:
            models.append(self.fallback_model)
        return models


chat_service = ChatService()
