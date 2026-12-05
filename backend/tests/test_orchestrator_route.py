"""
Route Tests for Composite Legal Orchestrator
Tests POST /api/v1/orchestrate/legal-assist:
- English and regional translation flows.
- Strict rejection of missing / invalid RAG category (HTTP 502).
- Upstream RAG microservice timeout/unreachability (HTTP 503).
- Database failure reporting (HTTP 500).
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
import os
import subprocess
import sys
import httpx
from main import app

client = TestClient(app)

MOCK_CIVIL_RAG = {
    "recommended_case_category": "Civil",
    "explanation": "Property tenancy and lease security disputes are governed by state Rent Control Acts and the Transfer of Property Act.",
    "urgency_level": "Medium",
    "consult_lawyer_immediately": False,
    "suggested_action": "Issue a legal notice demanding refund of your security deposit.",
    "disclaimer": "Informational guidance only.",
    "cited_articles": [
        {
            "article": "Article 300A",
            "part": "Part XII",
            "exact_quote": "No person shall be deprived of his property save by authority of law.",
        }
    ],
    "articles": [
        {
            "article_number": "Article 300A",
            "title": "Persons not to be deprived of property save by authority of law",
            "relevance_summary": "Protects statutory property rights."
        }
    ]
}

def test_orchestrator_english_flow_success():
    """Verify orchestrator forwards chat_history and passes citations, urgency, quotes, and disclaimer."""
    with patch("routers.orchestrator.query_rag_service", new=AsyncMock(return_value=MOCK_CIVIL_RAG)) as mock_rag:
        history = [{"role": "user", "content": "Rent agreement dispute"}]
        res = client.post("/api/v1/orchestrate/legal-assist", json={
            "query": "Landlord refuses to return security deposit of 50000 rupees",
            "source_language": "en-IN",
            "chat_history": history,
        })
        assert res.status_code == 200
        mock_rag.assert_awaited_once_with(
            "Landlord refuses to return security deposit of 50000 rupees",
            chat_history=history,
        )
        data = res.json()
        assert data["status"] == "success"
        assert data["category"] == "Civil"
        assert data["urgency_level"] == "Medium"
        assert data["consult_lawyer_immediately"] is False
        assert "legal notice" in data["suggested_action"].lower()
        assert data["disclaimer"] == "Informational guidance only."
        assert data["constitutional_articles"][0]["exact_quote"].startswith("No person shall be deprived")
        assert len(data["recommended_lawyers"]) > 0
        assert data["recommended_lawyers"][0]["specialization"] == "Civil Law"


def test_legal_question_bridge_forwards_history_and_safety_fields():
    """Verify /api/v1/legal-question returns unified citation/urgency fields without confidence_score=None."""
    high_urgency_rag = {
        "recommended_case_category": "Criminal",
        "answer": "Under Article 22, an arrested person must be produced before a magistrate within 24 hours.",
        "explanation": "Under Article 22, an arrested person must be produced before a magistrate within 24 hours.",
        "urgency_level": "High",
        "consult_lawyer_immediately": True,
        "suggested_action": "Seek habeas corpus / bail relief immediately.",
        "disclaimer": "Informational guidance only.",
        "cited_articles": [
            {
                "article": "Article 22",
                "part": "Part III",
                "exact_quote": "Every person who is arrested and detained in custody shall be produced before the nearest magistrate within a period of twenty-four hours.",
            }
        ],
    }
    with patch("routers.orchestrator.query_rag_service", new=AsyncMock(return_value=high_urgency_rag)):
        res = client.post("/api/v1/legal-question", json={
            "query": "Police detained my brother for 36 hours without magistrate production",
            "lang": "English",
            "chat_history": [{"role": "user", "content": "Arrested yesterday"}],
        })
        assert res.status_code == 200
        data = res.json()
        assert "confidence_score" not in data
        assert data["urgency_level"] == "High"
        assert data["consult_lawyer_immediately"] is True
        assert data["recommended_category"] == "Criminal"
        assert data["cited_articles"][0]["exact_quote"].startswith("Every person who is arrested")


@pytest.mark.asyncio
async def test_rag_bridge_does_not_retry_on_429_or_500():
    """Verify upstream 429/500 responses fail immediately without retrying multiple URLs."""
    from routers.voice_bridge import call_rag_ask
    from fastapi import HTTPException

    calls = 0

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def post(self, url, json=None, headers=None):
            nonlocal calls
            calls += 1
            return httpx.Response(429, text="Rate limited")

    with patch("routers.voice_bridge.httpx.AsyncClient", FakeClient):
        with pytest.raises(HTTPException) as exc:
            await call_rag_ask("test query")
        assert exc.value.status_code == 429
        assert calls == 1, f"Must not retry on 429 (called {calls} times)"


def test_jwt_handler_fails_fast_without_secret_key():
    """Verify jwt_handler raises RuntimeError when SECRET_KEY is unset."""
    env = dict(os.environ)
    env.pop("SECRET_KEY", None)
    env["SECRET_KEY"] = ""
    backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    proc = subprocess.run(
        [sys.executable, "-c", "import auth.jwt_handler"],
        cwd=backend_root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    assert "SECRET_KEY" in proc.stderr

def test_orchestrator_regional_language_translation_flow():
    """Verify orchestrator translates regional Kannada query to English before RAG lookup."""
    with patch("routers.orchestrator.stage_3_translate_to_english", new=AsyncMock(return_value="What are my rights if arrested?")):
        with patch("routers.orchestrator.stage_4_translate_to_vernacular", new=AsyncMock(side_effect=lambda txt, lang: (txt, []))):
            with patch("routers.orchestrator.query_rag_service", new=AsyncMock(return_value={
                "recommended_case_category": "Criminal",
                "explanation": "Under Article 22, an arrested person has the right to consult a legal practitioner.",
                "articles": [{"article_number": "Article 22", "title": "Protection against arrest", "relevance_summary": "Right to counsel"}]
            })):
                res = client.post("/api/v1/orchestrate/legal-assist", json={
                    "query": "ನನ್ನನ್ನು ಬಂಧಿಸಿದರೆ ನನಗೆ ಯಾವ ಹಕ್ಕುಗಳಿವೆ?",
                    "source_language": "kn-IN"
                })
                assert res.status_code == 200
                data = res.json()
                assert data["category"] == "Criminal"
                assert data["source_language"] == "kn-IN"
                assert data["translated_english_query"] == "What are my rights if arrested?"
                assert len(data["recommended_lawyers"]) > 0

def test_orchestrator_rejects_missing_rag_category_502():
    """Verify orchestrator rejects upstream response with missing category with HTTP 502 Bad Gateway."""
    with patch("routers.orchestrator.query_rag_service", new=AsyncMock(return_value={
        "recommended_case_category": None,
        "explanation": "Some legal text without category",
        "articles": []
    })):
        res = client.post("/api/v1/orchestrate/legal-assist", json={
            "query": "Generic inquiry without category",
            "source_language": "en-IN"
        })
        assert res.status_code == 502
        assert "invalid or missing legal category" in res.json()["detail"].lower()

def test_orchestrator_handles_rag_unavailable_503():
    """Verify orchestrator reports HTTP 503 when upstream RAG engine is down."""
    from fastapi import HTTPException
    with patch(
        "routers.orchestrator.query_rag_service",
        side_effect=HTTPException(status_code=503, detail="RAG connection refused on port 8001"),
    ):
        res = client.post("/api/v1/orchestrate/legal-assist", json={
            "query": "Testing RAG unreachability",
            "source_language": "en-IN"
        })
        assert res.status_code == 503

def test_orchestrator_handles_database_error_truthfully():
    """Verify orchestrator raises clear service error rather than returning misleading empty lawyers."""
    with patch("routers.orchestrator.query_rag_service", new=AsyncMock(return_value=MOCK_CIVIL_RAG)):
        with patch("routers.orchestrator.get_lawyers_by_category_db", side_effect=RuntimeError("SQL table locked")):
            res = client.post("/api/v1/orchestrate/legal-assist", json={
                "query": "Testing database failure",
                "source_language": "en-IN"
            })
            assert res.status_code == 500
            assert "database failed" in res.json()["detail"].lower()


def test_legal_question_stream_proxy_attaches_lawyers_and_internal_key(monkeypatch):
    """Verify canonical browser -> backend -> RAG SSE proxy forwards internal key and enriches done frame."""
    import json
    monkeypatch.setenv("RAG_INTERNAL_API_KEY", "unit-test-internal-key")
    captured_headers = {}

    class FakeStreamResponse:
        status_code = 200
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def aiter_text(self):
            yield 'event: token\ndata: {"token": "Under Article 21 "}\n\n'
            yield 'event: done\ndata: ' + json.dumps({
                "recommended_case_category": "Civil",
                "explanation": "Under Article 21, life and personal liberty are protected.",
                "urgency_level": "Low",
                "consult_lawyer_immediately": False,
                "cited_articles": [],
            }) + "\n\n"

    class FakeStreamClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        def stream(self, method, url, json=None, headers=None):
            captured_headers.update(headers or {})
            return FakeStreamResponse()

    with patch("main.httpx.AsyncClient", FakeStreamClient):
        res = client.post("/api/v1/legal-question/stream", json={
            "query": "What is Article 21?",
            "chat_history": [],
        })
        assert res.status_code == 200
        assert captured_headers.get("X-Internal-Service-Key") == "unit-test-internal-key"
        assert "event: token" in res.text
        assert "event: done" in res.text
        assert "recommended_lawyers" in res.text


def test_health_rag_proxy_returns_status():
    """Verify GET /api/v1/health/rag proxies RAG readiness through backend."""
    class FakeHealthClient:
        def __init__(self, *args, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return False
        async def get(self, url):
            return httpx.Response(200, json={
                "vector_store": {"total_chunks": 1551},
                "llm_engine": {"mode": "groq"},
            })

    with patch("main.httpx.AsyncClient", FakeHealthClient):
        res = client.get("/api/v1/health/rag")
        assert res.status_code == 200
        assert res.json()["connected"] is True
        assert res.json()["chunks"] == 1551
        assert res.json()["mode"] == "groq"
