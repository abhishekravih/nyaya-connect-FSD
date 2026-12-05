"""
NyayaConnect - Comprehensive Legal RAG Pipeline & API Test Suite
Validates schema adherence, category constraints, zero hallucination, word boundary classification, and caching.
"""

import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
try:
    from main import app
except ImportError:
    from rag_server import app
from vector_store import hybrid_retrieve, extract_exact_legal_references, matches_ref
from rag_chain import RAGLegalResponse, CitedArticle, classify_legal_domain, verify_grounded_response

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/v1/rag/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["vector_store"]["collection"] == "indian_legal_corpus"
    # Reviewer Requirement 8: Removed brittle total_chunks == 1030 assertion
    assert data["vector_store"]["total_chunks"] >= 1000
    assert data["vector_store"]["status"] == "connected"


def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"
    assert "endpoints" in data


def test_ask_article_22_detention():
    payload = {
        "query": "A citizen was kept in police custody for 36 hours without being produced before a magistrate. What does the Constitution say?",
        "top_k": 3
    }
    response = client.post("/api/v1/rag/ask", json=payload)
    assert response.status_code == 200
    data = response.json()

    # Validate Pydantic schema
    legal_resp = RAGLegalResponse(**data)
    assert legal_resp.recommended_case_category in ["Civil", "Consumer", "Criminal"]
    assert legal_resp.urgency_level in ["Low", "Medium", "High"]
    assert len(legal_resp.answer) > 20
    assert legal_resp.recommended_case_category == "Criminal"
    assert legal_resp.urgency_level == "High"
    assert legal_resp.consult_lawyer_immediately is True
    assert "disclaimer" in data and len(data["disclaimer"]) > 10
    assert any("Article 22" in getattr(art, "article", str(art)) for art in legal_resp.cited_articles)


def test_ask_article_14_equality():
    payload = {
        "query": "Can the government deny equality before law or equal protection of laws to a non-citizen?",
        "top_k": 3
    }
    response = client.post("/api/v1/rag/ask", json=payload)
    assert response.status_code == 200
    data = response.json()

    legal_resp = RAGLegalResponse(**data)
    assert legal_resp.recommended_case_category == "Civil"
    assert any("Article 14" in getattr(art, "article", str(art)) for art in legal_resp.cited_articles)


def test_ask_consumer_protection_query():
    """Reviewer Requirement 5: Consumer queries go through retrieval and LLM."""
    payload = {
        "query": "A customer bought an expensive television with a 2-year warranty that broke down in 1 month, and the seller refused repair or refund.",
        "top_k": 3
    }
    response = client.post("/api/v1/rag/ask", json=payload)
    assert response.status_code == 200
    data = response.json()

    legal_resp = RAGLegalResponse(**data)
    assert legal_resp.recommended_case_category == "Consumer"
    assert len(legal_resp.answer) > 30


def test_word_boundary_classifier_no_false_positives():
    """Reviewer Requirement 6: Ensure 'fir' does not falsely match 'first' or 'confirm'."""
    q_first = "This is my first time seeking guidance on property mutation in municipal records"
    cat1, _, _ = classify_legal_domain(q_first)
    assert cat1 != "Criminal", f"Query containing 'first' must not be classified as Criminal (got {cat1})"

    q_confirm = "Can you confirm if religious education is permitted in state institutions?"
    cat2, _, _ = classify_legal_domain(q_confirm)
    assert cat2 != "Criminal", f"Query containing 'confirm' must not be classified as Criminal (got {cat2})"

    q_fir = "The local police officer refused to register an FIR for violent theft"
    cat3, _, _ = classify_legal_domain(q_fir)
    assert cat3 == "Criminal", f"Query containing 'FIR' must be classified as Criminal (got {cat3})"


def test_query_caching_behavior():
    payload = {
        "query": "What does the Preamble of the Constitution of India declare?",
        "top_k": 2
    }
    # First request: computes and caches
    res1 = client.post("/api/v1/rag/ask", json=payload)
    assert res1.status_code == 200

    # Second request: served instantly from cache
    res2 = client.post("/api/v1/rag/ask", json=payload)
    assert res2.status_code == 200
    assert res1.json()["answer"] == res2.json()["answer"]


def test_hybrid_retrieval_exact_article_extraction():
    q1 = "Explain Article 21 to me"
    refs1 = extract_exact_legal_references(q1)
    assert "Article 21" in refs1

    q2 = "What are the remedies under Article 32?"
    refs2 = extract_exact_legal_references(q2)
    assert "Article 32" in refs2

    q3 = "What does the Preamble say?"
    refs3 = extract_exact_legal_references(q3)
    assert "Preamble" in refs3

    results = hybrid_retrieve("Article 21 right to life", top_k=2)
    assert len(results) > 0
    top_match = results[0]
    assert top_match["metadata"]["article_number"] == "Article 21"


def test_cross_encoder_reranker_integration():
    """Verify Cross-Encoder neural reranker scores are computed."""
    results = hybrid_retrieve("Can police detain an accused for more than 24 hours without magistrate?", top_k=3)
    assert len(results) > 0
    for doc in results:
        assert "rerank_score" in doc or "score" in doc
        assert doc["score"] >= 0.0


def test_multi_turn_chat_history_rewriting():
    """Contextual Query Rewriter resolves pronouns and follow-up turns."""
    payload = {
        "query": "Can I meet my lawyer during this time?",
        "chat_history": [
            {"role": "user", "content": "What are the rules regarding police detention under Article 22 and BNSS Section 35?"},
            {"role": "assistant", "content": "Under Article 22 and BNSS Section 35, an accused must be informed of the grounds of arrest."}
        ],
        "top_k": 3
    }
    response = client.post("/api/v1/rag/ask", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert len(data["answer"]) > 30
    # Must retrieve advocate / legal consultation rights (Article 22(1) or BNSS Section 38)
    ans_lower = data["answer"].lower()
    has_lawyer_context = any(term in ans_lower for term in ["advocate", "lawyer", "consult", "legal practitioner", "section 38", "section 37", "article 22"])
    assert has_lawyer_context, f"Response should contain lawyer/advocate consultation grounding, got: {data['answer'][:200]}"


def test_article_21_exact_match_does_not_boost_210_to_219():
    """
    Reviewer Requirement 1:
    Assert exact-matching logic prevents 'Article 21' queries from boosting Articles 210–219.
    """
    assert matches_ref("Article 21", ["Article 21"]) is True
    assert matches_ref("Article 21", ["Article 21A"]) is True
    assert matches_ref("Article 21", ["Article 21(1)"]) is True

    # Critical assertions: Articles 210 through 219 must NOT match Article 21
    for art_num in range(210, 220):
        assert matches_ref("Article 21", [f"Article {art_num}"]) is False, f"Article 21 matched Article {art_num}"

    # End-to-end retrieval check
    results = hybrid_retrieve("What are the core protections guaranteed by Article 21?", top_k=5)
    for r in results:
        art = r["metadata"].get("article_number", "")
        if any(f"Article {n}" in art for n in range(210, 220)):
            assert r.get("retrieval_type") != "exact_reference", f"Sub-article {art} was falsely given exact_reference boost!"


def test_statute_qualified_refs_no_collision():
    """
    Reviewer Requirement 1:
    Assert statute-qualified references prevent collision between CPA and BNSS sections.
    """
    assert matches_ref("BNSS Section 58", ["CPA 2019 Section 58"]) is False
    assert matches_ref("BNSS Section 58", ["BNSS 2023 Section 58"]) is True
    assert matches_ref("CPA Section 35", ["BNSS 2023 Section 35"]) is False
    assert matches_ref("CPA Section 35", ["CPA 2019 Section 35"]) is True


def test_strict_verifier_drops_ungrounded_citations():
    """
    Reviewer Requirement 2:
    Strict zero-hallucination verification: ungrounded citations are dropped,
    fabricated quotes are dropped, and valid quotes are preserved WITHOUT overwriting.
    """
    mock_docs = [
        {
            "text": "No person shall be deprived of his life or personal liberty except according to procedure established by law.",
            "metadata": {
                "article_number": "Article 21",
                "provisions": ["Article 21"],
                "source": "Constitution of India"
            }
        },
        {
            "text": "When any person is arrested and interrogated by the police, he shall be entitled to meet an advocate of his choice during interrogation.",
            "metadata": {
                "article_number": "BNSS 2023 Section 38",
                "provisions": ["BNSS 2023 Section 38", "BNSS Section 38"],
                "source": "Bharatiya Nagarik Suraksha Sanhita, 2023"
            }
        }
    ]

    valid_quote = "deprived of his life or personal liberty except according to procedure established by law"
    test_response = RAGLegalResponse(
        query="Test query",
        answer="Valid grounded answer",
        cited_articles=[
            # 1. Valid citation: provision in docs and verbatim quote in text
            CitedArticle(
                article="Article 21",
                part="Part III",
                exact_quote=valid_quote
            ),
            # 2. Fabricated quote: provision in docs, but quote is hallucinated
            CitedArticle(
                article="BNSS Section 38",
                part="Chapter V",
                exact_quote="Accused can have tea with police inspector whenever they wish."
            ),
            # 3. Fabricated provision: not in docs
            CitedArticle(
                article="Article 370",
                part="Part XXI",
                exact_quote="Special temporary provisions regarding state autonomy"
            )
        ],
        recommended_case_category="Criminal",
        urgency_level="High",
        suggested_action="Consult advocate"
    )

    verified_resp, dropped_count = verify_grounded_response(test_response, mock_docs)

    # Only 1 citation survived
    assert len(verified_resp.cited_articles) == 1
    assert dropped_count == 2
    assert verified_resp.dropped_citations_count == 2
    assert verified_resp.cited_articles[0].article == "Article 21"
    # Verifier MUST NOT overwrite quotes with doc_text[:120]
    assert verified_resp.cited_articles[0].exact_quote == valid_quote


def test_deterministic_sha256_cache_key():
    import hashlib
    import json
    hist = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "world"}]
    hist_repr = json.dumps(hist, sort_keys=True)
    hash1 = hashlib.sha256(hist_repr.encode("utf-8")).hexdigest()[:16]
    hash2 = hashlib.sha256(hist_repr.encode("utf-8")).hexdigest()[:16]
    assert hash1 == hash2
    assert len(hash1) == 16


def test_rate_limiter_blocks_burst():
    import time
    from main import _client_request_history, _rate_limit_lock
    test_ip = "testclient"
    with _rate_limit_lock:
        _client_request_history[test_ip] = [time.time()] * 65
    response = client.post("/api/v1/rag/ask", json={"query": "test query", "top_k": 1})
    assert response.status_code == 429
    assert "Rate limit exceeded" in response.json()["detail"]
    # Reset
    with _rate_limit_lock:
        _client_request_history.clear()


def test_prose_verifier_redacts_unretrieved_articles():
    """Extend citation verifier to answer prose so unretrieved Articles/Sections are stripped."""
    mock_docs = [
        {
            "text": "No person shall be deprived of his life or personal liberty except according to procedure established by law.",
            "metadata": {
                "article_number": "Article 21",
                "provisions": ["Article 21"],
                "source": "Constitution of India",
            },
        }
    ]
    valid_quote = "No person shall be deprived of his life or personal liberty except according to procedure established by law."
    resp = RAGLegalResponse(
        query="What is right to life?",
        answer="Under Article 21 and Article 999, life is protected alongside BNSS Section 777.",
        cited_articles=[CitedArticle(article="Article 21", part="Part III", exact_quote=valid_quote)],
        recommended_case_category="Civil",
        urgency_level="Low",
        suggested_action="Seek counsel",
    )
    verified, _ = verify_grounded_response(resp, mock_docs)
    assert "Article 21" in verified.answer
    assert "Article 999" not in verified.answer
    assert "Section 777" not in verified.answer
    assert verified.unverified_prose_refs_removed >= 2


def test_sentence_id_resolution_produces_verbatim_quote():
    """Sentence IDs selected by LLM materialize into exact verbatim quotes with zero dropped citations."""
    from rag_chain import _annotate_chunk_sentences, _finalize_llm_json
    body = "No person shall be deprived of his life or personal liberty except according to procedure established by law."
    _, sent_lookup = _annotate_chunk_sentences(1, body, ["Article 21"])
    assert "P1-S1" in sent_lookup
    state = {
        "clean_query": "What is Article 21?",
        "effective_query": "What is Article 21?",
        "retrieved_docs": [{
            "text": body,
            "metadata": {"article_number": "Article 21", "provisions": ["Article 21"], "source": "Constitution of India"},
        }],
        "sentence_lookup": sent_lookup,
    }
    raw_json = (
        '{"answer":"Under Article 21, personal liberty is protected.",'
        '"cited_articles":[{"article":"Article 21","part":"Part III","sentence_ids":["P1-S1"]}],'
        '"recommended_case_category":"Civil","urgency_level":"Low",'
        '"suggested_action":"File a petition","consult_lawyer_immediately":false}'
    )
    res = _finalize_llm_json(raw_json, state, generation_mode="groq-live")
    assert res.dropped_citations_count == 0
    assert len(res.cited_articles) == 1
    assert res.cited_articles[0].exact_quote == body


def test_sqlite_cache_ttl_and_readiness_non_blocking():
    """Verify SQLiteQueryCache expires entries past TTL and /health/ready works non-blockingly."""
    from main import SQLiteQueryCache
    cache = SQLiteQueryCache(db_path="test_ttl_cache.db", default_ttl_seconds=1)
    try:
        cache.set("ttl_test_key", {"answer": "fresh"})
        assert cache.get("ttl_test_key", ttl_seconds=60) == {"answer": "fresh"}
        assert cache.get("ttl_test_key", ttl_seconds=0) is None
    finally:
        if os.path.exists(cache.db_path):
            os.remove(cache.db_path)

    ready_res = client.get("/health/ready")
    assert ready_res.status_code == 200
    assert ready_res.json()["chunks_indexed"] >= 1400


def test_rag_stream_endpoint_emits_sse_frames():
    """Verify POST /api/v1/rag/ask/stream emits status, token, and done SSE events."""
    with client.stream("POST", "/api/v1/rag/ask/stream", json={"query": "What is Article 21?", "top_k": 2}) as res:
        assert res.status_code == 200
        assert "text/event-stream" in res.headers.get("content-type", "")
        raw_text = "".join(chunk for chunk in res.iter_text())
    assert "event: token" in raw_text
    assert "event: done" in raw_text
    assert "Article 21" in raw_text


def test_internal_service_key_enforced_when_configured(monkeypatch):
    """Verify POST /api/v1/rag/* enforces X-Internal-Service-Key when RAG_INTERNAL_API_KEY is set."""
    monkeypatch.setenv("RAG_INTERNAL_API_KEY", "secret-gateway-key")

    missing_res = client.post("/api/v1/rag/ask", json={"query": "What is Article 21?"})
    assert missing_res.status_code == 401

    wrong_res = client.post(
        "/api/v1/rag/ask",
        json={"query": "What is Article 21?"},
        headers={"X-Internal-Service-Key": "wrong-key"},
    )
    assert wrong_res.status_code == 401

    ok_res = client.post(
        "/api/v1/rag/ask",
        json={"query": "What is Article 21?"},
        headers={"X-Internal-Service-Key": "secret-gateway-key"},
    )
    assert ok_res.status_code == 200


def test_untrusted_x_forwarded_for_is_ignored_in_rate_limiter(monkeypatch):
    """Verify spoofed X-Forwarded-For headers from untrusted peers cannot bypass rate limiting."""
    import main as rag_main

    monkeypatch.delenv("RAG_INTERNAL_API_KEY", raising=False)
    monkeypatch.setattr(rag_main, "RATE_LIMIT_PER_MINUTE", 1)
    with rag_main._rate_limit_lock:
        rag_main._client_request_history.clear()

    first = client.post(
        "/api/v1/rag/ask",
        json={"query": "What is Article 21?"},
        headers={"X-Forwarded-For": "1.2.3.4"},
    )
    assert first.status_code == 200

    # Different spoofed IP from untrusted peer ('testclient') must still hit the same bucket -> 429
    second = client.post(
        "/api/v1/rag/ask",
        json={"query": "What is Article 19?"},
        headers={"X-Forwarded-For": "5.6.7.8"},
    )
    assert second.status_code == 429

    with rag_main._rate_limit_lock:
        rag_main._client_request_history.clear()

