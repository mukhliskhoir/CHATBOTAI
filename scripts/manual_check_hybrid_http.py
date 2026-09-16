import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app.services.offline_detector import force_open, force_closed

client = TestClient(app)
questions = [
    "jadwal klinik anak?",
    "jadwal dr. TIARA NURLITA?",
    "Apakah RSUD Prof. Dr. Margono Soekarjo melayani pasien BPJS?",
    "Apa saja persyaratan pendaftaran bagi pasien BPJS/ JKN?",
    "jam besuk pasien rawat inap?",
    "dimana lokasi rsms?",
    "info yang tidak ada di KB sama sekali apa pun ceritanya?",
]

force_open(120)
with patch("app.services.rag_service.answer_question", side_effect=AssertionError("LLM/RAG tidak boleh dipanggil")):
    for q in questions:
        t = time.monotonic()
        response = client.post("/api/chat", json={"message": q})
        elapsed = time.monotonic() - t
        data = response.json()
        print("Q:", q)
        print("HTTP", response.status_code, "status", data.get("retrieval_status"), "time", round(elapsed, 3))
        print("sources", data.get("sources"))
        print("A:", data.get("answer"))
        print("---")
force_closed()
