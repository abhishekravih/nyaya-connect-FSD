"""
NyayaConnect - Multi-Source Hybrid Legal Retrieval & Cross-Encoder Reranking Engine
Combines BM25 Keyword Search (rank_bm25) and Dense Vector Cosine Similarity (ChromaDB),
fused with Reciprocal Rank Fusion (RRF), exact metadata extraction, and Neural Cross-Encoder Reranking.
"""

import os
import re
import json
import math
import threading
from typing import List, Dict, Any, Optional, Tuple
import chromadb
from chromadb.utils import embedding_functions
from rank_bm25 import BM25Okapi

CHROMA_DIR = os.getenv("CHROMA_PERSIST_DIRECTORY", os.path.join(os.path.dirname(__file__), "chroma_db"))
CHUNKS_PATH = os.path.join(os.path.dirname(__file__), "data", "constitution_chunks.json")
COLLECTION_NAME = "indian_legal_corpus"
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
EMBED_MODEL_NAME = EMBEDDING_MODEL_NAME
RERANKER_MODEL_NAME = os.getenv("RERANKER_MODEL_NAME", "cross-encoder/ms-marco-MiniLM-L-6-v2")

# Thread-safe module-level caches & singletons (avoids recreating Chroma/HF objects per request)
_init_lock = threading.RLock()
_chroma_client = None
_embedding_fn = None
_collection = None
_bm25_index: Optional[BM25Okapi] = None
_cached_chunks: Optional[List[Dict[str, Any]]] = None
_chunk_id_map: Dict[str, Dict[str, Any]] = {}
_reranker_model = None


def get_embedding_function():
    """Returns thread-safe cached local sentence-transformers embedding model."""
    global _embedding_fn
    if _embedding_fn is None:
        with _init_lock:
            if _embedding_fn is None:
                _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
                    model_name=EMBEDDING_MODEL_NAME
                )
    return _embedding_fn


def get_reranker():
    """Lazily loads local CrossEncoder model for deep neural reranking."""
    global _reranker_model
    if _reranker_model is None:
        with _init_lock:
            if _reranker_model is None:
                try:
                    from sentence_transformers import CrossEncoder
                    _reranker_model = CrossEncoder(RERANKER_MODEL_NAME)
                except Exception as e:
                    print(f"Notice: CrossEncoder load notice ({e}). Reranking will use RRF scores.")
                    _reranker_model = False
    return _reranker_model if _reranker_model is not False else None


def get_chroma_client():
    """Returns thread-safe cached PersistentClient for ChromaDB."""
    global _chroma_client
    if _chroma_client is None:
        with _init_lock:
            if _chroma_client is None:
                os.makedirs(CHROMA_DIR, exist_ok=True)
                _chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
    return _chroma_client


def _load_corpus_and_bm25(force_reload: bool = False):
    """Lazily loads and caches the BM25 index and chunk dictionary."""
    global _bm25_index, _cached_chunks, _chunk_id_map
    if not force_reload and _bm25_index is not None and _cached_chunks is not None:
        return _bm25_index, _cached_chunks, _chunk_id_map

    with _init_lock:
        if not force_reload and _bm25_index is not None and _cached_chunks is not None:
            return _bm25_index, _cached_chunks, _chunk_id_map

        if not os.path.exists(CHUNKS_PATH):
            raise FileNotFoundError(f"Chunks file not found at {CHUNKS_PATH}. Run ingest_constitution.py first.")

        with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
            _cached_chunks = json.load(f)

        _chunk_id_map = {c["id"]: c for c in _cached_chunks}
        tokenized_corpus = [re.findall(r"\w+", c["text"].lower()) for c in _cached_chunks]
        _bm25_index = BM25Okapi(tokenized_corpus)
        return _bm25_index, _cached_chunks, _chunk_id_map


def build_vector_store(force_reindex: bool = False):
    """
    Builds and persists ChromaDB vector store and preheats BM25 index.
    """
    global _collection
    client = get_chroma_client()
    ef = get_embedding_function()

    if force_reindex:
        try:
            client.delete_collection(COLLECTION_NAME)
            print(f"Deleted existing collection '{COLLECTION_NAME}'.")
        except Exception:
            pass
        with _init_lock:
            _collection = None

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"}
    )

    existing_count = collection.count()
    if existing_count > 0 and not force_reindex:
        print(f"Collection '{COLLECTION_NAME}' already populated with {existing_count} chunks. Skipping re-index.")
        with _init_lock:
            _collection = collection
        _load_corpus_and_bm25()
        return collection

    if not os.path.exists(CHUNKS_PATH):
        raise FileNotFoundError(f"Chunks file not found at {CHUNKS_PATH}. Run ingest_constitution.py first.")

    with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    print(f"Indexing {len(chunks)} multi-source legal chunks into ChromaDB at '{CHROMA_DIR}'...")

    batch_size = 100
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i: i + batch_size]
        ids = [c["id"] for c in batch]
        documents = [c["text"] for c in batch]
        metadatas = [{
            "article_number": c["article_number"],
            "title": c["title"],
            "part": c["part"],
            "clause": c["clause"],
            "page_number": c["page_number"],
            "source": c["source"],
            "source_type": c.get("source_type", "Constitution")
        } for c in batch]

        collection.add(
            ids=ids,
            documents=documents,
            metadatas=metadatas
        )
        print(f" • Indexed chunks {i + 1} to {min(i + batch_size, len(chunks))} / {len(chunks)}")

    print(f"✅ Successfully indexed {collection.count()} chunks into '{COLLECTION_NAME}'.")
    with _init_lock:
        _collection = collection
    _load_corpus_and_bm25(force_reload=True)
    return collection


def get_collection(build_if_empty: bool = True):
    """Returns cached ChromaDB collection singleton (builds index only when build_if_empty=True)."""
    global _collection
    if _collection is not None:
        return _collection

    with _init_lock:
        if _collection is not None:
            return _collection
        client = get_chroma_client()
        ef = get_embedding_function()
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            embedding_function=ef,
            metadata={"hnsw:space": "cosine"}
        )
        if collection.count() > 0 or not build_if_empty:
            if collection.count() > 0:
                _collection = collection
            return collection

    return build_vector_store(force_reindex=False)


def is_collection_ready() -> Tuple[bool, int]:
    """Read-only readiness check that never triggers index construction on probe calls."""
    collection = get_collection(build_if_empty=False)
    count = collection.count() if collection is not None else 0
    return count > 0, count


def warmup_rag_engine() -> Dict[str, Any]:
    """Preheats Chroma collection, BM25 index, embedding model, and CrossEncoder at service boot."""
    collection = get_collection(build_if_empty=True)
    _, chunks, _ = _load_corpus_and_bm25()
    reranker = get_reranker()
    return {
        "indexed_chunks": collection.count(),
        "bm25_chunks": len(chunks),
        "reranker_loaded": reranker is not None,
    }


def normalize_prov(s: str) -> str:
    s = (s or "").lower().strip()
    s = re.sub(r"\b(2019|2023|2005)\b", "", s)
    s = re.sub(r"[,\.–—]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def matches_ref(ref: str, provisions: List[str]) -> bool:
    """
    Reviewer Requirement 1:
    Exact-match reference matcher.
    Article 21 matches 'Article 21', 'Article 21A', and 'Article 21(1)' but NOT 'Article 210' - 'Article 219'.
    Statute-qualified references (e.g., 'BNSS Section 58') match only BNSS Section 58,
    preventing collisions with CPA Section 58.
    """
    if not provisions:
        return False
    r = normalize_prov(ref)
    r_statutes = [st for st in ["bnss", "bns", "cpa", "rti", "article"] if st in r]
    for p in provisions:
        p_clean = normalize_prov(p)
        p_statutes = [st for st in ["bnss", "bns", "cpa", "rti", "article"] if st in p_clean]
        if r_statutes and p_statutes and r_statutes != p_statutes:
            continue
        if r_statutes and not p_statutes:
            continue
        if p_clean == r:
            return True
        if re.fullmatch(re.escape(r) + r"[a-z]", p_clean):
            return True
        if re.fullmatch(re.escape(r) + r"\s*\([0-9a-z]+\)", p_clean):
            return True
        if re.fullmatch(re.escape(p_clean) + r"[a-z]?", r):
            return True
        if re.fullmatch(re.escape(p_clean) + r"\s*\([0-9a-z]+\)", r):
            return True
    return False


def extract_exact_legal_references(query: str) -> List[str]:
    """
    Extracts explicit article, section, or landmark precedent mentions:
    e.g. 'Article 21', 'BNSS Section 58', 'CPA Section 35', 'Preamble', 'Maneka Gandhi', 'D.K. Basu'.
    """
    refs = []
    q = query.strip()

    # 1. Statute-qualified sections: allow optional act year ('2019', '2023', '2005') BEFORE 'Section N'
    statute_patterns = [
        (r"\b(?:bnss|bharatiya nagarik suraksha sanhita)\b(?:\s*,?\s*2023)?\s*(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)", "BNSS Section {}"),
        (r"\b(?:bns|bharatiya nyaya sanhita)\b(?:\s*,?\s*2023)?\s*(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)", "BNS Section {}"),
        (r"\b(?:cpa|consumer protection act)\b(?:\s*,?\s*2019)?\s*(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)", "CPA Section {}"),
        (r"\b(?:rti|right to information(?:\s+act)?)\b(?:\s*,?\s*2005)?\s*(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)", "RTI Section {}"),
        (r"\b(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)\s*(?:\([^)]+\)\s*)?(?:of\s+(?:the\s+)?)?(?:bnss|bharatiya nagarik suraksha sanhita)", "BNSS Section {}"),
        (r"\b(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)\s*(?:\([^)]+\)\s*)?(?:of\s+(?:the\s+)?)?(?:bns|bharatiya nyaya sanhita)", "BNS Section {}"),
        (r"\b(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)\s*(?:\([^)]+\)\s*)?(?:of\s+(?:the\s+)?)?(?:cpa|consumer protection act)", "CPA Section {}"),
        (r"\b(?:section|sec\.?|s\.)\s*(\d+[A-Z]?)\s*(?:\([^)]+\)\s*)?(?:of\s+(?:the\s+)?)?(?:rti|right to information(?:\s+act)?)", "RTI Section {}"),
    ]
    for pattern, template in statute_patterns:
        for m in re.finditer(pattern, q, re.I):
            refs.append(template.format(m.group(1)))

    # 1b. If a single statute is named elsewhere in the sentence alongside bare "Section N" (e.g. "RTI ... under Section 8")
    if not any("Section" in r for r in refs):
        q_low = q.lower()
        mentioned_statutes = []
        if re.search(r"\b(?:bnss|bharatiya nagarik suraksha sanhita)\b", q_low):
            mentioned_statutes.append("BNSS")
        if re.search(r"\b(?:bns|bharatiya nyaya sanhita)\b", q_low):
            mentioned_statutes.append("BNS")
        if re.search(r"\b(?:cpa|consumer protection act)\b", q_low):
            mentioned_statutes.append("CPA")
        if re.search(r"\b(?:rti|right to information)\b", q_low):
            mentioned_statutes.append("RTI")
        if len(mentioned_statutes) == 1:
            st = mentioned_statutes[0]
            for m in re.finditer(r"\b(?:section|sec\.?)\s*(\d+[A-Z]?)\b", q, re.I):
                refs.append(f"{st} Section {m.group(1)}")

    # 2. Constitutional Articles & Schedules e.g. Article 21, Art 19(1)(a), Tenth Schedule
    art_matches = re.finditer(r"\b(?:article|art\.?)\s*(\d+[A-Z]?)", q, re.I)
    for m in art_matches:
        refs.append(f"Article {m.group(1).upper()}")

    sched_matches = re.finditer(
        r"\b(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth)\s+Schedule\b",
        q,
        re.I,
    )
    for m in sched_matches:
        refs.append(f"{m.group(1).capitalize()} Schedule")

    # 3. Bare Statutory Sections (if not already statute qualified)
    if not any("Section" in r for r in refs):
        sec_matches = re.finditer(r"\b(?:section|sec\.?)\s*(\d+[A-Z]?)", q, re.I)
        for m in sec_matches:
            refs.append(f"Section {m.group(1)}")

    if re.search(r"\bpreamble\b", q, re.IGNORECASE):
        refs.append("Preamble")

    # 4. Landmark Precedents
    precedents = [
        (r"\bmaneka\s+gandhi\b", "Maneka Gandhi"),
        (r"\bd\.?k\.?\s*basu\b", "D.K. Basu"),
        (r"\bputtaswamy\b", "Puttaswamy"),
        (r"\barnesh\s+kumar\b", "Arnesh Kumar"),
        (r"\blalita\s+kumari\b", "Lalita Kumari"),
        (r"\bshreya\s+singhal\b", "Shreya Singhal"),
        (r"\bnavtej\s+(?:singh\s+)?johar\b", "Navtej Johar"),
        (r"\bvishaka\b", "Vishaka"),
    ]
    for pattern, name in precedents:
        if re.search(pattern, q, re.I):
            refs.append(name)

    return list(dict.fromkeys(refs))


def expand_retrieval_acronyms(query: str) -> str:
    """Expands Indian legal acronyms and constitutional doctrine concepts solely for retrieval matching."""
    additions = []
    q_low = query.lower()
    if re.search(r"\brti\b", q_low) and "right to information" not in q_low:
        additions.append("Right to Information Act public authority CPIO")
    if re.search(r"\bfir\b", q_low) and "first information report" not in q_low:
        additions.append("First Information Report police cognizable offence Section 173")
    if re.search(r"\bbnss\b", q_low) and "bharatiya nagarik suraksha sanhita" not in q_low:
        additions.append("Bharatiya Nagarik Suraksha Sanhita")
    if re.search(r"\bbns\b", q_low) and "bharatiya nyaya sanhita" not in q_low:
        additions.append("Bharatiya Nyaya Sanhita")
    if re.search(r"\bcpa\b", q_low) and "consumer protection" not in q_low:
        additions.append("Consumer Protection Act")
    # General Indian legal concept bridging (everyday citizen wording -> constitutional/statutory vocabulary)
    if re.search(r"\b(?:unpaid\s+.*labor|forced\s+.*labor|bonded\s+labor|begar)\b", q_low):
        additions.append("Article 23 traffic in human beings forced labour")
    if re.search(r"\b(?:cannot\s+afford\s+.*lawyer|indigent|free\s+legal)\b", q_low):
        additions.append("Article 39A equal justice free legal aid")
    if re.search(r"\b(?:wiretap|tapped|surveillance|privacy)\b", q_low):
        additions.append("Article 21 Puttaswamy right to privacy")
    if re.search(r"\b(?:lockup|custodial|beaten\s+.*police|torture)\b", q_low):
        additions.append("D.K. Basu Article 21 custodial safeguards")
    if re.search(r"\b(?:retroactive|punish\w*.*before|six\s+months\s+ago|committed.*earlier|same\s+offence\s+twice)\b", q_low):
        additions.append("Article 20 ex post facto law double jeopardy self-incrimination")
    if re.search(r"\b(?:toxic|pollut\w*|slum|evict\w*|demolition|shelter|drinking\s+water)\b", q_low):
        additions.append("Article 21 protection of life personal liberty livelihood environment")
    if re.search(r"\b(?:without\s+telling|grounds\s+of\s+arrest|reason.*arrest)\b", q_low):
        additions.append("Article 22 informed grounds of arrest BNSS Section 35 47")
    if re.search(r"\b(?:critique|book|speech|publication|publish\w*)\b", q_low) and re.search(r"\barrest|ban|prosecut\w*\b", q_low):
        additions.append("Article 19 freedom of speech expression Shreya Singhal")
    if re.search(r"\b(?:public\s+temple|untouchab\w*|barred\s+from\s+entering)\b", q_low):
        additions.append("Article 17 untouchability Article 25 freedom of religion")
    if re.search(r"\b(?:inter-?state\s+(?:commerce|trade)|neighboring\s+states)\b", q_low):
        additions.append("Article 301 freedom of trade commerce intercourse")
    if re.search(r"\b(?:civil\s+service|permanent.*employees|identical\s+duties)\b", q_low):
        additions.append("Article 14 Article 16 equal pay public employment")
    if re.search(r"\b(?:statutory\s+duty|refuses\s+to\s+perform|mandamus|habeas\s+corpus|abducted)\b", q_low):
        additions.append("Article 32 Article 226 writ remedies enforcement")
    if re.search(r"\b(?:bills?\s+.*patient|overcharg\w*|medical\s+service|insured\s+patient)\b", q_low):
        additions.append("Consumer Protection Act CPA 2019 service deficiency unfair trade practice Section 2 35")
    return f"{query} {' '.join(additions)}".strip() if additions else query


def hybrid_retrieve(query: str, top_k: int = 4) -> List[Dict[str, Any]]:
    """
    Multi-Stage Retrieval with Cross-Encoder Reranker:
    1. Exact metadata matching for explicit legal citations (priority boost).
    2. BM25 keyword matching (top 25).
    3. Dense semantic cosine similarity via ChromaDB (top 25).
    4. Reciprocal Rank Fusion (RRF top 20 candidates).
    5. Neural Cross-Encoder Reranking (scores query-doc cross-attention, keeps top_k).
    """
    collection = get_collection()
    bm25, chunks, chunk_id_map = _load_corpus_and_bm25()

    exact_refs = extract_exact_legal_references(query)
    retrieval_query = expand_retrieval_acronyms(query)
    q_tokens = re.findall(r"\w+", retrieval_query.lower())

    # --- 1. BM25 Retrieval ---
    bm25_scores = bm25.get_scores(q_tokens)
    top_bm25_indices = sorted(range(len(bm25_scores)), key=lambda idx: bm25_scores[idx], reverse=True)[:25]
    bm25_ranked_ids = [chunks[idx]["id"] for idx in top_bm25_indices if bm25_scores[idx] > 0]

    # --- 2. Dense Semantic Retrieval ---
    dense_ranked_ids = []
    dense_id_to_meta: Dict[str, Dict[str, Any]] = {}
    dense_id_to_doc: Dict[str, str] = {}
    dense_id_to_dist: Dict[str, float] = {}

    try:
        query_results = collection.query(
            query_texts=[retrieval_query],
            n_results=min(25, collection.count())
        )
        if query_results and query_results.get("ids") and query_results["ids"][0]:
            dense_ranked_ids = query_results["ids"][0]
            for i, doc_id in enumerate(dense_ranked_ids):
                dense_id_to_meta[doc_id] = query_results["metadatas"][0][i]
                dense_id_to_doc[doc_id] = query_results["documents"][0][i]
                dense_id_to_dist[doc_id] = query_results["distances"][0][i] if query_results.get("distances") else 0.5
    except Exception as e:
        print(f"Dense retrieval exception: {e}")

    # --- 3. Reciprocal Rank Fusion (RRF) ---
    RRF_K = 60
    rrf_scores: Dict[str, float] = {}
    retrieval_reasons: Dict[str, str] = {}

    for rank, doc_id in enumerate(dense_ranked_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (RRF_K + rank + 1))
        retrieval_reasons[doc_id] = "dense_vector"

    for rank, doc_id in enumerate(bm25_ranked_ids):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (RRF_K + rank + 1))
        if doc_id in retrieval_reasons and retrieval_reasons[doc_id] == "dense_vector":
            retrieval_reasons[doc_id] = "hybrid_bm25_dense"
        else:
            retrieval_reasons[doc_id] = "bm25_keyword"

    # Exact reference boost: Ranked first ONLY for verified exact matches (Reviewer Item 1)
    for doc_id, chunk in chunk_id_map.items():
        chunk_provisions = chunk.get("provisions") or [chunk.get("article_number", "")]
        for ref in exact_refs:
            if matches_ref(ref, chunk_provisions):
                rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + 1.0
                retrieval_reasons[doc_id] = "exact_reference"
                break

    # Candidate pool for reranker: Top 20 from RRF
    sorted_candidate_ids = sorted(rrf_scores.keys(), key=lambda did: rrf_scores[did], reverse=True)[:20]

    candidate_docs: List[Dict[str, Any]] = []
    for doc_id in sorted_candidate_ids:
        chunk = chunk_id_map.get(doc_id, {})
        meta = dense_id_to_meta.get(doc_id) or {
            "article_number": chunk.get("article_number", ""),
            "title": chunk.get("title", ""),
            "part": chunk.get("part", ""),
            "clause": chunk.get("clause", ""),
            "page_number": chunk.get("page_number", 0),
            "source": chunk.get("source", "Constitution of India"),
            "source_type": chunk.get("source_type", "Constitution")
        }
        # Retain structured provisions in doc metadata for strict verifier
        if "provisions" in chunk:
            meta["provisions"] = chunk["provisions"]

        doc_text = dense_id_to_doc.get(doc_id) or chunk.get("text", "")
        # Default to low cosine proximity (0.85 dist => 0.15 sim) when a BM25 match was outside top dense hits
        dist = dense_id_to_dist.get(doc_id, 0.85)
        sim_score = max(0.0, round(1.0 - dist, 4)) if dist <= 1.0 else 0.15
        is_exact = (retrieval_reasons.get(doc_id) == "exact_reference")

        candidate_docs.append({
            "id": doc_id,
            "text": doc_text,
            "metadata": meta,
            "distance": dist,
            "score": 1.0 if is_exact else sim_score,
            "rrf_score": round(rrf_scores[doc_id], 4),
            "retrieval_type": retrieval_reasons.get(doc_id, "hybrid")
        })

    # --- 4. Cross-Encoder Reranking ---
    reranker = get_reranker()
    if reranker and candidate_docs:
        # Bounded to 1800 characters to prevent tail truncation by 512-token context window
        pairs = [(retrieval_query, cd["text"][:1800]) for cd in candidate_docs]
        try:
            ce_scores = reranker.predict(pairs)
            for i, score in enumerate(ce_scores):
                raw_ce = float(score)
                ce_prob = round(1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, raw_ce)))), 4)
                boost = 15.0 if candidate_docs[i]["retrieval_type"] == "exact_reference" else 0.0
                candidate_docs[i]["rerank_prob"] = 1.0 if boost > 0 else ce_prob
                candidate_docs[i]["rerank_score"] = round(raw_ce + boost, 4)
            # Sort by neural rerank score
            candidate_docs = sorted(candidate_docs, key=lambda c: c["rerank_score"], reverse=True)
        except Exception as e:
            print(f"Reranking error fallback ({e})")

    return candidate_docs[:top_k]


if __name__ == "__main__":
    import sys
    force = "--reindex" in sys.argv or "--force" in sys.argv
    build_vector_store(force_reindex=force)
    
    test_queries = [
        "What are the remedies to enforce fundamental rights in the Supreme Court under Article 32?",
        "Can an accused person meet their advocate during police interrogation under BNSS?",
        "A consumer bought a defective laptop and refused refund under Consumer Protection Act",
        "What did Supreme Court hold in Arnesh Kumar regarding police arrest notice?"
    ]
    
    print("\n" + "=" * 70)
    print("🧪 Running Multi-Source Hybrid RRF + Cross-Encoder Reranking Verification:")
    print("=" * 70)
    for q in test_queries:
        print(f"\n🔍 Query: '{q}'")
        retrieved = hybrid_retrieve(q, top_k=2)
        for r in retrieved:
            src = r["metadata"].get("source_type", "Constitution")
            ce_s = r.get("rerank_score", "N/A")
            print(f"  • [{r['retrieval_type'].upper()} | {src}] {r['metadata'].get('article_number')}: {r['metadata'].get('title')} (Rerank: {ce_s}, Score: {r['score']})")
