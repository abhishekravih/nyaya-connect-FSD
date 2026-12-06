"""
NyayaConnect Marketplace Backend Service & Integration Hub (FastAPI)
Unified Backend integrating:
- Person 2: Relational SQL Database, Lawyer Directory, Smart Milestones, and JWT Auth
- Person 4: Vernacular Voice Pipeline, Composite Orchestrator, and Health Diagnostics
File: /backend/main.py
"""

import os
import sys

# Ensure current directory and parent directory are on PYTHONPATH
_current_dir = os.path.dirname(os.path.abspath(__file__))
if _current_dir not in sys.path:
    sys.path.insert(0, _current_dir)
_parent_dir = os.path.dirname(_current_dir)
if _parent_dir not in sys.path:
    sys.path.insert(0, _parent_dir)

import json
import logging
import httpx
from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("nyayaconnect.backend")

_translation_providers = [
    name for name in ("BHASHINI_API_KEY", "GOOGLE_TRANSLATE_API_KEY", "OPENAI_API_KEY")
    if os.getenv(name, "").strip()
]
if _translation_providers:
    logger.info(
        "Vernacular translation: ENABLED (provider=%s)",
        ", ".join(_translation_providers),
    )
else:
    logger.warning(
        "Vernacular translation: DISABLED (no BHASHINI_API_KEY, GOOGLE_TRANSLATE_API_KEY, or OPENAI_API_KEY set)"
    )

# Database setup (auto-creates tables on boot)
try:
    from database import engine, Base, check_db_health
except ImportError:
    from backend.database import engine, Base, check_db_health

import models
Base.metadata.create_all(bind=engine)

# Instantiate unified FastAPI application
app = FastAPI(
    title="NyayaConnect Marketplace API & Integration Hub",
    description="Unified API Gateway connecting Person 1 (Next.js), Person 2 (FastAPI Marketplace & DB), Person 3 (RAG AI), and Person 4 (DevOps & Voice)",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)

# -----------------------------------------------------------------------------
# Standardized CORS Middleware Configuration (Explicit Origins)
# -----------------------------------------------------------------------------
DEFAULT_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8001",
    "http://127.0.0.1:8001",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "https://nyayaconnect.vercel.app",
    "https://nyaya-connect-fsd.vercel.app",
    "https://nyayaconnect-gamma.vercel.app",
    "https://frontend-green-eight-2qqlhiuss3.vercel.app"
]
env_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
allowed_origins = list(set(DEFAULT_ORIGINS + env_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition", "Content-Type"]
)

# -----------------------------------------------------------------------------
# Include Routers (Person 2 Core Marketplace + Person 4 Integration Bridges)
# -----------------------------------------------------------------------------
try:
    from routers import auth, lawyers, bookings
    from routers.voice_bridge import router as voice_router
    from routers.orchestrator import router as orchestrator_router
except ImportError:
    from backend.routers import auth, lawyers, bookings
    from backend.routers.voice_bridge import router as voice_router
    from backend.routers.orchestrator import router as orchestrator_router

app.include_router(auth.router)
app.include_router(lawyers.router)
app.include_router(bookings.router)
app.include_router(voice_router)
app.include_router(orchestrator_router)

# Mount root aliases for Person 1 Next.js client compatibility (/bookings, /lawyers)
app.include_router(bookings.router, prefix="", include_in_schema=False)
app.include_router(lawyers.router, prefix="", include_in_schema=False)

# -----------------------------------------------------------------------------
# Frontend Compatibility Bridges for Person 1
# -----------------------------------------------------------------------------
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field

class LegalQuestionBridgeRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1500)
    lang: str = "English"
    chat_history: Optional[List[Dict[str, Any]]] = None

LANGUAGE_COMPAT_MAP = {
    "kannada": "kn-IN",
    "hindi": "hi-IN",
    "english": "en-IN",
}

def resolve_compat_language(lang_str: str) -> str:
    lower_lang = str(lang_str).lower().strip()
    for name, code in LANGUAGE_COMPAT_MAP.items():
        if name in lower_lang or code.lower() in lower_lang:
            return code
    return "en-IN"

@app.post("/api/v1/legal-question", tags=["Frontend Compatibility"])
@app.post("/legal-question", tags=["Frontend Compatibility"])
async def legal_question_compatibility(payload: LegalQuestionBridgeRequest):
    try:
        from routers.orchestrator import orchestrate_legal_assist, LegalAssistRequest
        from routers.voice_bridge import strip_markers
    except ImportError:
        from backend.routers.orchestrator import orchestrate_legal_assist, LegalAssistRequest
        from backend.routers.voice_bridge import strip_markers

    lang_code = resolve_compat_language(payload.lang)
    print(f"[LANG_TRACE] backend_compat query_lang={lang_code}")
    res = await orchestrate_legal_assist(LegalAssistRequest(
        query=payload.query,
        source_language=lang_code,
        chat_history=payload.chat_history or [],
    ))
    clean_explanation = strip_markers(res.explanation or "")
    clean_suggested = strip_markers(res.suggested_action or "") if res.suggested_action else res.suggested_action
    clean_disclaimer = strip_markers(res.disclaimer or "") if res.disclaimer else res.disclaimer
    cited_serialized = [
        {
            "article_number": a.article_number,
            "part": a.part,
            "title": a.title,
            "exact_quote": a.exact_quote or a.relevance_summary,
            "excerpt": a.exact_quote or a.relevance_summary,
            "relevance_summary": a.relevance_summary,
        }
        for a in res.constitutional_articles
    ]
    return {
        "answer_text": clean_explanation,
        "answer": clean_explanation,
        "cited_articles": cited_serialized,
        "recommended_category": res.category,
        "recommended_case_category": res.category,
        "urgency_level": res.urgency_level,
        "consult_lawyer_immediately": res.consult_lawyer_immediately,
        "suggested_action": clean_suggested,
        "disclaimer": clean_disclaimer,
        "prompt_injection_detected": res.prompt_injection_detected,
        "is_out_of_scope": res.is_out_of_scope,
        "recommended_lawyers": [l.model_dump() for l in res.recommended_lawyers],
    }


@app.post("/api/v1/legal-question/stream", tags=["Frontend Compatibility"])
@app.post("/legal-question/stream", tags=["Frontend Compatibility"])
async def legal_question_stream_proxy(payload: LegalQuestionBridgeRequest):
    """
    Canonical SSE streaming endpoint: browser -> backend -> private RAG service.
    Forwards status & token events live and enriches the final `done` frame with verified
    lawyers from SQLite/MySQL.
    """
    try:
        from routers.voice_bridge import (
            _rag_urls_for,
            _rag_internal_headers,
            stage_3_translate_to_english,
            stage_4_translate_to_vernacular,
            strip_markers,
        )
        from routers.orchestrator import _extract_articles_from_rag, resolve_case_category
        from database import get_lawyers_by_category_db
    except ImportError:
        from backend.routers.voice_bridge import (
            _rag_urls_for,
            _rag_internal_headers,
            stage_3_translate_to_english,
            stage_4_translate_to_vernacular,
            strip_markers,
        )
        from backend.routers.orchestrator import _extract_articles_from_rag, resolve_case_category
        from backend.database import get_lawyers_by_category_db

    lang_code = resolve_compat_language(payload.lang)
    short_lang = lang_code.split("-")[0] if lang_code else "en"
    logger.info("[LANG_TRACE] backend/stream payload.lang=%r -> lang_code=%s short_lang=%s", payload.lang, lang_code, short_lang)

    async def _sse_proxy():
        query_for_rag = payload.query
        if not lang_code.startswith("en"):
            try:
                query_for_rag = await stage_3_translate_to_english(payload.query, lang_code)
            except Exception:
                # Fall back to rag_service's built-in Groq Indic translation & vernacular synthesis
                query_for_rag = payload.query

        rag_payload = {
            "query": query_for_rag,
            "language": short_lang,
            "chat_history": (payload.chat_history or [])[-6:],
            "top_k": 4,
        }
        headers = _rag_internal_headers()
        stream_urls = _rag_urls_for("/rag/ask/stream")

        for idx, url in enumerate(stream_urls):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=4.0)) as client:
                    async with client.stream("POST", url, json=rag_payload, headers=headers) as res:
                        if res.status_code != 200:
                            err_body = (await res.aread()).decode("utf-8", errors="ignore")[:240]
                            yield f"event: error\ndata: {json.dumps({'detail': f'RAG error ({res.status_code}): {err_body}'})}\n\n"
                            return

                        buffer = ""
                        async for chunk in res.aiter_text():
                            buffer += chunk
                            parts = buffer.split("\n\n")
                            buffer = parts.pop()
                            for frame in parts:
                                if not frame.strip():
                                    continue
                                ev_name = "message"
                                data_lines = []
                                for ln in frame.splitlines():
                                    if ln.startswith("event:"):
                                        ev_name = ln[6:].strip()
                                    elif ln.startswith("data:"):
                                        data_lines.append(ln[5:].strip())
                                if ev_name == "token" and data_lines:
                                    try:
                                        tok_obj = json.loads("\n".join(data_lines))
                                        if isinstance(tok_obj, dict) and "delta" in tok_obj:
                                            tok_obj["delta"] = strip_markers(
                                                tok_obj.get("delta") or "",
                                                strip_edges=False,
                                            )
                                            yield f"event: token\ndata: {json.dumps(tok_obj, ensure_ascii=False)}\n\n"
                                            continue
                                    except Exception:
                                        pass
                                if ev_name != "done" or not data_lines:
                                    yield frame + "\n\n"
                                    continue

                                raw_done = json.loads("\n".join(data_lines))
                                category = resolve_case_category(raw_done.get("recommended_case_category") or "Civil")
                                answer_txt = strip_markers(raw_done.get("answer") or raw_done.get("explanation") or "")
                                action_txt = strip_markers(raw_done.get("suggested_action") or "")
                                disclaimer_txt = strip_markers(raw_done.get("disclaimer") or "")
                                if not lang_code.startswith("en"):
                                    # Only run gateway reverse translation if text is still Latin/English
                                    if answer_txt and not any("\u0900" <= ch <= "\u0d7f" for ch in answer_txt):
                                        try:
                                            answer_txt, _ = await stage_4_translate_to_vernacular(answer_txt, lang_code)
                                        except Exception:
                                            pass
                                    answer_txt = strip_markers(answer_txt)
                                    if action_txt and not any("\u0900" <= ch <= "\u0d7f" for ch in action_txt):
                                        try:
                                            action_txt, _ = await stage_4_translate_to_vernacular(action_txt, lang_code)
                                        except Exception:
                                            pass
                                    action_txt = strip_markers(action_txt)
                                try:
                                    lawyers = await get_lawyers_by_category_db(category)
                                except Exception:
                                    lawyers = []
                                articles = [a.model_dump() for a in _extract_articles_from_rag(raw_done)]
                                enriched = {
                                    "answer_text": answer_txt,
                                    "answer": answer_txt,
                                    "cited_articles": articles,
                                    "recommended_category": category,
                                    "recommended_case_category": category,
                                    "urgency_level": raw_done.get("urgency_level") or "Low",
                                    "consult_lawyer_immediately": bool(raw_done.get("consult_lawyer_immediately")),
                                    "suggested_action": action_txt,
                                    "disclaimer": disclaimer_txt,
                                    "prompt_injection_detected": bool(raw_done.get("prompt_injection_detected")),
                                    "is_out_of_scope": bool(raw_done.get("is_out_of_scope")),
                                    "is_greeting": bool(raw_done.get("is_greeting")),
                                    "execution_time_seconds": raw_done.get("execution_time_seconds"),
                                    "recommended_lawyers": lawyers,
                                }
                                yield f"event: done\ndata: {json.dumps(enriched, ensure_ascii=False)}\n\n"
                        return
            except httpx.ConnectError:
                if idx == 0 and len(stream_urls) > 1:
                    continue
                yield f"event: error\ndata: {json.dumps({'detail': 'RAG engine unreachable from backend gateway.'})}\n\n"
                return
            except Exception as exc:
                yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"
                return

    return StreamingResponse(
        _sse_proxy(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/v1/health/rag", tags=["Health & Diagnostics"])
async def health_rag_proxy():
    """Canonical RAG status probe routed through backend so browsers need no direct :8001 access."""
    try:
        from routers.voice_bridge import _rag_urls_for
    except ImportError:
        from backend.routers.voice_bridge import _rag_urls_for

    for url in _rag_urls_for("/rag/health"):
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(url)
            if res.status_code == 200:
                data = res.json()
                return {
                    "configured": True,
                    "connected": True,
                    "chunks": data.get("vector_store", {}).get("total_chunks"),
                    "mode": data.get("llm_engine", {}).get("mode", "rag"),
                }
        except Exception:
            continue
    return {"configured": True, "connected": False, "error": "RAG service unreachable"}

@app.post("/api/v1/voice-query", tags=["Frontend Compatibility"])
@app.post("/voice-query", tags=["Frontend Compatibility"])
async def voice_query_compatibility(payload: dict):
    try:
        from routers.voice_bridge import voice_ask_json_endpoint, VoiceAskJSONRequest, strip_markers
    except ImportError:
        from backend.routers.voice_bridge import voice_ask_json_endpoint, VoiceAskJSONRequest, strip_markers

    blob = payload.get("blob", "")
    lang = payload.get("lang", "English")
    transcript = payload.get("transcript") or payload.get("browser_transcript")
    lang_code = resolve_compat_language(lang)

    voice_res = await voice_ask_json_endpoint(VoiceAskJSONRequest(
        audio_base64=blob if isinstance(blob, str) and len(blob) > 0 else None,
        transcript=transcript if isinstance(transcript, str) and len(transcript.strip()) > 0 else None,
        source_language=lang_code
    ))
    res_dict = voice_res.model_dump()
    res_dict["transcript"] = voice_res.transcribed_vernacular_text
    clean_answer = strip_markers(voice_res.translated_explanation or voice_res.original_english_explanation or "")
    clean_action = strip_markers(voice_res.suggested_action or "")
    clean_disclaimer = strip_markers(voice_res.disclaimer or "")
    res_dict["translated_explanation"] = clean_answer
    res_dict["suggested_action"] = clean_action
    res_dict["disclaimer"] = clean_disclaimer
    res_dict["rag_response"] = {
        "answer_text": clean_answer,
        "cited_articles": [a.model_dump() for a in voice_res.constitutional_articles],
        "recommended_category": voice_res.recommended_case_category,
        "urgency_level": voice_res.urgency_level,
        "consult_lawyer_immediately": voice_res.consult_lawyer_immediately,
        "suggested_action": clean_action,
        "disclaimer": clean_disclaimer,
    }
    return res_dict

# -----------------------------------------------------------------------------
# Health Check & Gateway Diagnostics
# -----------------------------------------------------------------------------
@app.get("/health", tags=["Health & Diagnostics"])
@app.get("/health/live", tags=["Health & Diagnostics"])
@app.get("/api/v1/health", tags=["Health & Diagnostics"])
async def health_live():
    """Liveness probe: verifies process is alive and responding."""
    return {
        "status": "healthy",
        "service": "NyayaConnect Marketplace Backend",
        "port": int(os.getenv("PORT", "8000")),
        "sdg_alignment": "SDG 16: Peace, Justice, and Strong Institutions"
    }

@app.get("/health/ready", tags=["Health & Diagnostics"])
async def health_ready():
    """
    Readiness probe: actually checks connectivity to SQL database and RAG microservice.
    Returns HTTP 503 if any required dependency is unavailable.
    """
    db_ok, db_msg = check_db_health()

    rag_ok = False
    rag_url = os.getenv("RAG_SERVICE_URL", "http://rag_service:8001/api/v1")
    rag_local = os.getenv("RAG_LOCAL_URL", "http://127.0.0.1:8001/api/v1")

    for url in [rag_url.replace("/api/v1", "/health"), rag_local.replace("/api/v1", "/health"), "http://localhost:8001/health"]:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                res = await client.get(url)
                if res.status_code == 200:
                    rag_ok = True
                    break
        except Exception:
            continue

    all_ready = db_ok and rag_ok
    status_code = status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE

    return JSONResponse(
        status_code=status_code,
        content={
            "ready": all_ready,
            "database": {"status": "connected" if db_ok else "unreachable", "detail": db_msg},
            "rag_service": {"status": "connected" if rag_ok else "unreachable", "target": rag_url}
        }
    )

@app.get("/", tags=["Root"])
def root_index():
    return {
        "status": "healthy",
        "project": "NyayaConnect Full-Stack Legal Advisor",
        "service": "NyayaConnect Headless REST API & Gateway",
        "port": 8000,
        "docs": "/docs",
        "documentation": "/docs",
        "sdg_alignment": "SDG 16: Peace, Justice, and Strong Institutions",
        "endpoints": {
            "auth_register": "POST /api/v1/auth/register",
            "auth_login": "POST /api/v1/auth/login",
            "lawyers_list": "GET /api/v1/lawyers",
            "lawyers_detail": "GET /api/v1/lawyers/{lawyer_id}",
            "lawyers_recommend": "POST /api/v1/lawyers/recommend",
            "bookings_create": "POST /api/v1/bookings",
            "direct_booking": "POST /api/v1/lawyers/book",
            "dashboard_bookings": "GET /api/v1/lawyers/bookings",
            "milestone_update": "PATCH /api/v1/bookings/{booking_id}/milestones/{stage_no}",
            "vernacular_voice_ask": "POST /api/v1/voice/ask",
            "unified_orchestration": "POST /api/v1/orchestrate/legal-assist",
            "health_live": "GET /health/live",
            "health_ready": "GET /health/ready"
        }
    }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
