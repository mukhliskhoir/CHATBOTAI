"""Priority 4 assertions: circuit breaker on total timeout/exception,
non-blocking audit writes. No remote calls, no real DB writes assumed
where mocked."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app.services.offline_detector import llm_available, force_closed, record_success


class CircuitBreakerTimeoutTests(unittest.TestCase):
    def setUp(self):
        force_closed()

    def tearDown(self):
        force_closed()

    def test_total_timeout_marks_circuit_failure(self):
        """Reproduksi bug: sebelumnya llm_available() tetap True setelah
        timeout_total_s habis karena chat.py tidak pernah memanggil
        record_failure saat asyncio.wait_for membatalkan task LLM yang hang.
        Test ini menguji perilaku endpoint chat.py yang sebenarnya (bukan
        hybrid_router langsung), sesuai lokasi perbaikan (record_failure
        dipanggil di blok except asyncio.TimeoutError milik chat.py)."""
        import asyncio as _asyncio
        from unittest.mock import AsyncMock, patch
        from fastapi.testclient import TestClient
        from app.main import app

        async def hang_forever(q, rag_fallback):
            await _asyncio.sleep(20)

        client = TestClient(app)
        with patch("app.routers.chat.answer_question_hybrid", side_effect=hang_forever), \
             patch("app.routers.chat.settings.timeout_total_s", 0.2), \
             patch("app.routers.chat.write_chat_audit"):
            client.post("/api/chat", json={"message": "info yang tidak ada di kb sama sekali unik999"})
            client.post("/api/chat", json={"message": "info yang tidak ada di kb sama sekali unik999"})

        self.assertFalse(llm_available(), "Circuit breaker harus terbuka setelah timeout endpoint berulang")

    def test_endpoint_exception_marks_circuit_failure(self):
        from app.services.hybrid_router import answer_question_hybrid

        async def broken_rag(q):
            raise RuntimeError("gateway crash")

        async def run():
            return await answer_question_hybrid("info yang tidak ada di kb sama sekali unik888", broken_rag)

        asyncio.run(run())
        asyncio.run(run())
        self.assertFalse(llm_available(), "Circuit breaker harus terbuka setelah exception berulang")


class AuditNonBlockingTests(unittest.TestCase):
    def test_chat_endpoint_audit_does_not_block_response_path(self):
        """write_chat_audit harus dipanggil melalui asyncio.to_thread agar
        tidak menahan event loop di dalam endpoint async."""
        import app.routers.chat as chat_module
        import inspect
        src = inspect.getsource(chat_module)
        occurrences = src.count("asyncio.to_thread(\n            write_chat_audit")
        self.assertEqual(4, occurrences,
                          "Keempat pemanggilan write_chat_audit (guardrail, SUCCESS, "
                          "TIMEOUT, ERROR) harus dibungkus asyncio.to_thread")


if __name__ == "__main__":
    unittest.main(verbosity=2)
