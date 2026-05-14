# Pinecone vs Azure Cosmos DB — vector benchmark

A reproducible, end-to-end harness for benchmarking **Pinecone serverless**
against **Azure Cosmos DB for NoSQL with the DiskANN vector index** on any
dataset of dense embeddings stored as Parquet in Azure Blob Storage.

The harness provisions everything from scratch (Azure resource group,
Cosmos account, Ubuntu VM, Pinecone index, public-read import bucket),
loads your corpus into both systems, runs latency / throughput /
filtered-query / recall benchmarks, and emits a Markdown report plus a
Cursor canvas.

## Headline results from the reference run

The scripts here were first run in May 2026 against a corpus of ~1 M
1024-d document-chunk embeddings. The full report is at
[`results/REPORT.md`](results/REPORT.md); the headline numbers:

| Dimension | Pinecone | Cosmos DB | Pinecone advantage |
|---|---|---|---|
| Ingest 1.01 M vectors | 528 s (~1,914 vec/s) | 3,434 s (~294 vec/s) | **6.5×** |
| Latency p50 (single client) | 22.2 ms | 217.2 ms | **9.8×** |
| Latency p95 | 27.9 ms | 248.9 ms | **8.9×** |
| Filtered query p95 (rare value) | 25.8 ms | 595.0 ms | **23.1×** |
| Sustained QPS (single namespace) | ~140 (caps at 100 OnDemand) | 53 | — |
| Recall@10 vs brute-force GT | 83.7 % | 82.2 % | tied |

Your numbers will differ depending on dataset, dimension, region, and the
tier you provision for each system — but the harness will reproduce the
exact same workload shape against any compatible dataset.

## Dataset requirements

Anything you can express as a directory of Parquet files with this schema
will work:

| Column | Type | Notes |
|---|---|---|
| `id` | `string` | unique, used as the Cosmos partition key and the Pinecone vector id |
| `values` | `list<float>` | length must equal `VECTOR_DIM` (default 1024); cosine metric |
| `metadata` | `string` (JSON object) **or** struct | any keys you like; flattened into Cosmos top-level fields and stored as Pinecone metadata |

The `metadata` JSON should contain at least one categorical field whose
name you set in `BENCH_FILTER_FIELD` (default `category`) — the
filtered-query benchmark uses it to test push-down vs. post-rank filter
performance.

The dataset must be readable from your Azure subscription: either it
lives in a storage account you have keys for, or you upload your parquet
directly into the import bucket created by `infra/04` and skip the
server-side copy.

## Repo layout

```
pinecone-vs-cosmos-bench/
├── README.md                 ← you are here
├── RUN_NOTES.md              ← gotchas hit during the live run; what to do differently
├── requirements.txt          ← Python deps (installed on the VM)
├── infra/                    ← idempotent provisioning scripts
│   ├── env.example.sh
│   ├── 01_create_rg_and_pinecone.sh
│   ├── 02_create_cosmos.sh
│   ├── 03_create_vm.sh
│   ├── 04_create_import_bucket.sh
│   ├── 05_export_vm_env.sh
│   └── teardown.sh
├── scripts/                  ← run on the VM after setup_vm.sh
│   ├── setup_vm.sh
│   ├── run_prep.sh
│   ├── run_ingest.sh
│   ├── run_pinecone_bench.sh
│   └── run_cosmos_bench.sh
├── bench/                    ← the actual benchmark code (Python)
│   ├── config.py             ← reads env vars
│   ├── common.py             ← parquet loader, latency stats, recall calc
│   ├── clients.py            ← async query clients for both systems
│   ├── download_data.py
│   ├── prep_queries.py
│   ├── ground_truth.py       ← brute-force NumPy top-K
│   ├── setup_cosmos.py       ← creates DB + container with vector index policy
│   ├── pinecone_bulk_import.py    ← preferred: server-side import
│   ├── pinecone_load.py            ← alt: streaming async upserts
│   ├── cosmos_load_parallel.py     ← preferred: 4-process async upserts
│   ├── cosmos_load.py              ← alt: single-process async upserts
│   ├── cosmos_remediate.py         ← upserts any docs missed on first pass
│   ├── bench_latency.py
│   ├── bench_throughput.py
│   ├── bench_filtered.py
│   ├── compute_recall.py
│   └── report.py
├── results/                  ← outputs from the reference run (May 2026)
│   ├── REPORT.md
│   └── *.json / *.npz
└── canvas/                   ← Cursor canvas with the headline charts
    └── pinecone-vs-cosmos.canvas.tsx
```

## Prerequisites

- Azure CLI (`az`) authenticated to a subscription you're Owner on.
- A Pinecone account on a Standard or Enterprise plan (serverless).
- `jq`, `rsync`, `ssh-keygen`, `openssl` on the host.
- Your dataset accessible via Azure Blob Storage (see
  [Dataset requirements](#dataset-requirements)).
- About **$8–10** in Azure spend if you complete the full pipeline in one
  sitting (see [Cost](#cost)).

## Quickstart — full reproduction

The full happy path is six steps. Steps 1–4 take ~15 minutes wall-clock;
ingest + benchmarks take another ~75 minutes for a 1 M-vector corpus.

```bash
# 0. Configure
cp infra/env.example.sh env.sh
$EDITOR env.sh                        # paste real PINECONE_API_KEY, source dataset, etc.

# 1. Create the Azure resource group and the Pinecone serverless index.
./infra/01_create_rg_and_pinecone.sh

# 2. Create the Cosmos DB account (5–10 min).
./infra/02_create_cosmos.sh

# 3. Create the benchmark VM (~2 min). Generates an SSH key in .secrets/.
./infra/03_create_vm.sh

# 4. Stage the parquet in a public-read bucket for Pinecone bulk import.
#    Prints the IMPORT_URI (also written to .secrets/import_uri.txt).
./infra/04_create_import_bucket.sh

# 5. Push code + env to the VM and bootstrap Python.
./infra/05_export_vm_env.sh
KEY=.secrets/bench_vm_key
VM=$(cat .secrets/vm_ip.txt)
ssh -i $KEY azureuser@$VM 'bash bench-root/setup_vm.sh'

# 6. From the VM, run the workload.
IMPORT_URI=$(cat .secrets/import_uri.txt)
ssh -i $KEY azureuser@$VM "
  source bench-root/env.sh
  bash bench-root/run_prep.sh                                # ~1 min
  IMPORT_URI='$IMPORT_URI' bash bench-root/run_ingest.sh     # ~60 min for 1M vecs
  bash bench-root/run_pinecone_bench.sh                      # ~5 min
  bash bench-root/run_cosmos_bench.sh                        # ~25 min
"

# 7. Pull results back.
mkdir -p results-new
rsync -az -e "ssh -i $KEY" azureuser@$VM:/data/bench/results/ results-new/

# 8. Tear down.
./infra/teardown.sh
```

## Notes on the workload

- **Top-K** defaults to 10 (override with `TOP_K`). Latency runs
  `NUM_LATENCY_QUERIES` sequential queries (default 1000); throughput
  sweeps `THROUGHPUT_CONCURRENCY_LEVELS` × `NUM_THROUGHPUT_QUERIES` each.
- **Recall ground truth** is the brute-force cosine top-K computed on the
  VM with NumPy GEMM — for a 1 M × 1024-d corpus this takes ~24 s. Each
  query is sampled from the corpus, so the systems are asked for
  top-(K+1) and the self-id is stripped before scoring (otherwise the
  perfect self-match in `pred` would steal a slot from the GT
  comparison).
- **Filtered queries** test selectivity on `BENCH_FILTER_FIELD`. The
  benchmark inspects the actual data, picks the top-3 most-common values
  as the "common" filter, and the rarest in-corpus values (selectivity
  &lt; 5 %) as the "rare" filter — so it adapts automatically to whatever
  field you point it at.

## Cost

Approximate Azure spend for a full ~2-hour session in `eastus2`:

| Resource | Rate | ~Spend in 2 h |
|---|---|---|
| Cosmos DB autoscale 100 K RU/s (idle + bench) | ~$0.012/100 RU/s/h | ~$3 |
| Standard_D8s_v5 VM | ~$0.40/h | ~$0.80 |
| Premium SSD 128 GB | ~$0.025/h | ~$0.05 |
| Storage account `vbenchimport*` (~few GB hot) | $0.02/GB/mo | trivial |
| Egress (intra-region) | free | — |

Pinecone serverless has its own usage-based pricing — see
<https://www.pinecone.io/pricing/>.

The dominant cost is the Cosmos container's autoscale RU floor; the most
important teardown step is therefore the `az group delete` in
`infra/teardown.sh`.

## Pinecone bulk import — gotchas

The fast Pinecone load path uses `bench/pinecone_bulk_import.py`, which
calls Pinecone's `start_import` REST endpoint. We hit several non-obvious
failure modes during the live run, all worth knowing about:

1. **The URI must point INTO the container, NOT at the container root.**
   Passing `https://acct.blob.core.windows.net/myctr` returns
   `No Parquet files found`; passing
   `https://acct.blob.core.windows.net/myctr/dataset` works. The infra
   script lays out the data as
   `<container>/<import-dir>/<namespace>/*.parquet`.
2. **The container needs `--public-access container`, not `--public-access blob`.**
   The latter only allows direct blob URLs and Pinecone's lister fails
   with `401 NoAuthenticationInformation`.
3. **Pinecone won't import into an existing namespace.** If you re-run,
   you must delete the namespace first (or import to a new one).
4. **The source parquet schema must be exactly `id` (string), `values`
   (list&lt;float&gt;), `metadata` (string).** Extra columns cause the import
   to reject the file.

For a private bucket (no console required), set up an Azure Blob Storage
integration in the Pinecone console and pass `--integration-id` to
`pinecone_bulk_import.py`.

## Cosmos DB — gotchas

1. **`Microsoft.DocumentDB` provider must be registered** on the
   subscription before `az cosmosdb create` works (`infra/01` does this).
2. **Vector containers need `EnableNoSQLVectorSearch` capability** on the
   account — set on `az cosmosdb create`.
3. **The `azure-cosmos` async client does NOT accept
   `enable_cross_partition_query`** as a kwarg, even though the sync
   client does. Cross-partition is automatic for the async client.
4. **Default RU autoscale will throttle bulk loads silently.** Our first
   parallel load lost 5.7 % of writes. The `cosmos_remediate.py` pass
   recovers them with explicit 429-retry. To avoid this in the first
   place, bump autoscale to ~100 K RU/s and use the parallel loader with
   retry.
5. **Cosmos is single-CPU-bound on the client side.** A single Python
   asyncio process tops out around ~150–200 docs/s no matter how many
   concurrent in-flight requests you allow. Splitting across 4 processes
   pushed throughput to ~300–400 docs/s.

## Re-running just the benchmarks

If the indexes are already loaded and you just want fresh query metrics:

```bash
ssh -i .secrets/bench_vm_key azureuser@$(cat .secrets/vm_ip.txt) '
  source bench-root/env.sh
  bash bench-root/run_pinecone_bench.sh
  bash bench-root/run_cosmos_bench.sh
'
```

## Adding another vector store

The query layer in `bench/clients.py` is a thin async interface — implement
a third class with the same `__aenter__` / `query(vec, k, filter)` shape
and add a branch in `bench_latency.py` / `bench_throughput.py` /
`bench_filtered.py`. The ingest and recall plumbing is independent.

## Reference-run artifacts (May 2026)

- [`results/REPORT.md`](results/REPORT.md) — generated Markdown summary
  for the 1 M / 1024-d / cosine reference workload.
- [`results/*.json`](results/) — raw per-system metrics (all numbers in
  REPORT.md trace back here).
- [`results/latency_*_results.npz`](results/) — per-query result IDs
  (used to compute recall against ground truth).
- [`canvas/pinecone-vs-cosmos.canvas.tsx`](canvas/pinecone-vs-cosmos.canvas.tsx) —
  Cursor canvas with the headline charts.
