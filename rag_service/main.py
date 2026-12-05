"""
NyayaConnect - Multi-Source Legal RAG Microservice (Person 3: AI & RAG Engine)
Canonical unified application with Persistent SQLite WAL Cache, Cross-Encoder Reranking,
Multi-Turn Chat History Rewriting, and Teammate Dual-Contract Compatibility.
"""

import os
import re
import hmac
import time
import json
import sqlite3
import hashlib
import asyncio
import threading
import logging
from contextlib import asynccontextmanager
from collections import defaultdict
from typing import List, Dict, Any, Optional, Tuple
from fastapi import FastAPI, HTTPException, status, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from starlette.responses import JSONResponse
from pydantic import BaseModel, Field

from rag_chain import (
    RAGLegalResponse,
    CORPUS_VERSION,
    PROMPT_VERSION,
    ask_constitutional_rag,
    stream_constitutional_rag,
    transcribe_audio_with_groq,
    MODEL_NAME,
    GROQ_MODEL,
    GROQ_GUARD_MODEL,
    GROQ_WHISPER_MODEL,
    _get_groq_key,
    _get_gemini_key,
)
import rag_chain as _rag_chain_mod
from vector_store import (
    get_collection,
    is_collection_ready,
    warmup_rag_engine,
    COLLECTION_NAME,
    EMBED_MODEL_NAME,
    RERANKER_MODEL_NAME,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("nyayaconnect.rag_service")


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Preheats Chroma collection, BM25 index, embeddings, and CrossEncoder before readiness opens."""
    try:
        stats = await asyncio.to_thread(warmup_rag_engine)
        logger.info(
            f"RAG warmup ready: {stats['indexed_chunks']} indexed chunks, "
            f"{stats['bm25_chunks']} BM25 docs, reranker={stats['reranker_loaded']}"
        )
    except Exception as exc:
        logger.warning(f"RAG warmup deferred ({exc})")
    yield
    if _rag_chain_mod._http_client is not None:
        try:
            _rag_chain_mod._http_client.close()
        except Exception:
            pass


app = FastAPI(
    title="NyayaConnect Legal RAG Engine",
    description="Multi-Source Legal Intelligence Engine with Neural Reranking and Multi-Turn Context (Constitution, CPA, BNSS, BNS, RTI, Precedents)",
    version="2.0.0",
    lifespan=lifespan,
)

# Reviewer Requirement 7: Restrict CORS to authorized frontend & orchestration origins
ALLOWED_ORIGINS = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000,http://localhost:8001,http://127.0.0.1:8001"
).split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Rate limiting, trusted proxy, internal service auth & Request Timeout
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30.0"))
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
TRUSTED_PROXY_IPS = {
    ip.strip()
    for ip in os.getenv("TRUSTED_PROXY_IPS", "127.0.0.1,::1").split(",")
    if ip.strip()
}
_client_request_history: Dict[str, List[float]] = defaultdict(list)
_rate_limit_lock = threading.Lock()


@app.middleware("http")
async def rate_limit_and_timeout_middleware(request: Request, call_next):
    # Enforce internal service key on protected RAG POST routes when configured
    expected_internal_key = os.getenv("RAG_INTERNAL_API_KEY", "").strip()
    if (
        expected_internal_key
        and request.method == "POST"
        and request.url.path.startswith("/api/v1/rag/")
    ):
        provided = request.headers.get("x-internal-service-key", "").strip()
        if not provided or not hmac.compare_digest(provided, expected_internal_key):
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Unauthorized: missing or invalid X-Internal-Service-Key."},
            )

    # Rate limit (60 requests/minute per client IP; trust X-Forwarded-For only from trusted proxies)
    peer_ip = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for", "").strip()
    client_ip = (
        forwarded_for.split(",")[0].strip()
        if (forwarded_for and peer_ip in TRUSTED_PROXY_IPS)
        else peer_ip
    )
    now = time.time()
    
    if request.url.path.startswith("/api/v1/rag/ask"):
        with _rate_limit_lock:
            history = [t for t in _client_request_history[client_ip] if now - t < 60.0]
            if len(history) >= RATE_LIMIT_PER_MINUTE:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": f"Rate limit exceeded: maximum {RATE_LIMIT_PER_MINUTE} requests per minute."}
                )
            history.append(now)
            _client_request_history[client_ip] = history

    # Reviewer Item 7: Request processing timeout (30 seconds)
    try:
        return await asyncio.wait_for(call_next(request), timeout=REQUEST_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.error(f"Request timeout after {REQUEST_TIMEOUT_SECONDS}s for {request.url.path}")
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content={"detail": f"Request processing timed out after {REQUEST_TIMEOUT_SECONDS} seconds."}
        )


# ==========================================
# Persistent SQLite WAL Query Cache (with TTL)
# ==========================================
DEFAULT_CACHE_TTL_SECONDS = int(os.getenv("RAG_CACHE_TTL_SECONDS", "86400"))


class SQLiteQueryCache:
    """
    Thread-safe, multi-worker persistent query cache with TTL expiration.
    Survives restarts via SQLite WAL while expiring stale entries automatically.
    """
    def __init__(self, db_path: str = "rag_query_cache.db", default_ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS):
        self.db_path = os.path.join(os.path.dirname(__file__), db_path)
        self.default_ttl_seconds = default_ttl_seconds
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS query_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    hits INTEGER DEFAULT 1
                )
            """)
            conn.commit()

    def get(self, cache_key: str, ttl_seconds: Optional[int] = None) -> Optional[Dict[str, Any]]:
        ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT payload, hits, created_at FROM query_cache WHERE cache_key = ?",
                    (cache_key,),
                )
                row = cur.fetchone()
                if row:
                    payload_raw, _hits, created_at = row
                    if ttl >= 0 and (time.time() - float(created_at or 0)) > ttl:
                        conn.execute("DELETE FROM query_cache WHERE cache_key = ?", (cache_key,))
                        conn.commit()
                        return None
                    conn.execute("UPDATE query_cache SET hits = hits + 1 WHERE cache_key = ?", (cache_key,))
                    conn.commit()
                    return json.loads(payload_raw)
        except Exception as e:
            logger.warning(f"SQLite cache read notice: {e}")
        return None

    def set(self, cache_key: str, payload: Dict[str, Any]):
        try:
            with self._get_conn() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO query_cache (cache_key, payload, created_at, hits)
                    VALUES (?, ?, ?, COALESCE((SELECT hits + 1 FROM query_cache WHERE cache_key = ?), 1))
                """, (cache_key, json.dumps(payload, ensure_ascii=False), time.time(), cache_key))
                conn.commit()
        except Exception as e:
            logger.warning(f"SQLite cache write notice: {e}")

    def count(self) -> int:
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM query_cache")
                return cur.fetchone()[0]
        except Exception:
            return 0


_CACHE = SQLiteQueryCache()


# ==========================================
# Request & Response Contracts
# ==========================================
class AskRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=2,
        max_length=1500,
        description="The citizen or paralegal legal query (max 1500 characters)",
        json_schema_extra={"example": "A citizen was kept in police custody for 36 hours without being produced before a magistrate."}
    )
    language: Optional[str] = Field(default="en", description="Preferred language code (e.g. 'en', 'hi')")
    chat_history: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list,
        description="Prior conversation history turns for multi-turn contextual query rewriting"
    )
    top_k: Optional[int] = Field(
        default=4,
        ge=1,
        le=10,
        description="Number of legal provisions to retrieve"
    )


class ArticleCitation(BaseModel):
    article_number: str
    title: str
    relevance_summary: str


class RichCitedArticle(BaseModel):
    article: str
    part: Optional[str] = ""
    exact_quote: Optional[str] = ""


class ComprehensiveRAGResponse(BaseModel):
    query: str
    answer: str
    explanation: str  # Teammate alias for backend/routers/orchestrator.py
    cited_articles: List[RichCitedArticle]  # Section 4 Blueprint schema
    articles: List[ArticleCitation]  # Orchestrator schema
    recommended_case_category: str
    urgency_level: str
    suggested_action: str
    consult_lawyer_immediately: bool = False
    prompt_injection_detected: bool = False
    is_out_of_scope: bool = False
    is_greeting: bool = False
    disclaimer: str = "This platform provides legal literacy and informational guidance, not formal legal advice. Consult a verified advocate for statutory litigation."
    execution_time_seconds: Optional[float] = 0.0


# ==========================================
# Endpoints
# ==========================================
@app.get("/", tags=["Root"])
def root():
    return {
        "status": "online",
        "service": "NyayaConnect Canonical Legal RAG Engine",
        "version": "2.0.0",
        "endpoints": {
            "ask": "POST /api/v1/rag/ask",
            "ask_stream": "POST /api/v1/rag/ask/stream",
            "transcribe": "POST /api/v1/rag/transcribe",
            "health": "GET /api/v1/rag/health",
            "docker_health": "GET /health",
            "docs": "/docs"
        }
    }




@app.get("/health", tags=["Health"])
@app.get("/health/live", tags=["Health"])
def docker_health():
    """Liveness probe indicating process is up."""
    return {"status": "healthy"}


@app.get("/health/ready", tags=["Health"])
def readiness_probe():
    """
    Readiness probe for Docker Compose and Kubernetes orchestration.
    Lightweight non-blocking check: verifies collection exists and is populated
    without triggering index construction during health probes.
    """
    try:
        ready, count = is_collection_ready()
        if not ready:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "collection": COLLECTION_NAME, "chunks_indexed": count}
            )
        return {
            "status": "ready",
            "collection": COLLECTION_NAME,
            "chunks_indexed": count
        }
    except Exception as e:
        logger.error(f"RAG readiness probe failed: {e}")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "error": str(e)}
        )


@app.get("/api/v1/rag/health", tags=["Health"])
def rag_health_check():
    """Detailed microservice health check exposing vector store, reranker, and cache status."""
    try:
        col = get_collection()
        total_chunks = col.count()
    except Exception as e:
        total_chunks = f"Error: {str(e)}"

    groq_configured = bool(_get_groq_key())
    gemini_configured = bool(_get_gemini_key())
    api_key_configured = groq_configured or gemini_configured
    active_model = GROQ_MODEL if groq_configured else MODEL_NAME
    active_mode = (
        "groq-live"
        if groq_configured
        else ("gemini-live" if gemini_configured else "grounded-offline-fallback")
    )

    return {
        "status": "healthy",
        "service": "NyayaConnect Canonical Legal RAG Engine",
        "version": "2.0.0",
        "vector_store": {
            "collection": COLLECTION_NAME,
            "total_chunks": total_chunks,
            "embedding_model": EMBED_MODEL_NAME,
            "reranker_model": RERANKER_MODEL_NAME,
            "status": "connected"
        },
        "llm_engine": {
            "model": active_model,
            "guard_model": GROQ_GUARD_MODEL if groq_configured else None,
            "whisper_model": GROQ_WHISPER_MODEL if groq_configured else None,
            "provider": "groq" if groq_configured else ("gemini" if gemini_configured else "offline"),
            "api_key_present": api_key_configured,
            "mode": active_mode
        },
        "cache": {
            "type": "SQLite_WAL_Persistent",
            "cached_entries": _CACHE.count()
        }
    }


def _build_cache_context(request: AskRequest) -> Tuple[str, List[Dict[str, Any]], str, str]:
    clean_query = request.query.strip()
    bounded_history = (request.chat_history or [])[-6:]
    active_mode = (
        "groq"
        if _get_groq_key()
        else ("gemini" if _get_gemini_key() else "offline")
    )
    hist_repr = json.dumps(bounded_history, sort_keys=True) if bounded_history else ""
    hist_hash = hashlib.sha256(hist_repr.encode("utf-8")).hexdigest()[:16]
    VERIFIER_VERSION = "v10"
    cache_key = (
        f"v6_{CORPUS_VERSION}_{PROMPT_VERSION}_{VERIFIER_VERSION}_{active_mode}_"
        f"{request.language}_{clean_query.lower()}_{request.top_k}_{hist_hash}"
    )
    return clean_query, bounded_history, active_mode, cache_key


def _format_comprehensive_payload(
    response: RAGLegalResponse, clean_query: str, elapsed: float
) -> Dict[str, Any]:
    from rag_chain import strip_markers

    rich_cited: List[RichCitedArticle] = []
    simple_articles: List[ArticleCitation] = []
    for c in response.cited_articles:
        art_str = (getattr(c, "article", None) or str(c)) if c else "Legal Provision"
        part_str = getattr(c, "part", None) or "Legal Provision"
        quote_str = strip_markers(getattr(c, "exact_quote", None) or "")
        rich_cited.append(RichCitedArticle(article=art_str, part=part_str, exact_quote=quote_str))
        simple_articles.append(
            ArticleCitation(
                article_number=art_str,
                title=part_str,
                relevance_summary=quote_str or f"Grounded provision under {art_str}",
            )
        )
    clean_answer = strip_markers(response.answer)
    clean_action = strip_markers(response.suggested_action)
    return {
        "query": response.query or clean_query,
        "answer": clean_answer,
        "explanation": clean_answer,
        "cited_articles": [r.model_dump() for r in rich_cited],
        "articles": [s.model_dump() for s in simple_articles],
        "recommended_case_category": response.recommended_case_category,
        "urgency_level": response.urgency_level,
        "suggested_action": clean_action,
        "consult_lawyer_immediately": response.consult_lawyer_immediately,
        "prompt_injection_detected": response.prompt_injection_detected,
        "is_out_of_scope": response.is_out_of_scope,
        "is_greeting": response.is_greeting,
        "disclaimer": strip_markers(response.disclaimer) if response.disclaimer else response.disclaimer,
        "execution_time_seconds": elapsed,
    }


def _strip_cached_payload_markers(payload: Dict[str, Any]) -> Dict[str, Any]:
    """BUG A: Final exit safety stripping on cached reads too."""
    from rag_chain import strip_markers

    out = dict(payload)
    if out.get("answer"):
        out["answer"] = strip_markers(out["answer"])
        out["explanation"] = out["answer"]
    if out.get("suggested_action"):
        out["suggested_action"] = strip_markers(out["suggested_action"])
    if out.get("disclaimer"):
        out["disclaimer"] = strip_markers(out["disclaimer"])
    return out


def _should_cache_response(response: RAGLegalResponse, active_mode: str) -> bool:
    """Only cache grounded non-refusal answers; never cache degraded offline fallbacks when live LLM failed."""
    if response.prompt_injection_detected or response.is_out_of_scope:
        return False
    if active_mode == "offline":
        return True
    return response.generation_mode in ("groq-live", "gemini-live")


@app.post("/api/v1/rag/ask", response_model=ComprehensiveRAGResponse, tags=["RAG"])
def ask_legal_question(request: AskRequest):
    """
    Production Hybrid Legal RAG pipeline:
    1. Versioned TTL cache lookup (corpus + prompt + provider + history hash).
    2. Contextual query rewriting (condense_query).
    3. Multi-source hybrid retrieval (BM25 + ChromaDB Cosine + Exact References).
    4. Neural Cross-Encoder Reranking (top 20 -> top 4).
    5. Compact LLM synthesis with extractive sentence IDs + code-level verification.
    6. Unified dual-schema response formatting.
    """
    clean_query, bounded_history, active_mode, cache_key = _build_cache_context(request)

    cached = _CACHE.get(cache_key)
    if cached:
        logger.info("[LANG_TRACE] /ask cache_hit language=%s", request.language)
        return ComprehensiveRAGResponse(**_strip_cached_payload_markers(cached))

    try:
        start_time = time.time()
        response: RAGLegalResponse = ask_constitutional_rag(
            query=clean_query,
            chat_history=bounded_history,
            top_k=request.top_k,
            language=request.language or "en",
        )
        elapsed = round(time.time() - start_time, 3)
        payload = _format_comprehensive_payload(response, clean_query, elapsed)

        if _should_cache_response(response, active_mode):
            _CACHE.set(cache_key, payload)
        return ComprehensiveRAGResponse(**payload)

    except Exception as exc:
        logger.error(f"RAG inference error: {exc}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Legal RAG pipeline inference failed: {str(exc)}"
        )


def _format_sse_event(event_name: str, data: Dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/v1/rag/ask/stream", tags=["RAG"])
async def ask_legal_question_stream(request: AskRequest):
    """
    Server-Sent Events (SSE) endpoint streaming live LLM tokens (`event: token`)
    followed by the verified structured payload (`event: done`).
    """
    clean_query, bounded_history, active_mode, cache_key = _build_cache_context(request)

    cached = _CACHE.get(cache_key)
    if cached:
        logger.info("[LANG_TRACE] /ask/stream cache_hit language=%s", request.language)
        safe_cached = _strip_cached_payload_markers(cached)
        async def _cached_stream():
            yield _format_sse_event("status", {"stage": "cache_hit", "message": "Retrieved verified answer"})
            yield _format_sse_event("token", {"delta": safe_cached.get("answer", "")})
            yield _format_sse_event("done", safe_cached)

        return StreamingResponse(
            _cached_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def _live_stream():
        start_time = time.time()
        gen = stream_constitutional_rag(
            query=clean_query,
            chat_history=bounded_history,
            top_k=request.top_k,
            language=request.language or "en",
        )
        sentinel = object()
        try:
            while True:
                item = await asyncio.to_thread(next, gen, sentinel)
                if item is sentinel:
                    break
                kind, value = item
                if kind == "status":
                    yield _format_sse_event("status", {"stage": "processing", "message": value})
                elif kind == "token":
                    yield _format_sse_event("token", {"delta": value})
                elif kind == "final":
                    elapsed = round(time.time() - start_time, 3)
                    logger.info("RAG /ask/stream served via path=%s", getattr(value, "generation_mode", active_mode))
                    payload = _format_comprehensive_payload(value, clean_query, elapsed)
                    if _should_cache_response(value, active_mode):
                        _CACHE.set(cache_key, payload)
                    yield _format_sse_event("done", payload)
        except Exception as exc:
            logger.error(f"RAG SSE streaming error: {exc}", exc_info=True)
            yield _format_sse_event("error", {"detail": str(exc)})

    return StreamingResponse(
        _live_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


MAX_AUDIO_BYTES = 10 * 1024 * 1024


@app.post("/api/v1/rag/transcribe", tags=["Voice"])
async def transcribe_voice_question(
    audio_file: Optional[UploadFile] = File(None, description="Recorded browser audio (WebM/WAV/MP3)"),
    language: str = Form("auto", description="Language code ('auto', 'en', 'hi', 'kn')"),
    browser_transcript: Optional[str] = Form(None, description="Optional browser Web Speech transcript"),
):
    """
    Transcribes recorded voice audio using Groq Whisper (`whisper-large-v3-turbo`),
    auto-detecting English, Hindi, or Kannada (falling back to English with a short notice
    for other languages), or using browser_transcript when Whisper is unavailable.
    """
    from rag_chain import _normalize_supported_lang

    audio_bytes = b""
    filename = "voice_query.webm"
    content_type = "audio/webm"

    if audio_file:
        filename = audio_file.filename or filename
        content_type = audio_file.content_type or content_type
        total = 0
        chunks: List[bytes] = []
        while True:
            chunk = await audio_file.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_AUDIO_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Audio file exceeds the 10MB upload limit.",
                )
            chunks.append(chunk)
        audio_bytes = b"".join(chunks)

    clean_browser = (browser_transcript or "").strip()
    lang_names = {"en": "English", "hi": "Hindi", "kn": "Kannada"}

    if audio_bytes and _get_groq_key():
        whisper_res = transcribe_audio_with_groq(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=content_type,
            language=language,
        )
        if isinstance(whisper_res, dict) and whisper_res.get("error"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=whisper_res["error"],
            )
        if isinstance(whisper_res, dict) and whisper_res.get("transcript"):
            det_code = whisper_res.get("language") or "en"
            return {
                "transcript": whisper_res["transcript"],
                "source": "groq_whisper",
                "language": det_code,
                "language_name": lang_names.get(det_code, "English"),
                "fallback_notice": whisper_res.get("fallback_notice"),
            }
        if isinstance(whisper_res, str) and whisper_res.strip():
            det_code, notice = _normalize_supported_lang(language)
            return {
                "transcript": whisper_res.strip(),
                "source": "groq_whisper",
                "language": det_code,
                "language_name": lang_names.get(det_code, "English"),
                "fallback_notice": notice,
            }

    if clean_browser:
        det_code, notice = _normalize_supported_lang(language)
        if not language or language.lower() in ("auto", "detect"):
            if re.search(r"[\u0900-\u097F]", clean_browser):
                det_code = "hi"
            elif re.search(r"[\u0C80-\u0CFF]", clean_browser):
                det_code = "kn"
            else:
                det_code = "en"
            notice = None
        return {
            "transcript": clean_browser,
            "source": "browser_web_speech",
            "language": det_code,
            "language_name": lang_names.get(det_code, "English"),
            "fallback_notice": notice,
        }

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Could not transcribe audio. Please speak clearly and try again, or type your question.",
    )


if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "0.0.0.0")
    # Reviewer Item 1 Fix: Default fallback to 8001 to prevent port collision with Person 4 backend on 8000
    port = int(os.getenv("PORT", 8001))
    logger.info(f"🚀 Starting NyayaConnect Canonical Legal RAG Engine on http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)
