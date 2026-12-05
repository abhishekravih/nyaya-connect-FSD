"""
Full HTTP Route Tests for Vernacular Voice-to-RAG Pipeline
Tests POST /api/v1/voice/ask and POST /api/v1/voice/ask-json with multipart and validation constraints.
"""

from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
import io
from main import app

client = TestClient(app)

MOCK_RAG_RESPONSE = {
    "recommended_case_category": "Criminal",
    "explanation": "Under Article 22 of the Constitution of India, an arrested individual has the right to be informed of the grounds of arrest and consult legal counsel.",
    "articles": [
        {
            "article_number": "Article 22",
            "title": "Protection against arrest and detention in certain cases",
            "relevance_summary": "Guarantees right to consult an advocate of choice."
        }
    ]
}

def test_voice_ask_multipart_with_browser_transcript():
    """Verify POST /api/v1/voice/ask accepts multipart/form-data with browser fallback transcript."""
    with (
        patch("routers.voice_bridge.stage_3_translate_to_english", new=AsyncMock(return_value="What are my rights if arrested?")),
        patch("routers.voice_bridge.stage_4_translate_to_vernacular", new=AsyncMock(return_value=("Article 22 protects arrested persons.", ["Article 22"]))),
        patch("routers.voice_bridge.query_rag_engine", new=AsyncMock(return_value=MOCK_RAG_RESPONSE)),
    ):
        res = client.post(
            "/api/v1/voice/ask",
            data={
                "source_language": "kn-IN",
                "browser_transcript": "ನನ್ನನ್ನು ಬಂಧಿಸಿದರೆ ನನಗೆ ಯಾವ ಹಕ್ಕುಗಳಿವೆ?"
            }
        )
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert data["source_language"] == "kn-IN"
        assert data["speech_source"] == "browser_web_speech"
        assert data["recommended_case_category"] == "Criminal"
        assert len(data["constitutional_articles"]) == 1
        assert data["constitutional_articles"][0]["article_number"] == "Article 22"
        # Citations preserved
        assert "Article 22" in data["translated_explanation"]

def test_voice_ask_multipart_rejects_empty_payload():
    """Verify endpoint rejects requests that provide neither audio nor browser transcript with HTTP 400."""
    res = client.post(
        "/api/v1/voice/ask",
        data={"source_language": "kn-IN"}
    )
    assert res.status_code == 400
    assert "Either an audio file or a browser-supplied transcript must be provided" in res.json()["detail"]

def test_voice_ask_multipart_rejects_unsupported_language():
    """Verify endpoint rejects unsupported language codes with HTTP 400."""
    res = client.post(
        "/api/v1/voice/ask",
        data={
            "source_language": "fr-FR",
            "browser_transcript": "Bonjour"
        }
    )
    assert res.status_code == 400
    assert "Unsupported language code" in res.json()["detail"]

def test_voice_ask_multipart_rejects_oversized_audio():
    """Verify endpoint rejects audio files exceeding 10MB limit with HTTP 413."""
    oversized_data = io.BytesIO(b"x" * (11 * 1024 * 1024))
    res = client.post(
        "/api/v1/voice/ask",
        files={"audio_file": ("large_sample.wav", oversized_data, "audio/wav")},
        data={"source_language": "en-IN"}
    )
    assert res.status_code == 413
    assert "exceeds maximum size limit" in res.json()["detail"]


def test_b31_voice_kannada_strips_markers_after_translation_across_fields():
    """B31: Voice Kannada answer, suggested_action, and refusal strip '(P4-S2,P4-S3,P4-S4)', '(P1-S1)', '(P2-S1,P2-S3)' after translation."""
    import re
    from routers.voice_bridge import strip_markers

    for pat in ("(P4-S2,P4-S3,P4-S4)", "(P1-S1)", "(P2-S1,P2-S3)"):
        cleaned = strip_markers(f"ಕಾನೂನು ಹಕ್ಕುಗಳು, {pat}, ಅನ್ವಯಿಸುತ್ತವೆ.")
        assert not re.search(r"P\d+-S\d+", cleaned)
        assert ",," not in cleaned
        assert "()" not in cleaned

    rag_with_markers = {
        "recommended_case_category": "Criminal",
        "explanation": "Article 22 safeguards apply (P4-S2,P4-S3,P4-S4).",
        "suggested_action": "ವಕೀಲರನ್ನು ಸಂಪರ್ಕಿಸಿ, (P2-S1,P2-S3).",
        "disclaimer": "ಮಾಹಿತಿ ಮಾತ್ರ (P1-S1).",
        "articles": [
            {
                "article_number": "Article 22",
                "title": "Protection against arrest",
                "relevance_summary": "Right to counsel (P1-S1).",
            }
        ],
    }
    translated_kn_with_markers = (
        "ನಿಮ್ಮನ್ನು ಬಂಧಿಸಿದರೆ ಧಾರಾ 22 ರ ಹಕ್ಕುಗಳಿವೆ, (P4-S2,P4-S3,P4-S4), ಮತ್ತು (P1-S1) ಸಹ ಇದೆ."
    )

    with (
        patch("routers.voice_bridge.stage_3_translate_to_english", new=AsyncMock(return_value="What are my rights when arrested?")),
        patch("routers.voice_bridge.stage_4_translate_to_vernacular", new=AsyncMock(return_value=(translated_kn_with_markers, ["Article 22"]))),
        patch("routers.voice_bridge.query_rag_engine", new=AsyncMock(return_value=rag_with_markers)),
    ):
        res = client.post(
            "/api/v1/voice/ask",
            data={
                "source_language": "kn-IN",
                "browser_transcript": "ನನ್ನನ್ನು ಬಂಧಿಸಿದರೆ ನನಗೆ ಯಾವ ಹಕ್ಕುಗಳಿವೆ?",
            },
        )
        assert res.status_code == 200
        body = res.json()
        for field in (body["translated_explanation"], body["suggested_action"], body["disclaimer"]):
            assert not re.search(r"P\d+-S\d+", field)
            assert ",," not in field
            assert "()" not in field

    # Refusal payload in voice path also strips comma-separated markers after translation
    refusal_rag = {
        "recommended_case_category": "Criminal",
        "explanation": "No relevant statutory provision found (P1-S1).",
        "suggested_action": "ದಯವಿಟ್ಟು ಪ್ರಶ್ನೆಯನ್ನು ಸ್ಪಷ್ಟಪಡಿಸಿ (P2-S1,P2-S3).",
        "articles": [],
        "is_out_of_scope": True,
    }
    with (
        patch("routers.voice_bridge.stage_3_translate_to_english", new=AsyncMock(return_value="Arrest query")),
        patch("routers.voice_bridge.stage_4_translate_to_vernacular", new=AsyncMock(return_value=("ಯಾವುದೇ ನಿಯಮ ಸಿಗಲಿಲ್ಲ (P4-S2,P4-S3,P4-S4).", []))),
        patch("routers.voice_bridge.query_rag_engine", new=AsyncMock(return_value=refusal_rag)),
    ):
        res_refusal = client.post(
            "/api/v1/voice-query",
            json={"lang": "Kannada", "transcript": "ನನ್ನನ್ನು ಬಂಧಿಸಿದರೆ ನನಗೆ ಯಾವ ಹಕ್ಕುಗಳಿವೆ?"},
        )
        assert res_refusal.status_code == 200
        rbody = res_refusal.json()["rag_response"]
        assert not re.search(r"P\d+-S\d+", rbody["answer_text"])
        assert not re.search(r"P\d+-S\d+", rbody["suggested_action"])

