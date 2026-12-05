"""
NyayaConnect - Composite Orchestrator Router (Person 4: System Integration)
File: /backend/routers/orchestrator.py

Composite Endpoint:
  POST /api/v1/orchestrate/legal-assist

Flow:
  1. Accepts citizen legal inquiry in any supported Indian regional language.
  2. If non-English, translates query to English via Stage 3 translation adapter.
  3. Queries Person 3's ChromaDB RAG Engine (POST /api/v1/rag/ask) to obtain:
     - Constitutional Articles
     - recommended_case_category ('Civil', 'Consumer', or 'Criminal')
     - Plain-language legal explanation
  4. Translates explanation back to native language if needed, preserving citations.
  5. Queries Person 2's SQL database for top 3 verified lawyers in that exact category,
     sorted by transparent fee affordability. Truthful schema without fabricated data.
  6. Returns a single unified JSON payload to the frontend UI.
"""

import os
import time
import logging
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

try:
    from database import get_lawyers_by_category_db
    from routers.voice_bridge import (
        call_rag_ask,
        stage_3_translate_to_english,
        stage_4_translate_to_vernacular,
        strip_markers,
        SUPPORTED_LANGUAGES,
    )
except ImportError:
    from backend.database import get_lawyers_by_category_db
    from backend.routers.voice_bridge import (
        call_rag_ask,
        stage_3_translate_to_english,
        stage_4_translate_to_vernacular,
        strip_markers,
        SUPPORTED_LANGUAGES,
    )

logger = logging.getLogger("nyayaconnect.orchestrator")

router = APIRouter(prefix="/api/v1/orchestrate", tags=["Unified Orchestrator"])

RAG_SERVICE_URL = os.getenv("RAG_SERVICE_URL", "http://rag_service:8001/api/v1")
RAG_LOCAL_URL = os.getenv("RAG_LOCAL_URL", "http://127.0.0.1:8001/api/v1")

class LegalAssistRequest(BaseModel):
    query: str = Field(..., min_length=2, description="Legal question submitted by user")
    source_language: Optional[str] = Field("en-IN", description="Language of inquiry (e.g. kn-IN, hi-IN, en-IN)")
    user_location: Optional[str] = Field("Bengaluru, Karnataka", description="User city/state")
    chat_history: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Prior chat turns")

class ConstitutionalArticle(BaseModel):
    article_number: str
    part: Optional[str] = ""
    title: str
    relevance_summary: str
    exact_quote: Optional[str] = ""

class LawyerRecommendation(BaseModel):
    id: int
    name: str
    specialization: str
    bar_council_id: str
    experience_years: int
    consultation_fee: float
    full_case_estimate: float
    rating: float
    languages_spoken: List[str]
    location: str
    milestones: List[str]

class LegalAssistResponse(BaseModel):
    status: str
    query: str
    source_language: str
    translated_english_query: str
    category: str
    explanation: str
    constitutional_articles: List[ConstitutionalArticle]
    recommended_lawyers: List[LawyerRecommendation]
    urgency_level: str = "Low"
    consult_lawyer_immediately: bool = False
    suggested_action: str = ""
    disclaimer: str = ""
    prompt_injection_detected: bool = False
    is_out_of_scope: bool = False
    response_time_ms: float

def resolve_case_category(rag_category: Optional[str]) -> str:
    """
    Validates upstream RAG legal classification.
    Rejects missing or invalid categories with HTTP 502 rather than broad keyword guessing.
    """
    if rag_category and isinstance(rag_category, str) and rag_category.strip():
        cat = rag_category.strip().capitalize()
        if cat in ["Civil", "Consumer", "Criminal"]:
            return cat

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Upstream RAG service returned invalid or missing legal category: '{rag_category}'. Expected Civil, Consumer, or Criminal."
    )

async def query_rag_service(
    query_text: str, chat_history: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """Calls Person 3's RAG service POST /api/v1/rag/ask using unified timeout & no retry on 4xx/5xx."""
    return await call_rag_ask(query_text, chat_history=chat_history)

def _extract_articles_from_rag(rag_data: Dict[str, Any]) -> List[ConstitutionalArticle]:
    """Builds unified ConstitutionalArticle models preserving exact_quote & part alongside legacy keys."""
    rich_list = rag_data.get("cited_articles") or []
    legacy_list = rag_data.get("articles") or []
    out: List[ConstitutionalArticle] = []
    if rich_list:
        for idx, item in enumerate(rich_list):
            art = item.get("article") or item.get("article_number") or "Legal Provision"
            part = item.get("part") or ""
            quote = item.get("exact_quote") or item.get("excerpt") or item.get("relevance_summary") or ""
            legacy_title = legacy_list[idx].get("title") if idx < len(legacy_list) else ""
            out.append(ConstitutionalArticle(
                article_number=art,
                part=part,
                title=item.get("title") or legacy_title or part or art,
                relevance_summary=quote or f"Grounded provision under {art}",
                exact_quote=quote,
            ))
        return out

    for item in legacy_list:
        art = item.get("article_number") or item.get("article") or "Legal Provision"
        quote = item.get("exact_quote") or item.get("relevance_summary") or ""
        out.append(ConstitutionalArticle(
            article_number=art,
            part=item.get("part") or "",
            title=item.get("title") or art,
            relevance_summary=quote,
            exact_quote=quote,
        ))
    return out

@router.post("/legal-assist", response_model=LegalAssistResponse, summary="Composite Ask -> Classify -> Recommend Flow")
async def orchestrate_legal_assist(request: LegalAssistRequest):
    """
    Unified composite endpoint called by frontend.
    1. Validates and translates regional language queries before RAG lookup.
    2. Forwards multi-turn chat_history to RAG engine (25s budget) & preserves citations/urgency.
    3. Translates explanation back to native language preserving legal citations.
    4. Connects classified category to verified affordable lawyers in SQL database.
    """
    start_time = time.time()

    # Determine and validate language
    raw_lang = request.source_language or "en-IN"
    lang_code = "en-IN"
    if raw_lang in SUPPORTED_LANGUAGES:
        lang_code = raw_lang
    else:
        # Check by name prefix
        lower_lang = raw_lang.lower()
        for code, name in SUPPORTED_LANGUAGES.items():
            if name.lower() in lower_lang or code.split("-")[0] in lower_lang:
                lang_code = code
                break

    # 1. Translate regional queries before querying RAG engine
    english_query = request.query
    if not lang_code.startswith("en"):
        english_query = await stage_3_translate_to_english(request.query, lang_code)

    # 2. Query RAG microservice with English query + conversation history
    rag_data = await query_rag_service(english_query, chat_history=request.chat_history)
    raw_category = rag_data.get("recommended_case_category")
    category = resolve_case_category(raw_category)
    articles = _extract_articles_from_rag(rag_data)
    raw_explanation = rag_data.get("answer") or rag_data.get("explanation") or ""

    # 3. Translate explanation back to native language if non-English and strip markers uniformly
    final_explanation = raw_explanation
    if not lang_code.startswith("en"):
        final_explanation, _ = await stage_4_translate_to_vernacular(raw_explanation, lang_code)
    final_explanation = strip_markers(final_explanation or "")
    raw_action = rag_data.get("suggested_action") or ""
    if raw_action and not lang_code.startswith("en") and not any("\u0900" <= ch <= "\u0d7f" for ch in raw_action):
        try:
            raw_action, _ = await stage_4_translate_to_vernacular(raw_action, lang_code)
        except Exception:
            pass
    final_action = strip_markers(raw_action)
    final_disclaimer = strip_markers(rag_data.get("disclaimer") or "")

    # 4. Query SQL database for top 3 verified lawyers in this category
    try:
        lawyers = await get_lawyers_by_category_db(category)
        lawyer_models = [LawyerRecommendation(**l) for l in lawyers]
    except Exception as e:
        logger.error(f"Database error during lawyer orchestration: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database failed to retrieve verified lawyers: {str(e)}"
        )

    elapsed = round((time.time() - start_time) * 1000, 2)

    return LegalAssistResponse(
        status="success",
        query=request.query,
        source_language=lang_code,
        translated_english_query=english_query,
        category=category,
        explanation=final_explanation,
        constitutional_articles=articles,
        recommended_lawyers=lawyer_models,
        urgency_level=rag_data.get("urgency_level") or "Low",
        consult_lawyer_immediately=bool(rag_data.get("consult_lawyer_immediately")),
        suggested_action=final_action,
        disclaimer=final_disclaimer,
        prompt_injection_detected=bool(rag_data.get("prompt_injection_detected")),
        is_out_of_scope=bool(rag_data.get("is_out_of_scope")),
        response_time_ms=elapsed
    )
