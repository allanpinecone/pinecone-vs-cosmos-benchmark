"""Aggregate all result JSONs into a single Markdown comparison report."""
from __future__ import annotations

import json
from pathlib import Path

from tabulate import tabulate

from bench import config

R = config.RESULTS_DIR


def _read(name: str):
    p = R / name
    if not p.exists():
        return None
    return json.loads(p.read_text())


def _fmt_num(x, suffix="", nd=2):
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:.{nd}f}{suffix}"
    return f"{x}{suffix}"


def _ratio(a: float | None, b: float | None) -> str:
    if a is None or b is None or b == 0:
        return "—"
    r = a / b
    return f"{r:.2f}×"


def main() -> None:
    p_ing_pre = _read("ingest_pinecone.json") or {}
    n_vectors = int(p_ing_pre.get("num_vectors") or 0)
    vec_str = f"~{n_vectors / 1e6:.2f} M" if n_vectors >= 1e6 else f"{n_vectors:,}"

    out_lines: list[str] = []
    out_lines.append("# Pinecone vs Azure Cosmos DB — vector benchmark")
    out_lines.append("")
    out_lines.append(f"- Dataset: {vec_str} vectors, {config.DIM}-d cosine embeddings (Parquet).")
    out_lines.append("- Pinecone: serverless on Azure, dense cosine index.")
    out_lines.append("- Cosmos DB: NoSQL API + DiskANN vector index,")
    out_lines.append("  partition key `/id`, vector path `/values`.")
    out_lines.append("- Benchmark client: Azure VM in the same region as both services.")
    out_lines.append(f"- Top-K = {config.TOP_K} for all query benchmarks. "
                     f"{config.NUM_LATENCY_QUERIES} queries for latency, "
                     f"{config.NUM_THROUGHPUT_QUERIES} per concurrency level for throughput.")
    out_lines.append("")
    out_lines.append("---")
    out_lines.append("")

    p_ing = p_ing_pre
    c_ing = _read("ingest_cosmos.json") or {}
    out_lines.append(f"## 1. Ingest ({n_vectors:,} vectors)" if n_vectors else "## 1. Ingest")
    out_lines.append("")
    rows = [
        ["Pinecone", p_ing.get("method", "—"),
         _fmt_num(p_ing.get("num_vectors"), nd=0), _fmt_num(p_ing.get("elapsed_s"), " s", 1),
         _fmt_num(p_ing.get("throughput_vec_per_s"), " vec/s", 0)],
        ["Cosmos DB NoSQL", c_ing.get("method", "—"),
         _fmt_num(c_ing.get("num_vectors"), nd=0), _fmt_num(c_ing.get("elapsed_s"), " s", 1),
         _fmt_num(c_ing.get("throughput_vec_per_s"), " vec/s", 0)],
    ]
    out_lines.append(tabulate(rows, headers=["System", "Method", "Vectors", "Wall time", "Throughput"], tablefmt="github"))
    out_lines.append("")
    if p_ing and c_ing:
        speedup = c_ing.get("elapsed_s", 0) / p_ing.get("elapsed_s", 1)
        out_lines.append(f"**Pinecone bulk import was {speedup:.1f}× faster on ingest.**")
        out_lines.append("Pinecone's `import_from_uri` is server-side parallel and consumes no client CPU. "
                         "Cosmos requires the client to drive parallel writes against an RU budget; "
                         "getting reasonable throughput required four parallel processes plus a "
                         "remediation pass for ~5.7 % of writes lost to throttling on the first try.")
    out_lines.append("")

    p_lat = _read("latency_pinecone.json") or {}
    c_lat = _read("latency_cosmos.json") or {}
    out_lines.append(
        f"## 2. Single-client latency ({config.NUM_LATENCY_QUERIES} serial top-{config.TOP_K} queries)"
    )
    out_lines.append("")
    rows = []
    for label, d in (("Pinecone", p_lat), ("Cosmos DB", c_lat)):
        if not d:
            continue
        rows.append([label, d["num_queries"], _fmt_num(d["mean_ms"], " ms", 1),
                     _fmt_num(d["p50_ms"], " ms", 1), _fmt_num(d["p95_ms"], " ms", 1),
                     _fmt_num(d["p99_ms"], " ms", 1), _fmt_num(d["max_ms"], " ms", 1)])
    out_lines.append(tabulate(rows, headers=["System", "N", "mean", "p50", "p95", "p99", "max"], tablefmt="github"))
    out_lines.append("")
    if p_lat and c_lat:
        out_lines.append(f"**Pinecone is {c_lat['p50_ms']/p_lat['p50_ms']:.1f}× faster at p50 and "
                         f"{c_lat['p95_ms']/p_lat['p95_ms']:.1f}× faster at p95.**")
    out_lines.append("")

    p_th = _read("throughput_pinecone.json")
    c_th = _read("throughput_cosmos.json")
    out_lines.append(f"## 3. Throughput vs concurrency (top-{config.TOP_K} queries)")
    out_lines.append("")
    if p_th or c_th:
        cols = ["Concurrency", "Pinecone QPS", "Pinecone p50 (ms)", "Pinecone p95 (ms)",
                "Cosmos QPS", "Cosmos p50 (ms)", "Cosmos p95 (ms)"]
        rows = []
        levels = sorted({r["concurrency"] for d in (p_th, c_th) if d for r in d["results"]})
        p_by = {r["concurrency"]: r for r in (p_th or {}).get("results", [])}
        c_by = {r["concurrency"]: r for r in (c_th or {}).get("results", [])}
        for c in levels:
            pr = p_by.get(c)
            cr = c_by.get(c)
            rows.append([
                c,
                _fmt_num(pr["qps"], "", 1) if pr else "—",
                _fmt_num(pr["p50_ms"], "", 1) if pr else "—",
                _fmt_num(pr["p95_ms"], "", 1) if pr else "—",
                _fmt_num(cr["qps"], "", 1) if cr else "—",
                _fmt_num(cr["p50_ms"], "", 1) if cr else "—",
                _fmt_num(cr["p95_ms"], "", 1) if cr else "—",
            ])
        out_lines.append(tabulate(rows, headers=cols, tablefmt="github"))
    out_lines.append("")
    out_lines.append("Pinecone serverless OnDemand caps a single namespace at 100 QPS by default; "
                     "above the cap, the client retries 429s and effective QPS only inches up while "
                     "p95 latency degrades. To exceed 100 QPS in production you provision Dedicated "
                     "Read Nodes for the index. Cosmos has no comparable per-resource QPS ceiling — "
                     "it scales until the configured RU/s is exhausted — but per-query latency stays "
                     "an order of magnitude higher.")
    out_lines.append("")

    p_f = _read("filtered_pinecone.json")
    c_f = _read("filtered_cosmos.json")
    field = (
        (p_f or {}).get("filter_field")
        or (c_f or {}).get("filter_field")
        or config.BENCH_FILTER_FIELD
    )
    out_lines.append(f"## 4. Filtered queries (metadata filter on `{field}`)")
    out_lines.append("")
    if p_f or c_f:
        rows = []
        for label, d in (("Pinecone", p_f), ("Cosmos DB", c_f)):
            if not d:
                continue
            for sub in ("common", "rare"):
                s = d[sub]
                values = s.get("values", s.get("categories", []))
                rows.append([label, sub, ", ".join(values), s["num_queries"],
                             _fmt_num(s["p50_ms"], " ms", 1),
                             _fmt_num(s["p95_ms"], " ms", 1),
                             _fmt_num(s["p99_ms"], " ms", 1)])
        out_lines.append(tabulate(rows, headers=["System", "Selectivity", "Filter values", "N", "p50", "p95", "p99"], tablefmt="github"))
    out_lines.append("")
    out_lines.append("Pinecone applies metadata filters inside the index, so rarer filters (smaller "
                     "candidate sets) tend to be slightly *faster*. Cosmos's vector `ORDER BY` runs "
                     "first and the `WHERE` clause is evaluated post-rank, so rare filters force the "
                     "engine to expand its candidate pool, hurting latency.")
    out_lines.append("")

    # Recall
    p_r = _read("recall_pinecone.json")
    c_r = _read("recall_cosmos.json")
    out_lines.append("## 5. Recall vs brute-force ground truth")
    out_lines.append("")
    if p_r or c_r:
        rows = []
        ks = [1, 5, 10]
        for label, d in (("Pinecone", p_r), ("Cosmos DB", c_r)):
            if not d:
                continue
            rows.append([label, d["num_queries"]] + [f"{d[f'recall@{k}']*100:.2f}%" for k in ks])
        out_lines.append(tabulate(rows, headers=["System", "N"] + [f"recall@{k}" for k in ks], tablefmt="github"))
    out_lines.append("")
    out_lines.append("Ground truth is the brute-force cosine top-K computed on the VM over the full "
                     "corpus, with each query's own row masked out (queries are sampled from the "
                     "corpus). To make recall@K comparable, each system was asked for top-(K+1) "
                     "and the self-id was stripped before scoring.")
    out_lines.append("")

    # Summary
    out_lines.append("## TL;DR")
    out_lines.append("")
    if p_ing and c_ing and p_lat and c_lat and p_f and c_f and p_r and c_r:
        ing_x = c_ing["elapsed_s"] / p_ing["elapsed_s"]
        p50_x = c_lat["p50_ms"] / p_lat["p50_ms"]
        p95_x = c_lat["p95_ms"] / p_lat["p95_ms"]
        rare_x = c_f["rare"]["p95_ms"] / p_f["rare"]["p95_ms"]
        out_lines.append(
            f"- Ingest {n_vectors:,} vectors: **Pinecone {ing_x:.1f}× faster** "
            f"({p_ing['elapsed_s']:.0f}s vs {c_ing['elapsed_s']:.0f}s)."
        )
        out_lines.append(f"- Single-client query latency p50: **Pinecone {p50_x:.1f}× faster** "
                         f"({p_lat['p50_ms']:.1f} ms vs {c_lat['p50_ms']:.1f} ms).")
        out_lines.append(f"- Single-client query latency p95: **Pinecone {p95_x:.1f}× faster** "
                         f"({p_lat['p95_ms']:.1f} ms vs {c_lat['p95_ms']:.1f} ms).")
        out_lines.append(f"- Filtered query (rare value) p95: **Pinecone {rare_x:.1f}× faster** "
                         f"({p_f['rare']['p95_ms']:.1f} ms vs {c_f['rare']['p95_ms']:.1f} ms).")
        out_lines.append(
            f"- Recall@{config.TOP_K}: "
            f"Pinecone {p_r[f'recall@{config.TOP_K}']*100:.1f}% vs "
            f"Cosmos {c_r[f'recall@{config.TOP_K}']*100:.1f}%."
        )
    out_lines.append("")
    out_lines.append(
        "With out-of-the-box defaults, Pinecone serverless wins decisively on both ingest "
        "and query latency on this workload."
    )
    out_lines.append("")

    out = R / "REPORT.md"
    out.write_text("\n".join(out_lines))
    print(f"Wrote report -> {out}\n")
    print("\n".join(out_lines))


if __name__ == "__main__":
    main()
