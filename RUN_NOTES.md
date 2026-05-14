# Run notes — reference run, May 2026

A blow-by-blow of the first end-to-end run of this harness, in the order
we hit each issue, with the fix and the file each fix lives in. The
README documents the intended path; this file documents the path we
found.

## Reference workload (the run that produced `results/`)

| Knob | Value |
|---|---|
| Region | `eastus2` (only Azure region with Pinecone serverless on May 2026) |
| VM | `Standard_D8s_v5` Ubuntu 22.04 (8 vCPU, 32 GB), 128 GB Premium SSD |
| Pinecone | serverless OnDemand, dim 1024, cosine, 1 namespace |
| Cosmos | NoSQL with `EnableNoSQLVectorSearch`, Session consistency, container PK `/id`, vector path `/values`, DiskANN (default quant), autoscale 100 K RU/s |
| Dataset | 11 parquet files / 2.24 GB / 1,010,951 rows of 1024-d cosine embeddings |
| Workload | top-10 · 1000 sequential latency queries · 1500 queries × {1, 2, 4, 8, 16, 32} concurrency · 500 + 61 filtered queries · 1000 recall queries (sampled from corpus, self-id masked in GT) |

## Wall-clock by phase

| Phase | Wall time | Notes |
|---|---|---|
| Provision RG + Cosmos + VM + Pinecone index | ~12 min | Cosmos creation dominates (~8 min) |
| Stage parquet → public-read import bucket | ~3 min | server-side blob copy |
| Pinecone bulk import | **8 min 48 s** | server-side, ~1,914 vec/s |
| Cosmos parallel ingest (4 procs) | ~50 min | ~5.7 % docs lost to throttling |
| Cosmos remediation pass | ~7 min | recovers the missing ~57 K docs |
| Brute-force ground truth (NumPy GEMM, full corpus, 1000 queries) | 23.6 s | |
| Latency benches (both systems) | ~5 min | 1000 sequential each |
| Throughput benches (both systems, 6 concurrencies) | ~10 min | |
| Filtered + recall | ~3 min | |

## Decisions made along the way

- **Cosmos flavor.** Three options on Azure:
  1. Cosmos DB for NoSQL + DiskANN vector index — most modern, separate
     ANN index, our pick.
  2. Cosmos DB for MongoDB vCore — different RU model, cluster-style.
  3. Azure AI Search (vector profile) — different product entirely.
  Picked NoSQL+DiskANN because it's Azure's headline offering and the
  closest comparison to Pinecone serverless (managed, single endpoint, ANN
  index, RU-based pricing).
- **Bulk import vs SDK upserts.** We tried streaming async upserts first
  (worked, ~1,300 vec/s) but the bulk-import path is simpler, faster,
  and consumes no client CPU. The SDK upsert script
  (`bench/pinecone_load.py`) is kept around as a reference but the
  default path is `pinecone_bulk_import.py`.

## Gotchas, in the order we hit them

### 1. Source dataset access
- `az storage blob list` against the source storage account returned
  `PublicAccessNotPermitted` (the container was private).
- Tried `az role assignment create --role "Storage Blob Data Reader"`;
  the role didn't propagate fast enough.
- Workaround: pulled the storage account key with
  `az storage account keys list` and used `--account-key` for everything.
  `infra/04` codifies both paths (best-effort grant the role; always pull
  the key).

### 2. Cosmos resource provider
- `az cosmosdb create` failed with a "RP not registered" error.
- Fixed with `az provider register --namespace Microsoft.DocumentDB --wait`.
  Now in `infra/01`.

### 3. `setup_cosmos.py` — `offer_throughput` type error
- The async Cosmos SDK rejects a plain dict for autoscale config:
  `TypeError: offer_throughput must be int or an instance of ThroughputProperties`.
- Fix: wrap in `azure.cosmos.ThroughputProperties(auto_scale_max_throughput=...)`.
  Already in `bench/setup_cosmos.py`.

### 4. `nohup` died on SSH disconnect
- Long-running ingest under `nohup python ... &` died as soon as the SSH
  session ended.
- Switched everything to `tmux new-session -d -s ingest "..."`. Reliable.
  The `scripts/run_*.sh` wrappers all just `tee` to a log; you launch
  them inside `tmux` from the VM.

### 5. OOM in `pinecone_load.py` and `cosmos_load.py`
- First version built a Python list of ~1 M dicts in memory before
  upserting in batches. The VM OOM'd at ~700 K records.
- Refactored both to a streaming pattern: iterate parquet row groups,
  yield batches of N records, upsert with bounded in-flight concurrency.
  Memory stayed flat at ~1 GB. See `_iter_record_batches` and
  `_iter_documents`.

### 6. Empty Pinecone log when piped
- `python -u -m bench.pinecone_load | head -200` produced an empty log
  file even though the script was running fine — `head` closed early,
  Python hit SIGPIPE, the script died silently because we were not
  catching it.
- Don't pipe long-running benchmarks through `head` / `tee` / etc.
  Redirect to a file and `tail -f` it.

### 7. Pinecone bulk import — 401 NoAuthenticationInformation
- Created the import bucket with
  `az storage container create --public-access blob`.
- Pinecone's lister returned 401: it needs to *list* the container, not
  just GET individual blobs.
- Fix: `az storage container set-permission --public-access container`.
  This is now the default in `infra/04`.

### 8. Pinecone bulk import — "No Parquet files found"
- Imported with `uri=https://acct.blob.core.windows.net/import` and got
  `No Parquet files found under https://acct.blob.core.windows.net/import`.
- Pinecone expects the URI to be **at least one path segment deep** —
  the data must live at `<container>/<dir>/<namespace>/*.parquet` and
  the URI must be `<container>/<dir>` (NOT the container root).
- Fix: lay out the data as `<import-dir>/<namespace>/*.parquet` and pass
  the URI as `https://acct.blob.core.windows.net/<container>/<import-dir>`.

### 9. Pinecone 100 QPS cap (serverless OnDemand)
- Past concurrency=4 in the throughput sweep, Pinecone started returning
  HTTP 429.
- This is expected: serverless OnDemand throttles a single namespace at
  ~100 QPS. To exceed it you provision Dedicated Read Nodes for the
  index.
- Added a generic `_retry_429` decorator to `bench/clients.py` with
  exponential backoff + jitter. Effective QPS rises to ~140 by retrying
  through the cap, but p95 latency degrades sharply once the queue
  starts building.

### 10. Cosmos initial parallel load lost ~5.7 % of docs
- After the first 4-process load, `count(*)` reported 953,232 docs vs
  the expected 1,010,951 — about 57 K missing.
- Likely cause: 429 throttling responses that the fast-path async loop
  didn't retry hard enough.
- Built `bench/cosmos_remediate.py`: query all existing IDs from Cosmos,
  set-diff against the parquet, upsert only the missing IDs with a
  hardened retry loop. Took ~7 minutes and recovered 100 % of the gap.

### 11. Async Cosmos `query_items` rejects `enable_cross_partition_query`
- The sync client takes `enable_cross_partition_query=True`. The async
  one raises `TypeError: ClientSession._request() got an unexpected
  keyword argument 'enable_cross_partition_query'`.
- Cross-partition is automatic in the async client. Just remove the
  kwarg. Affected `clients.py` (vector query) and `cosmos_remediate.py`
  (id query).

### 12. Recall calculation undercounted by including self-matches
- We sample queries from the corpus. The brute-force GT script masks the
  query's own row. Both vector stores will return the query's own ID as
  the top result.
- If you ask for top-K, you get [self_id, neighbor1, ..., neighbor_{K-1}],
  but GT is [neighbor1, ..., neighbor_K] (no self). Comparing them gives
  artificially low recall.
- Fix: ask for top-(K+1), strip the self_id from the predicted list,
  then compare K predicted vs K GT. See `_strip_self` in
  `compute_recall.py` and the `+ 1` in `bench_latency.py`.

### 13. `report.py` KeyError after recall fix
- Before the fix above we computed recall@{1, 5, 10, 20, 50}. After
  switching to top-K+1 we only emit {1, 5, 10}. The report script kept
  looking for `recall@20` and crashed.
- Fix: changed `ks` in `bench/report.py` to `[1, 5, 10]`.

## What to do differently next time

1. **Skip the SDK upsert flow entirely for Pinecone.** Bulk import is
   strictly faster and easier. The `bench/pinecone_load.py` script is
   kept around as a reference but the recommended path in the README is
   `pinecone_bulk_import.py`.
2. **Provision Cosmos at 100 K RU/s autoscale from the start.** The
   default 4 K floor will make the load pass take 4–6 hours and lose
   even more docs to throttling.
3. **Run the Cosmos remediation pass even if you think it's not needed.**
   It's idempotent and only takes a few minutes; better than discovering
   missing docs in the recall step.
4. **For higher Pinecone QPS in the throughput bench**, switch to a
   Dedicated Read Node tier on the index (and update
   `THROUGHPUT_CONCURRENCY_LEVELS` in env accordingly).
5. **Cap each phase with a tmux session and a file log** from the very
   start — debugging a silent SSH-orphaned process burns ~15 min you
   don't get back.

## File touchpoints by gotcha (for re-grepping)

| Gotcha | File(s) |
|---|---|
| 1 (blob access) | `infra/04_create_import_bucket.sh` |
| 2 (Cosmos RP) | `infra/01_create_rg_and_pinecone.sh` |
| 3 (autoscale type) | `bench/setup_cosmos.py` |
| 4 (nohup → tmux) | docs only |
| 5 (OOM) | `bench/pinecone_load.py`, `bench/cosmos_load.py` |
| 7 (public-access blob vs container) | `infra/04_create_import_bucket.sh` |
| 8 (URI must be sub-path) | `bench/pinecone_bulk_import.py` (docstring), `infra/04` |
| 9 (Pinecone 429) | `bench/clients.py::_retry_429` |
| 10 (Cosmos missing docs) | `bench/cosmos_remediate.py`, `bench/cosmos_load_parallel.py` |
| 11 (async cross-partition) | `bench/clients.py`, `bench/cosmos_remediate.py` |
| 12 (recall self-strip) | `bench/compute_recall.py::_strip_self`, `bench/bench_latency.py` (`TOP_K + 1`) |
| 13 (recall@20 KeyError) | `bench/report.py` |
