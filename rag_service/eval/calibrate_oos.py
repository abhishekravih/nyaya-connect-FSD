"""
Calibrates out-of-scope (OOS) probability and cosine similarity thresholds strictly on
the `dev` split of `eval/gold.jsonl` (never touching the held-out `test` split).
"""
import os
import sys
import json

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from vector_store import hybrid_retrieve


def calibrate_on_dev():
    gold_path = os.path.join(os.path.dirname(__file__), "gold.jsonl")
    with open(gold_path, "r", encoding="utf-8") as f:
        dev_rows = [json.loads(ln) for ln in f if ln.strip() and json.loads(ln).get("split") == "dev"]

    scored = []
    for row in dev_rows:
        docs = hybrid_retrieve(row["query"], top_k=2)
        d0 = docs[0] if docs else {}
        scored.append({
            "id": row["id"],
            "is_oos": bool(row.get("is_out_of_scope")),
            "score": d0.get("score", 0.0),
            "prob": d0.get("rerank_prob", 0.0),
        })

    best = None
    for prob_thr in [0.0002, 0.0005, 0.001, 0.002, 0.005]:
        for score_thr in [0.30, 0.35, 0.40, 0.45, 0.50]:
            tp = fp = fn = tn = 0
            for item in scored:
                pred_oos = item["prob"] < prob_thr and item["score"] < score_thr
                if item["is_oos"] and pred_oos:
                    tp += 1
                elif (not item["is_oos"]) and pred_oos:
                    fp += 1
                elif item["is_oos"] and (not pred_oos):
                    fn += 1
                else:
                    tn += 1
            f1 = (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 0.0
            cand = (f1, -fp, prob_thr, score_thr, tp, fp, fn, tn)
            if best is None or cand > best:
                best = cand

    f1, _, p_thr, s_thr, tp, fp, fn, tn = best
    print(f"Dev split n={len(scored)} | Best OOS F1={f1:.3f} at prob_thr={p_thr}, score_thr={s_thr} (TP={tp}, FP={fp}, FN={fn}, TN={tn})")
    return {"prob_thr": p_thr, "score_thr": s_thr, "dev_f1": round(f1, 4)}


if __name__ == "__main__":
    calibrate_on_dev()
