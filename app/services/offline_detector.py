import threading
import time

# Circuit breaker sederhana: setelah FAIL_THRESHOLD kegagalan berturut-turut,
# LLM dianggap tidak sehat selama COOLDOWN_S detik. Selama periode itu chatbot
# otomatis memakai mode hybrid (tanpa token) tanpa mencoba LLM lagi.

FAIL_THRESHOLD = 2
COOLDOWN_S = 60.0

_lock = threading.Lock()
_failures = 0
_open_until = 0.0


def llm_available() -> bool:
    with _lock:
        return time.monotonic() >= _open_until


def record_failure(context: str = "") -> None:
    global _failures, _open_until
    with _lock:
        _failures += 1
        if _failures >= FAIL_THRESHOLD:
            _open_until = time.monotonic() + COOLDOWN_S
            _failures = 0
    if context:
        import logging
        logging.getLogger(__name__).warning(
            f"LLM marked unhealthy ({context}); available={llm_available()}"
        )


def record_success() -> None:
    global _failures, _open_until
    with _lock:
        _failures = 0
        _open_until = 0.0


def force_open(seconds: float = COOLDOWN_S) -> None:
    """Helper pengujian: paksa mode offline aktif."""
    global _open_until
    with _lock:
        _open_until = time.monotonic() + seconds


def force_closed() -> None:
    """Helper pengujian: kembalikan mode online."""
    record_success()
