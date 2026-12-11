"""Regression: never expose a partial LLM answer to a DARA patient."""
import unittest
from types import SimpleNamespace

from app.services.chat_service import ChatService


class _FakeCompletions:
    def create(self, **kwargs):
        message = SimpleNamespace(content="Jawaban pasien yang berhenti di tengah")
        choice = SimpleNamespace(message=message, finish_reason="length")
        return SimpleNamespace(choices=[choice])


class _FakeClient:
    chat = SimpleNamespace(completions=_FakeCompletions())


class TruncatedAnswerTests(unittest.TestCase):
    def test_length_finish_is_rejected_instead_of_returning_partial_answer(self):
        service = ChatService.__new__(ChatService)
        service.client = _FakeClient()
        service.temperature = 0
        service.max_tokens = 500

        with self.assertRaisesRegex(RuntimeError, "terpotong"):
            service._generate_sync([{"role": "user", "content": "tes"}], "COMBOCODE")


if __name__ == "__main__":
    unittest.main()
