"""Sample a fixed query set from the dataset and serialize it.

We sample NUM_QUERIES random rows from the corpus, use their vectors as
query vectors, remember which row each came from (so the recall step can
mask self-match), and stash the value of `config.BENCH_FILTER_FIELD` for
each query so the filtered-query benchmark can target categories that
genuinely exist in the data.
"""
from __future__ import annotations

import random
from collections import Counter

import numpy as np

from bench import common, config

NUM_QUERIES = 1500
SEED = 42


def main() -> None:
    field = config.BENCH_FILTER_FIELD
    print(f"Loading all vectors to sample queries (filter field = '{field}')...")
    vectors, ids, metas = common.load_all_vectors()
    print(f"Loaded {len(ids)} rows.")

    rng = random.Random(SEED)
    q_idx = rng.sample(range(len(ids)), NUM_QUERIES)
    q_vec = vectors[q_idx].astype(np.float32)
    q_ids = [ids[i] for i in q_idx]
    q_filter_values = [str(metas[i].get(field, "") or "") for i in q_idx]

    out = config.DATA_DIR / "queries.npz"
    np.savez_compressed(
        out,
        vectors=q_vec,
        ids=np.array(q_ids, dtype=object),
        filter_values=np.array(q_filter_values, dtype=object),
        filter_field=np.array([field], dtype=object),
    )
    print(f"Saved {NUM_QUERIES} queries -> {out}")

    counts = Counter(str(m.get(field, "") or "") for m in metas)
    common.save_json(
        config.DATA_DIR / "filter_distribution.json",
        {
            "filter_field": field,
            "total_rows": len(metas),
            "unique_values": len(counts),
            "counts": dict(counts.most_common()),
        },
    )
    print(f"Top values of '{field}':")
    for v, n in counts.most_common(10):
        print(f"  {n:>8d}  {v!r}")


if __name__ == "__main__":
    main()
