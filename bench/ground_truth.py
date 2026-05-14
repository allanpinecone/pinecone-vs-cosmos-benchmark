"""Compute brute-force top-K ground truth for the query set.

We compute against ALL ~1M vectors using batched cosine similarity (after L2-norm,
this is the dot product). With float32, 1M x 1024d x 4 bytes = ~4 GB and easily
fits in VM RAM. We use a query batch size of 64 to keep peak GEMM memory bounded.

Self-match masking: each query was sampled FROM the dataset, so its top-1 will be
itself with sim=1.0. We mask the row at the query's own id from the candidate set
before taking top-K.
"""
from __future__ import annotations

import numpy as np

from bench import common, config

TRUTH_K = 100  # store more than TOP_K so we can vary K at report time


def main() -> None:
    print("Loading corpus...")
    with common.timer("load+normalize corpus"):
        vectors, ids, metas = common.load_all_vectors()
        common.normalize(vectors)
    print(f"Corpus: {vectors.shape}")

    print("Loading queries...")
    q = np.load(config.DATA_DIR / "queries.npz", allow_pickle=True)
    q_vec = q["vectors"].astype(np.float32)
    q_ids = q["ids"].tolist()
    common.normalize(q_vec)
    print(f"Queries: {q_vec.shape}")

    # Build id -> index map for masking self
    id_to_idx = {i: k for k, i in enumerate(ids)}
    self_idx = np.array([id_to_idx[qid] for qid in q_ids], dtype=np.int64)

    n_q = q_vec.shape[0]
    batch = 64
    truth_ids = np.empty((n_q, TRUTH_K), dtype=object)
    truth_sims = np.empty((n_q, TRUTH_K), dtype=np.float32)

    with common.timer(f"brute-force top-{TRUTH_K} over {vectors.shape[0]} corpus rows"):
        for i in range(0, n_q, batch):
            qb = q_vec[i : i + batch]
            sims = qb @ vectors.T  # (b, N)
            # mask self
            for j in range(qb.shape[0]):
                sims[j, self_idx[i + j]] = -1.0
            # argpartition for top-K (unordered), then sort the top-K slice
            top_unordered = np.argpartition(-sims, TRUTH_K, axis=1)[:, :TRUTH_K]
            for j in range(qb.shape[0]):
                row_idx = top_unordered[j]
                row_sims = sims[j, row_idx]
                order = np.argsort(-row_sims)
                sorted_idx = row_idx[order]
                sorted_sims = row_sims[order]
                truth_ids[i + j] = [ids[k] for k in sorted_idx]
                truth_sims[i + j] = sorted_sims
            if (i // batch) % 10 == 0:
                print(f"  progress: {min(i+batch, n_q)}/{n_q}")

    out = config.DATA_DIR / "ground_truth.npz"
    np.savez_compressed(out, ids=truth_ids, sims=truth_sims, query_ids=np.array(q_ids, dtype=object))
    print(f"Saved ground truth -> {out}")


if __name__ == "__main__":
    main()
