# 🇮🇳 NyayaConnect: Official Legal RAG Benchmark Report

**Date:** 2026-12-05 | **Dataset:** `eval/gold.jsonl` (145 benchmark queries) | **Mode:** `Groq Live API`

## 🎯 Primary Reviewer Metric Gates vs Actual Performance (Test & Overall)

| Metric | Target | Test Split | Overall | Status |
| :--- | :---: | :---: | :---: | :---: |
| **Recall@5 on Gold Provisions** | `≥ 0.900` | **`0.963`** | **`0.975`** | ✅ PASS |
| **Mean Reciprocal Rank (MRR)** | `≥ 0.750` | **`0.940`** | **`0.939`** | ✅ PASS |
| **Out-of-Scope Refusal Rate (Overall)** | `≥ 0.900` | — | **`100.0%`** | ✅ PASS |
| **Out-of-Scope Near-Miss Refusal** | `≥ 0.900` | — | **`100.0%`** | ✅ PASS |
| **Strict Citation Validity (Cited ⊂ Context)** | `100.0%` | — | **`98.1%`** | ⚠️ ATTN |
| **Category Accuracy (Independent Labels)** | `≥ 0.900` | — | **`95.0%`** | ✅ PASS |

## 🔬 Sub-Domain & Ablation Breakdowns

| Evaluation Dimension | Sample Count | Recall@5 | MRR | Description |
| :--- | :---: | :---: | :---: | :--- |
| **Test Split (Held-Out Evaluation)** | 81 | **`0.963`** | `0.940` | Independent evaluation split (no tuning) |
| **Dev Split (Threshold Calibration)** | 39 | **`1.000`** | `0.937` | Calibrated cutoff tuning split |
| **Constitution of India (Standalone)** | 46 | **`0.957`** | `0.914` | Standalone Constitutional Articles & Schedules |
| **Constitution of India (All Including Mixed)** | 64 | **`0.969`** | `0.920` | Constitutional text & mixed cases |
| **Statutory Enactments (BNSS/BNS/CPA/RTI)** | 74 | **`0.987`** | `0.955` | Modern bare acts and landmark precedents |
| **Implicit Scenarios (No Article Named)** | 47 | **`0.936`** | `0.845` | Real citizen facts without legal terminology |

## 🛡️ Code-Level Grounding & Conversational Polish

- **Dropped Citation Rate:** `0.0%` (0 hallucinated or ungrounded quotes dropped without overwriting; unretrieved prose refs removed: `3`)
- **Contextual Query Rewriter Hit Rate:** `93.3%` (14/15 conversational pronoun follow-ups resolved to gold provisions)
- **Benchmark Wall Time:** `529.4s` on local machine
