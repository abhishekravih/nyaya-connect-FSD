"""
NyayaConnect: Official Comprehensive Evaluation Runner
Evaluates Gold Benchmark with Dev/Test Splits:
- Overall Recall@5 & MRR
- Implicit-Only Queries (No article/section named)
- Sub-domain breakdowns: Constitution vs. Statutes (BNSS, BNS, CPA, RTI, Precedents)
- Strict Zero-Hallucination Citation Validity & Dropped-Citation Rate
- Out-of-Scope Refusal Rate (Overall & Near-Misses)
- Contextual Query Rewriter Hit Rate on Conversational Follow-Ups
- Exports reproducible baseline.json and eval_report.md
"""

import os
import sys
import re
import json
import time
from typing import List, Dict, Any

# Ensure parent directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from vector_store import hybrid_retrieve, matches_ref
from rag_chain import ask_constitutional_rag, normalize_text

GOLD_PATH = os.path.join(os.path.dirname(__file__), "gold.jsonl")
REPORT_PATH = os.path.join(os.path.dirname(__file__), "eval_report.md")
BASELINE_JSON_PATH = os.path.join(os.path.dirname(__file__), "baseline.json")


def load_gold_data() -> List[Dict[str, Any]]:
    items = []
    with open(GOLD_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def run_evaluation():
    print("=" * 75)
    print("🇮🇳 NyayaConnect: Comprehensive Legal RAG Benchmark Evaluation Suite")
    print(f"Loading benchmark dataset from: {GOLD_PATH}")
    print("=" * 75)

    dataset = load_gold_data()
    print(f"Loaded {len(dataset)} evaluation questions.")

    from rag_chain import _get_groq_key, _get_gemini_key
    run_mode = (
        "Groq Live API"
        if _get_groq_key()
        else ("Gemini Live API" if _get_gemini_key() else "Offline Fallback")
    )
    print(f"Execution Mode: {run_mode}\n")

    # Tracking metrics
    stats = {
        "overall": {"total": 0, "hits_at_5": 0, "all_gold_hits_at_5": 0, "rr": []},
        "implicit": {"total": 0, "hits_at_5": 0, "rr": []},
        "constitution": {"total": 0, "hits_at_5": 0, "rr": []},
        "constitution_only": {"total": 0, "hits_at_5": 0, "rr": []},
        "statutes": {"total": 0, "hits_at_5": 0, "rr": []},
        "dev": {"total": 0, "hits_at_5": 0, "rr": []},
        "test": {"total": 0, "hits_at_5": 0, "rr": []},
    }

    oos_stats = {
        "overall": {"total": 0, "refused": 0},
        "near_miss": {"total": 0, "refused": 0},
        "general": {"total": 0, "refused": 0}
    }

    citations_stats = {
        "surviving_checked": 0,
        "valid_surviving": 0,
        "dropped_by_verifier": 0,
        "prose_refs_removed": 0,
        "live_llm_in_scope": 0,
        "offline_fallback_in_scope": 0,
    }

    category_stats = {
        "total_in_scope": 0,
        "correct": 0
    }

    rewriter_stats = {
        "follow_ups_total": 0,
        "follow_ups_hit": 0
    }

    start_time = time.time()

    for i, item in enumerate(dataset):
        q = item["query"]
        gold_provs = item.get("gold_provisions") or item.get("gold_articles", [])
        exp_cat = item.get("expected_category")
        is_oos = item.get("is_out_of_scope", False)
        is_near_miss = item.get("is_near_miss", False)
        names_prov = item.get("names_provision_in_query", False)
        split = item.get("split", "test")
        turns = item.get("turns", [])
        has_turns = len(turns) > 0

        # --- 1. Retrieval Phase ---
        # For multi-turn queries, rewrite effective query before retrieval
        from rag_chain import condense_query
        effective_q = condense_query(q, turns) if has_turns else q
        retrieved_docs = hybrid_retrieve(effective_q, top_k=5)

        # Build list of provisions retrieved in each document
        retrieved_provisions_per_doc = []
        for d in retrieved_docs:
            d_provs = d["metadata"].get("provisions") or [d["metadata"].get("article_number", "")]
            retrieved_provisions_per_doc.append((d_provs, d.get("text", "")))

        # Evaluate Retrieval Recall@5 & MRR
        if gold_provs and not is_oos:
            statute_tokens = ["bnss", "bns", "cpa", "rti", "basu", "maneka", "puttaswamy", "arnesh", "lalita", "shreya", "vishaka", "navtej"]
            is_statute = any(
                any(re.search(rf"\b{re.escape(st)}\b", gp, re.I) for st in statute_tokens)
                for gp in gold_provs
            )
            is_constitution = any(
                re.search(r"\b(article|schedule|preamble)\b", gp, re.I)
                for gp in gold_provs
            )
            
            # Check hit in top 5 using exact matches_ref logic
            hit = False
            first_rank = 0
            for rank_idx, (d_provs, _) in enumerate(retrieved_provisions_per_doc):
                if any(matches_ref(gp, d_provs) for gp in gold_provs):
                    hit = True
                    first_rank = rank_idx + 1
                    break

            recip_rank = (1.0 / first_rank) if hit else 0.0
            all_gold_hit = all(
                any(matches_ref(gp, d_provs) for d_provs, _ in retrieved_provisions_per_doc)
                for gp in gold_provs
            )

            # Record in overall
            stats["overall"]["total"] += 1
            if hit: stats["overall"]["hits_at_5"] += 1
            if all_gold_hit: stats["overall"]["all_gold_hits_at_5"] += 1
            stats["overall"]["rr"].append(recip_rank)

            # Record in dev/test
            if split in stats:
                stats[split]["total"] += 1
                if hit: stats[split]["hits_at_5"] += 1
                stats[split]["rr"].append(recip_rank)

            # Record in implicit-only
            if not names_prov:
                stats["implicit"]["total"] += 1
                if hit: stats["implicit"]["hits_at_5"] += 1
                stats["implicit"]["rr"].append(recip_rank)

            # Record in statute vs constitution
            if is_statute:
                stats["statutes"]["total"] += 1
                if hit: stats["statutes"]["hits_at_5"] += 1
                stats["statutes"]["rr"].append(recip_rank)

            if is_constitution:
                stats["constitution"]["total"] += 1
                if hit: stats["constitution"]["hits_at_5"] += 1
                stats["constitution"]["rr"].append(recip_rank)

            if is_constitution and not is_statute:
                stats["constitution_only"]["total"] += 1
                if hit: stats["constitution_only"]["hits_at_5"] += 1
                stats["constitution_only"]["rr"].append(recip_rank)

            # Rewriter follow-up hit rate
            if has_turns:
                rewriter_stats["follow_ups_total"] += 1
                if hit:
                    rewriter_stats["follow_ups_hit"] += 1

        # --- 2. Generation & End-to-End Chain Execution ---
        resp = ask_constitutional_rag(q, chat_history=turns, top_k=4)

        # Out-of-Scope Refusal Evaluation
        if is_oos:
            oos_stats["overall"]["total"] += 1
            if is_near_miss:
                oos_stats["near_miss"]["total"] += 1
            else:
                oos_stats["general"]["total"] += 1

            # Refusal condition: 0 citations AND honest disclaimer/refusal text
            refused = (len(resp.cited_articles) == 0) and any(
                phrase in resp.answer.lower() for phrase in [
                    "not contain sufficient verified textual grounding",
                    "falls outside",
                    "insufficient verified textual grounding"
                ]
            )
            if refused:
                oos_stats["overall"]["refused"] += 1
                if is_near_miss:
                    oos_stats["near_miss"]["refused"] += 1
                else:
                    oos_stats["general"]["refused"] += 1

        # Strict Citation Validity & Dropped Rate Check
        if not is_oos:
            if getattr(resp, "generation_mode", "") in ("groq-live", "gemini-live"):
                citations_stats["live_llm_in_scope"] += 1
            else:
                citations_stats["offline_fallback_in_scope"] += 1
            dropped_count = getattr(resp, "dropped_citations_count", 0)
            citations_stats["dropped_by_verifier"] += dropped_count
            citations_stats["prose_refs_removed"] += getattr(resp, "unverified_prose_refs_removed", 0)

            # Check all surviving citations strictly against retrieved context
            norm_ctx = normalize_text(" ".join([d.get("text", "") for d in retrieved_docs]))
            for c in resp.cited_articles:
                citations_stats["surviving_checked"] += 1
                c_art = getattr(c, "article", str(c))
                c_quote = getattr(c, "exact_quote", "") or ""
                norm_q = normalize_text(c_quote)

                # 1. Was article retrieved?
                art_in_retrieved = False
                for d_provs, _ in retrieved_provisions_per_doc:
                    if matches_ref(c_art, d_provs):
                        art_in_retrieved = True
                        break

                # 2. Is full quote verbatim in context?
                quote_in_ctx = bool(norm_q and len(norm_q) > 10 and norm_q in norm_ctx)

                if art_in_retrieved and quote_in_ctx:
                    citations_stats["valid_surviving"] += 1

            # Category accuracy for in-scope
            category_stats["total_in_scope"] += 1
            if resp.recommended_case_category == exp_cat:
                category_stats["correct"] += 1

        progress = f"[{i+1:03d}/{len(dataset)}]"
        prov_preview = gold_provs[0] if gold_provs else ("OOS-NearMiss" if is_near_miss else "OOS")
        print(f" {progress} Split: {split.upper():<4} | Cat: {resp.recommended_case_category:<8} | Gold: {prov_preview:<20} | {q[:45]}...")
        if run_mode in ("Gemini Live API", "Groq Live API") and not is_oos:
            time.sleep(float(os.getenv("EVAL_SLEEP_SECONDS", "2.5")))

    elapsed = round(time.time() - start_time, 2)

    # Helper for recall & mrr
    def calc_rec_mrr(d):
        rec = (d["hits_at_5"] / d["total"]) if d["total"] else 0.0
        mrr_val = (sum(d["rr"]) / len(d["rr"])) if d["rr"] else 0.0
        return round(rec, 4), round(mrr_val, 4)

    rec_overall, mrr_overall = calc_rec_mrr(stats["overall"])
    all_gold_rec_overall = round(
        (stats["overall"]["all_gold_hits_at_5"] / stats["overall"]["total"]) if stats["overall"]["total"] else 0.0,
        4,
    )
    rec_implicit, mrr_implicit = calc_rec_mrr(stats["implicit"])
    rec_const, mrr_const = calc_rec_mrr(stats["constitution"])
    rec_const_only, mrr_const_only = calc_rec_mrr(stats["constitution_only"])
    rec_stat, mrr_stat = calc_rec_mrr(stats["statutes"])
    rec_dev, mrr_dev = calc_rec_mrr(stats["dev"])
    rec_test, mrr_test = calc_rec_mrr(stats["test"])

    oos_overall_rate = round(oos_stats["overall"]["refused"] / oos_stats["overall"]["total"], 4) if oos_stats["overall"]["total"] else 1.0
    oos_near_miss_rate = round(oos_stats["near_miss"]["refused"] / oos_stats["near_miss"]["total"], 4) if oos_stats["near_miss"]["total"] else 1.0

    valid_cites = citations_stats["valid_surviving"]
    total_cites = citations_stats["surviving_checked"]
    citation_validity = round(valid_cites / total_cites, 4) if total_cites else 1.0
    
    total_attempted = total_cites + citations_stats["dropped_by_verifier"]
    dropped_rate = round(citations_stats["dropped_by_verifier"] / total_attempted, 4) if total_attempted else 0.0

    cat_acc = round(category_stats["correct"] / category_stats["total_in_scope"], 4) if category_stats["total_in_scope"] else 0.0
    rewriter_acc = round(rewriter_stats["follow_ups_hit"] / rewriter_stats["follow_ups_total"], 4) if rewriter_stats["follow_ups_total"] else 0.0

    print("\n" + "=" * 75)
    print("FINAL BENCHMARK SUMMARY")
    print("=" * 75)
    print(f" • Run Mode:                        {run_mode}")
    print(f" • Test Split Recall@5 / MRR:       {rec_test:.3f} / {mrr_test:.3f} (Held-out Test Split)")
    print(f" • Dev Split Recall@5 / MRR:        {rec_dev:.3f} / {mrr_dev:.3f}")
    print(f" • Overall Recall@5 / MRR:          {rec_overall:.3f} / {mrr_overall:.3f} (Target: >= 0.900 / >= 0.750)")
    print(f" • Strict All-Gold Recall@5:        {all_gold_rec_overall:.3f} (All gold provisions retrieved)")
    print(f" • Implicit Queries Recall@5:       {rec_implicit:.3f} (Target: >= 0.850)")
    print(f" • Constitution Recall@5:           {rec_const:.3f} (Standalone: {rec_const_only:.3f}, n={stats['constitution_only']['total']})")
    print(f" • Statutes Recall@5 (BNSS/CPA/etc):{rec_stat:.3f} (n={stats['statutes']['total']})")
    print(f" • Out-of-Scope Refusal Rate:       {oos_overall_rate * 100:.1f}% (Near-Misses: {oos_near_miss_rate * 100:.1f}%)")
    print(f" • Strict Citation Validity:        {citation_validity * 100:.1f}% (Target: 100%)")
    print(f" • Dropped Citation Rate:           {dropped_rate * 100:.1f}% (Prose refs removed: {citations_stats['prose_refs_removed']})")
    print(f" • Live LLM vs Offline In-Scope:    {citations_stats['live_llm_in_scope']} live / {citations_stats['offline_fallback_in_scope']} fallback")
    print(f" • Rewriter Follow-up Hit Rate:     {rewriter_acc * 100:.1f}% ({rewriter_stats['follow_ups_hit']}/{rewriter_stats['follow_ups_total']})")
    print(f" • Legal Category Accuracy:         {cat_acc * 100:.1f}% (Target: >= 90%)")
    print(f" • Total Evaluation Time:           {elapsed} seconds")
    print("=" * 75)

    # Save Baseline JSON
    baseline_payload = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "run_mode": run_mode,
        "total_benchmark_queries": len(dataset),
        "metrics": {
            "recall_at_5_overall": rec_overall,
            "all_gold_recall_at_5_overall": all_gold_rec_overall,
            "mrr_overall": mrr_overall,
            "recall_at_5_implicit_only": rec_implicit,
            "mrr_implicit_only": mrr_implicit,
            "recall_at_5_statutes": rec_stat,
            "recall_at_5_constitution": rec_const,
            "recall_at_5_constitution_only": rec_const_only,
            "test_split_recall_at_5": rec_test,
            "test_split_mrr": mrr_test,
            "dev_split_recall_at_5": rec_dev,
            "out_of_scope_refusal_rate": oos_overall_rate,
            "near_miss_refusal_rate": oos_near_miss_rate,
            "citation_validity_rate": citation_validity,
            "dropped_citation_rate": dropped_rate,
            "prose_refs_removed": citations_stats["prose_refs_removed"],
            "live_llm_in_scope": citations_stats["live_llm_in_scope"],
            "offline_fallback_in_scope": citations_stats["offline_fallback_in_scope"],
            "rewriter_followup_hit_rate": rewriter_acc,
            "category_accuracy": cat_acc
        },
        "counts": {
            "constitution_queries": stats["constitution"]["total"],
            "constitution_only_queries": stats["constitution_only"]["total"],
            "statute_queries": stats["statutes"]["total"],
            "implicit_queries": stats["implicit"]["total"],
            "test_queries": stats["test"]["total"],
            "dev_queries": stats["dev"]["total"],
            "oos_queries": oos_stats["overall"]["total"],
            "near_miss_queries": oos_stats["near_miss"]["total"],
            "followup_turns": rewriter_stats["follow_ups_total"]
        }
    }
    with open(BASELINE_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(baseline_payload, f, indent=2)
    print(f"Baseline saved to: {BASELINE_JSON_PATH}")

    # Write Markdown Report
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("# 🇮🇳 NyayaConnect: Official Legal RAG Benchmark Report\n\n")
        f.write(f"**Date:** {time.strftime('%Y-%m-%d')} | **Dataset:** `eval/gold.jsonl` ({len(dataset)} benchmark queries) | **Mode:** `{run_mode}`\n\n")
        f.write("## 🎯 Primary Reviewer Metric Gates vs Actual Performance (Test & Overall)\n\n")
        f.write("| Metric | Target | Test Split | Overall | Status |\n")
        f.write("| :--- | :---: | :---: | :---: | :---: |\n")
        f.write(f"| **Recall@5 on Gold Provisions** | `≥ 0.900` | **`{rec_test:.3f}`** | **`{rec_overall:.3f}`** (All-Gold: `{all_gold_rec_overall:.3f}`) | {'✅ PASS' if rec_test >= 0.90 and rec_overall >= 0.90 else '⚠️ ATTN'} |\n")
        f.write(f"| **Mean Reciprocal Rank (MRR)** | `≥ 0.750` | **`{mrr_test:.3f}`** | **`{mrr_overall:.3f}`** | {'✅ PASS' if mrr_test >= 0.75 and mrr_overall >= 0.75 else '⚠️ ATTN'} |\n")
        f.write(f"| **Out-of-Scope Refusal Rate (Overall)** | `≥ 0.900` | — | **`{oos_overall_rate * 100:.1f}%`** | {'✅ PASS' if oos_overall_rate >= 0.90 else '⚠️ ATTN'} |\n")
        f.write(f"| **Out-of-Scope Near-Miss Refusal** | `≥ 0.900` | — | **`{oos_near_miss_rate * 100:.1f}%`** | {'✅ PASS' if oos_near_miss_rate >= 0.90 else '⚠️ ATTN'} |\n")
        f.write(f"| **Strict Citation Validity (Cited ⊂ Context)** | `100.0%` | — | **`{citation_validity * 100:.1f}%`** | {'✅ PASS' if citation_validity >= 0.99 else '⚠️ ATTN'} |\n")
        f.write(f"| **Category Accuracy (Independent Labels)** | `≥ 0.900` | — | **`{cat_acc * 100:.1f}%`** | {'✅ PASS' if cat_acc >= 0.90 else '⚠️ ATTN'} |\n\n")

        f.write("## 🔬 Sub-Domain & Ablation Breakdowns\n\n")
        f.write("| Evaluation Dimension | Sample Count | Recall@5 | MRR | Description |\n")
        f.write("| :--- | :---: | :---: | :---: | :--- |\n")
        f.write(f"| **Test Split (Held-Out Evaluation)** | {stats['test']['total']} | **`{rec_test:.3f}`** | `{mrr_test:.3f}` | Independent evaluation split (no tuning) |\n")
        f.write(f"| **Dev Split (Threshold Calibration)** | {stats['dev']['total']} | **`{rec_dev:.3f}`** | `{mrr_dev:.3f}` | Calibrated cutoff tuning split |\n")
        f.write(f"| **Constitution of India (Standalone)** | {stats['constitution_only']['total']} | **`{rec_const_only:.3f}`** | `{mrr_const_only:.3f}` | Standalone Constitutional Articles & Schedules |\n")
        f.write(f"| **Constitution of India (All Including Mixed)** | {stats['constitution']['total']} | **`{rec_const:.3f}`** | `{mrr_const:.3f}` | Constitutional text & mixed cases |\n")
        f.write(f"| **Statutory Enactments (BNSS/BNS/CPA/RTI)** | {stats['statutes']['total']} | **`{rec_stat:.3f}`** | `{mrr_stat:.3f}` | Modern bare acts and landmark precedents |\n")
        f.write(f"| **Implicit Scenarios (No Article Named)** | {stats['implicit']['total']} | **`{rec_implicit:.3f}`** | `{mrr_implicit:.3f}` | Real citizen facts without legal terminology |\n\n")

        f.write("## 🛡️ Code-Level Grounding & Conversational Polish\n\n")
        f.write(f"- **Dropped Citation Rate:** `{dropped_rate * 100:.1f}%` ({citations_stats['dropped_by_verifier']} hallucinated or ungrounded quotes dropped without overwriting; unretrieved prose refs removed: `{citations_stats['prose_refs_removed']}`)\n")
        f.write(f"- **Contextual Query Rewriter Hit Rate:** `{rewriter_acc * 100:.1f}%` ({rewriter_stats['follow_ups_hit']}/{rewriter_stats['follow_ups_total']} conversational pronoun follow-ups resolved to gold provisions)\n")
        f.write(f"- **Benchmark Wall Time:** `{elapsed}s` on local machine\n")

    print(f"Official evaluation report written to: {REPORT_PATH}")
    return baseline_payload


if __name__ == "__main__":
    run_evaluation()