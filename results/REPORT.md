# Pinecone vs Azure Cosmos DB — vector benchmark

- Dataset: ~1.01 M document-chunk vectors, 1024-d cosine embeddings (~2.2 GB Parquet).
- Pinecone: serverless on Azure `eastus2`, dense 1024-d cosine index.
- Cosmos DB: NoSQL API + DiskANN vector index, autoscale up to 100 K RU/s,
  partition key `/id`, vector path `/values`.
- Benchmark client: Standard_D8s_v5 Ubuntu 22.04 VM in `eastus2` (same region).
- Top-K = 10 for all query benchmarks. 1000 queries for latency, 1500 per concurrency level for throughput.

---

## 1. Ingest (1,010,951 vectors)

| System          | Method                             |   Vectors | Wall time   | Throughput   |
|-----------------|------------------------------------|-----------|-------------|--------------|
| Pinecone        | bulk_import_from_azure_blob        |   1010951 | 528.0 s     | 1914 vec/s   |
| Cosmos DB NoSQL | async_parallel_4proc + remediation |   1010951 | 3433.9 s    | 294 vec/s    |

**Pinecone bulk import was 6.5× faster on ingest.**
Pinecone's `import_from_uri` is server-side parallel and consumes no client CPU. Cosmos requires the client to drive parallel writes against an RU budget; getting reasonable throughput required four parallel processes plus a remediation pass for ~5.7 % of writes lost to throttling on the first try.

## 2. Single-client latency (1000 serial top-10 queries)

| System    |    N | mean     | p50      | p95      | p99      | max      |
|-----------|------|----------|----------|----------|----------|----------|
| Pinecone  | 1000 | 23.0 ms  | 22.2 ms  | 27.9 ms  | 41.4 ms  | 75.2 ms  |
| Cosmos DB | 1000 | 216.1 ms | 217.2 ms | 248.9 ms | 270.2 ms | 321.3 ms |

**Pinecone is 9.8× faster at p50 and 8.9× faster at p95.**

## 3. Throughput vs concurrency (top-10 queries)

|   Concurrency |   Pinecone QPS |   Pinecone p50 (ms) |   Pinecone p95 (ms) |   Cosmos QPS |   Cosmos p50 (ms) |   Cosmos p95 (ms) |
|---------------|----------------|---------------------|---------------------|--------------|-------------------|-------------------|
|             1 |           41.9 |                23.3 |                27.6 |          5.3 |             188.1 |             210.6 |
|             2 |           76.9 |                25   |                32.2 |         10.9 |             183.9 |             204.6 |
|             4 |           97.9 |                39.2 |                60.9 |         21.2 |             188.2 |             212.4 |
|             8 |          109.1 |                68.2 |               130.6 |         37.4 |             211   |             246.9 |
|            16 |          122.8 |               124.8 |               240.1 |         47.3 |             316.2 |             374   |
|            32 |          141.5 |               217.9 |               424.3 |         53.2 |             593.2 |             672   |

Pinecone serverless OnDemand caps a single namespace at 100 QPS by default; above the cap, the client retries 429s and effective QPS only inches up while p95 latency degrades. To exceed 100 QPS in production you provision Dedicated Read Nodes for the index. Cosmos has no comparable per-resource QPS ceiling — it scales until the configured RU/s is exhausted — but per-query latency stays an order of magnitude higher.

## 4. Filtered queries (metadata filter on `category`)

| System    | Selectivity   | Filter values             |   N | p50      | p95      | p99      |
|-----------|---------------|---------------------------|-----|----------|----------|----------|
| Pinecone  | common (top-3 categories, ~80 % of corpus) | A, B, C | 500 | 26.5 ms  | 30.7 ms  | 39.4 ms  |
| Pinecone  | rare (~4 % selectivity)                    | D, E    |  61 | 22.3 ms  | 25.8 ms  | 30.6 ms  |
| Cosmos DB | common                                     | A, B, C | 500 | 185.9 ms | 207.1 ms | 222.4 ms |
| Cosmos DB | rare                                       | D, E    |  61 | 583.3 ms | 595.0 ms | 601.5 ms |

Pinecone applies metadata filters inside the index, so rarer filters (smaller candidate sets) are slightly *faster*. Cosmos's vector ORDER BY runs first and the WHERE clause is evaluated post-rank, so rare filters force the engine to expand the candidate pool — its rare-filter p95 is **~3× slower** than its common-filter p95.

## 5. Recall vs brute-force ground truth

| System    |    N | recall@1   | recall@5   | recall@10   |
|-----------|------|------------|------------|-------------|
| Pinecone  | 1000 | 72.20%     | 79.28%     | 83.75%      |
| Cosmos DB | 1000 | 78.60%     | 81.02%     | 82.25%      |

Ground truth is the brute-force cosine top-K computed on the VM over the full corpus, with each query's own row masked out (queries are sampled from the corpus). To make recall@K comparable, each system was asked for top-(K+1) and the self-id was stripped before scoring.

## TL;DR

- Ingest 1.01 M vectors: **Pinecone 6.5× faster** (528s vs 3434s).
- Single-client query latency p50: **Pinecone 9.8× faster** (22.2 ms vs 217.2 ms).
- Single-client query latency p95: **Pinecone 8.9× faster** (27.9 ms vs 248.9 ms).
- Filtered query (rare category) p95: **Pinecone 23.1× faster** (25.8 ms vs 595.0 ms).
- Recall@10: Pinecone 83.7% vs Cosmos 82.2% — essentially tied with default settings.

With out-of-the-box defaults, Pinecone serverless wins decisively on both ingest and query latency on this workload, while delivering equivalent recall.
