"""Filtered-query benchmark.

Picks the top-N most common values of `config.BENCH_FILTER_FIELD` to form a
"common" filter (high selectivity, large candidate set) and the rarest
in-corpus values to form a "rare" filter (low selectivity, small candidate
set). For each query we use the value the query's own row had, so every
query is guaranteed to have at least one matching neighbour.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time

import numpy as np

from bench import clients, common, config

COMMON_TOP_N = 3
RARE_MAX_SELECTIVITY = 0.05
RARE_TOP_N = 5


def _pick_filters() -> tuple[list[str], list[str]]:
    """Return (common_values, rare_values) for the configured filter field."""
    stats = json.loads((config.DATA_DIR / "filter_distribution.json").read_text())
    counts: dict[str, int] = stats["counts"]
    items = sorted(counts.items(), key=lambda x: -x[1])
    total = stats["total_rows"]
    common_vals = [v for v, _ in items[:COMMON_TOP_N]]
    rare_vals = [v for v, n in items if n / total < RARE_MAX_SELECTIVITY][:RARE_TOP_N]
    if not rare_vals:
        rare_vals = [items[-1][0]]
    return common_vals, rare_vals


def _filter_for(system: str, field: str, value: str) -> dict:
    if system == "pinecone":
        return {field: {"$eq": value}}
    return {field: value}


async def run(system: str) -> dict:
    field = config.BENCH_FILTER_FIELD
    q = np.load(config.DATA_DIR / "queries.npz", allow_pickle=True)
    q_vec = q["vectors"].astype(np.float32)
    q_filter_values = q["filter_values"].tolist()

    common_vals, rare_vals = _pick_filters()
    common_set = set(common_vals)
    rare_set = set(rare_vals)

    common_idx = [
        i for i, v in enumerate(q_filter_values) if v in common_set
    ][: config.NUM_FILTERED_QUERIES]
    rare_idx = [
        i for i, v in enumerate(q_filter_values) if v in rare_set
    ][: config.NUM_FILTERED_QUERIES]
    print(f"Common-filter queries: {len(common_idx)} (values={common_vals})")
    print(f"Rare-filter   queries: {len(rare_idx)}   (values={rare_vals})")

    cls = clients.PineconeClient if system == "pinecone" else clients.CosmosClient_

    async def _measure(client, idxs):
        latencies = []
        for i in idxs:
            filt = _filter_for(system, field, q_filter_values[i])
            t0 = time.perf_counter()
            await client.query(q_vec[i], config.TOP_K, filt=filt)
            latencies.append((time.perf_counter() - t0) * 1000.0)
        return latencies

    async with cls() as client:
        for i in common_idx[:30]:
            await client.query(
                q_vec[i],
                config.TOP_K,
                filt=_filter_for(system, field, q_filter_values[i]),
            )
        print(f"[{system}] common filter ({len(common_idx)} queries)...")
        common_lat = await _measure(client, common_idx)
        print(f"[{system}] rare filter ({len(rare_idx)} queries)...")
        rare_lat = await _measure(client, rare_idx)

    out = {
        "system": system,
        "test": "filtered",
        "filter_field": field,
        "common": {
            "values": common_vals,
            "num_queries": len(common_lat),
            **common.latency_stats(common_lat),
        },
        "rare": {
            "values": rare_vals,
            "num_queries": len(rare_lat),
            **common.latency_stats(rare_lat),
        },
    }
    common.save_json(config.RESULTS_DIR / f"filtered_{system}.json", out)
    print(f"\n=== {system} filtered ({field}) ===")
    for label in ("common", "rare"):
        s = out[label]
        print(f"  {label:6s}: p50={s['p50_ms']:6.1f}ms  p95={s['p95_ms']:6.1f}ms  p99={s['p99_ms']:6.1f}ms")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=["pinecone", "cosmos"])
    args = ap.parse_args()
    asyncio.run(run(args.system))


if __name__ == "__main__":
    main()
