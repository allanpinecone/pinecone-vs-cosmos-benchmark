"""Concurrent throughput benchmark.

For each concurrency level in config.THROUGHPUT_CONCURRENCY_LEVELS, fire queries
with that many in-flight at a time for a fixed total of NUM_THROUGHPUT_QUERIES.
Records achieved QPS and latency under load.
"""
from __future__ import annotations

import argparse
import asyncio
import time

import numpy as np

from bench import clients, common, config


async def run_level(client, q_vec: np.ndarray, concurrency: int, n_queries: int) -> dict:
    sem = asyncio.Semaphore(concurrency)
    latencies_ms: list[float] = []

    async def _one(v):
        async with sem:
            t0 = time.perf_counter()
            await client.query(v, config.TOP_K)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    t_start = time.perf_counter()
    await asyncio.gather(*[_one(q_vec[i % len(q_vec)]) for i in range(n_queries)])
    wall = time.perf_counter() - t_start
    qps = n_queries / wall
    return {
        "concurrency": concurrency,
        "num_queries": n_queries,
        "wall_s": wall,
        "qps": qps,
        **common.latency_stats(latencies_ms),
    }


async def run(system: str) -> dict:
    q = np.load(config.DATA_DIR / "queries.npz", allow_pickle=True)
    q_vec = q["vectors"].astype(np.float32)

    cls = clients.PineconeClient if system == "pinecone" else clients.CosmosClient_

    async with cls() as client:
        # warmup
        for i in range(50):
            await client.query(q_vec[i % len(q_vec)], config.TOP_K)

        results = []
        for c in config.THROUGHPUT_CONCURRENCY_LEVELS:
            print(f"[{system}] concurrency={c} ...", flush=True)
            r = await run_level(client, q_vec, c, config.NUM_THROUGHPUT_QUERIES)
            print(f"  qps={r['qps']:7.1f}  p50={r['p50_ms']:6.1f}ms  "
                  f"p95={r['p95_ms']:6.1f}ms  p99={r['p99_ms']:6.1f}ms")
            results.append(r)
            await asyncio.sleep(2)  # let the system breathe

    out = {"system": system, "test": "throughput", "results": results}
    common.save_json(config.RESULTS_DIR / f"throughput_{system}.json", out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=["pinecone", "cosmos"])
    args = ap.parse_args()
    asyncio.run(run(args.system))


if __name__ == "__main__":
    main()
