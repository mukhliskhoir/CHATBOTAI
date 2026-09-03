from openai import OpenAI

from app.core.config import settings


class ChatService:
    """Client chat completion untuk gateway OpenAI-compatible."""

    def __init__(self) -> None:
        self.client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
        )

    def generate_answer(self, messages: list[dict[str, str]]) -> str:
        response = self.client.chat.completions.create(
            model=settings.router_model,
            messages=messages,
            temperature=settings.chat_temperature,
            max_tokens=settings.chat_max_tokens,
        )

        if not response.choices:
            raise RuntimeError("Gateway tidak mengembalikan pilihan jawaban.")

        content = response.choices[0].message.content

        if not content or not content.strip():
            raise RuntimeError("Gateway mengembalikan jawaban kosong.")

        return content.strip()


chat_service = ChatService()
