"""Compute recall@K of the latency-test result ids vs. brute-force ground truth.

Queries are sampled FROM the corpus, so the predicted top-1 is almost always the
query itself (sim=1.0). Ground truth is computed with the self-row masked out.
To make the two comparable we drop each query's own id from its predicted list
before scoring, then compute recall@K against the GT top-K for that K.
"""
from __future__ import annotations

import numpy as np

from bench import common, config


def _strip_self(pred: list[str], qid: str) -> list[str]:
    return [p for p in pred if p != qid]


def compute_for(system: str) -> dict:
    gt = np.load(config.DATA_DIR / "ground_truth.npz", allow_pickle=True)
    gt_ids = gt["ids"]
    gt_query_ids = gt["query_ids"].tolist()
    qid_to_row = {qid: i for i, qid in enumerate(gt_query_ids)}

    res = np.load(config.RESULTS_DIR / f"latency_{system}_results.npz", allow_pickle=True)
    pred_raw = res["result_ids"].tolist()
    res_qids = res["query_ids"].tolist()

    pred_ids = [_strip_self(p, q) for p, q in zip(pred_raw, res_qids)]
    aligned_truth: list[list[str]] = [list(gt_ids[qid_to_row[q]]) for q in res_qids]

    out = {
        "system": system,
        "num_queries": len(pred_ids),
        "note": "self-id stripped from predictions; ground truth masks self.",
    }
    for k in (1, 5, 10):
        out[f"recall@{k}"] = common.recall_at_k(pred_ids, aligned_truth, k)
    common.save_json(config.RESULTS_DIR / f"recall_{system}.json", out)
    return out


def main() -> None:
    for s in ("pinecone", "cosmos"):
        try:
            r = compute_for(s)
            print(f"=== {s} recall ===")
            for k in (1, 5, 10):
                print(f"  recall@{k}: {r[f'recall@{k}']:.4f}")
        except FileNotFoundError as e:
            print(f"[{s}] skipped: {e}")


if __name__ == "__main__":
    main()
