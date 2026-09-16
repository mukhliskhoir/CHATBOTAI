import asyncio
import httpx2 as httpx
from openai import OpenAI

from app.core.config import settings


class ChatService:
    def __init__(self):
        # Transport timeout keras (margin +1s dari timeout asyncio) dan
        # max_retries=0: koneksi lambat mati sendiri, bukan meninggalkan
        # thread zombie di threadpool setelah wait_for membatalkan;
        # tanpa retry senyap yang mengalikan latensi.
        transport_timeout = httpx.Timeout(
            settings.timeout_llm_s + 1.0,
            connect=1.0,
        )
        self.client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
            timeout=transport_timeout,
            max_retries=0,
        )
        self.model = settings.router_model
        self.temperature = settings.chat_temperature
        self.max_tokens = settings.chat_max_tokens

    def _generate_sync(self, messages: list) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        content = response.choices[0].message.content
        return content.strip() if content else "Maaf, gagal menghasilkan jawaban."

    async def generate_answer(self, messages: list) -> str:
        """Memanggil LLM dengan batas waktu keras (timeout_llm_s)."""
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._generate_sync, messages),
                timeout=settings.timeout_llm_s,
            )
        except asyncio.TimeoutError as exc:
            raise RuntimeError(
                f"LLM generation timeout (> {settings.timeout_llm_s}s)"
            ) from exc
        except Exception as exc:
            raise RuntimeError(f"LLM generation failed: {exc}") from exc


chat_service = ChatService()
