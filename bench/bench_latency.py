"""Sequential single-client latency benchmark.

Runs NUM_LATENCY_QUERIES queries against the chosen system one at a time,
recording wall-clock per-query latency. Reports p50/p95/p99 and saves all
result ids (for recall computation).
"""
from __future__ import annotations

import argparse
import asyncio
import time

import numpy as np
from tqdm import tqdm

from bench import clients, common, config


async def run(system: str, warmup: int = 30) -> dict:
    q = np.load(config.DATA_DIR / "queries.npz", allow_pickle=True)
    q_vec = q["vectors"][: config.NUM_LATENCY_QUERIES].astype(np.float32)
    q_ids = q["ids"][: config.NUM_LATENCY_QUERIES].tolist()

    if system == "pinecone":
        cls = clients.PineconeClient
    elif system == "cosmos":
        cls = clients.CosmosClient_
    else:
        raise ValueError(system)

    # We retrieve TOP_K+1 so that, since queries are sampled from the corpus,
    # we can drop the self-match and still have TOP_K non-self results for
    # recall scoring. Latency-wise it's indistinguishable from a top-K query.
    fetch_k = config.TOP_K + 1

    async with cls() as client:
        # warmup
        for i in range(warmup):
            await client.query(q_vec[i % len(q_vec)], fetch_k)

        latencies_ms: list[float] = []
        result_ids: list[list[str]] = []
        for v in tqdm(q_vec, desc=f"{system} latency"):
            t0 = time.perf_counter()
            ids = await client.query(v, fetch_k)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            result_ids.append(ids)

    stats = common.latency_stats(latencies_ms)
    out = {
        "system": system,
        "test": "latency_serial",
        "top_k": config.TOP_K,
        "num_queries": len(latencies_ms),
        **stats,
    }
    common.save_json(config.RESULTS_DIR / f"latency_{system}.json", out)
    np.savez_compressed(
        config.RESULTS_DIR / f"latency_{system}_results.npz",
        query_ids=np.array(q_ids, dtype=object),
        result_ids=np.array(result_ids, dtype=object),
        latencies_ms=np.array(latencies_ms, dtype=np.float64),
    )
    print(f"\n=== {system} latency ===")
    for k in ("mean_ms", "p50_ms", "p90_ms", "p95_ms", "p99_ms", "max_ms"):
        print(f"  {k:8s}: {stats[k]:8.2f} ms")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=["pinecone", "cosmos"])
    args = ap.parse_args()
    asyncio.run(run(args.system))


if __name__ == "__main__":
    main()
