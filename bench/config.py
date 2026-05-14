"""Shared config for the Pinecone vs Cosmos DB benchmark.

Everything here is overridable via environment variables so the harness is
dataset-agnostic. See ../infra/env.example.sh for the full list.
"""
from __future__ import annotations

import os
from pathlib import Path

# ───────── Local paths ─────────
DATA_DIR = Path(os.environ.get("BENCH_DATA_DIR", "/data/bench"))
RESULTS_DIR = Path(os.environ.get("BENCH_RESULTS_DIR", "/data/bench/results"))
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# ───────── Pinecone ─────────
PINECONE_API_KEY = os.environ["PINECONE_API_KEY"]
PINECONE_INDEX = os.environ.get("PINECONE_INDEX", "vector-bench")
PINECONE_NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "vectors")

# ───────── Cosmos ─────────
COSMOS_ENDPOINT = os.environ["COSMOS_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_KEY"]
COSMOS_DB = os.environ.get("COSMOS_DB", "bench")
COSMOS_CONTAINER = os.environ.get("COSMOS_CONTAINER", "vectors")

# ───────── Vector geometry ─────────
DIM = int(os.environ.get("VECTOR_DIM", "1024"))
TOP_K = int(os.environ.get("TOP_K", "10"))

# ───────── Workload size ─────────
NUM_LATENCY_QUERIES = int(os.environ.get("NUM_LATENCY_QUERIES", "1000"))
NUM_THROUGHPUT_QUERIES = int(os.environ.get("NUM_THROUGHPUT_QUERIES", "1500"))
NUM_FILTERED_QUERIES = int(os.environ.get("NUM_FILTERED_QUERIES", "500"))
# Concurrency sweep. Pinecone serverless OnDemand caps a single namespace at
# ~100 QPS; the client retries 429s so higher concurrencies plateau at the
# achievable QPS. Cosmos has no such ceiling.
THROUGHPUT_CONCURRENCY_LEVELS = [
    int(x) for x in os.environ.get("THROUGHPUT_CONCURRENCY_LEVELS", "1,2,4,8,16,32").split(",")
]

# ───────── Filtered-query knob ─────────
# The single metadata field used by the filtered-query benchmark. The
# benchmark picks the top-N most-common values as the "common" filter and
# the rarest values as the "rare" filter, both drawn from the actual data.
BENCH_FILTER_FIELD = os.environ.get("BENCH_FILTER_FIELD", "category")

# ───────── Source dataset on Azure Blob ─────────
# The download script expects an account-key-readable container and copies
# every file matching `<container>/<prefix>*.parquet` into DATA_DIR.
AZ_STORAGE_ACCOUNT = os.environ["SRC_STORAGE_ACCOUNT"]
AZ_CONTAINER = os.environ["SRC_CONTAINER"]
AZ_PREFIX = os.environ.get("SRC_PREFIX", "")

# ───────── Cosmos string-field truncation ─────────
# Cosmos has a 2 MB document limit; truncate any single string metadata
# field to this many characters to be safe with very long text fields.
MAX_STRING_FIELD_LEN = int(os.environ.get("MAX_STRING_FIELD_LEN", "32000"))
