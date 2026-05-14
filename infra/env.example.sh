# Copy this to ./env.sh in the repo root and fill in real values.
# env.sh is gitignored.

# ───────── Pinecone ─────────
export PINECONE_API_KEY="pcsk_..."
export PINECONE_INDEX="vector-bench"
export PINECONE_NAMESPACE="vectors"

# ───────── Azure ─────────
export AZ_RG="vector-bench-rg"
export AZ_LOCATION="eastus2"           # currently the only Azure region with Pinecone serverless
export AZ_VM_NAME="bench-vm"
export AZ_VM_SIZE="Standard_D8s_v5"
export AZ_VM_USER="azureuser"

# Globally-unique. Leave the random suffix or replace with your own.
export AZ_COSMOS_ACCOUNT="vbench-$(openssl rand -hex 3)"
export AZ_COSMOS_DB="bench"
export AZ_COSMOS_CONTAINER="vectors"
export AZ_COSMOS_AUTOSCALE_MAX_RU=100000

# Public-read storage account used to stage parquet for Pinecone bulk import.
# Globally-unique, lowercase, 3-24 chars.
export AZ_IMPORT_SA="vbenchimport$(openssl rand -hex 3)"
export AZ_IMPORT_CONTAINER="import"
# Subpath under the container; required (Pinecone bulk import won't accept the
# container root). Final layout is:
#   <account>/<container>/<import-dir>/<namespace>/*.parquet
export AZ_IMPORT_DIR="dataset"

# ───────── Source dataset on Azure Blob ─────────
# The download script reads SRC_STORAGE_ACCOUNT/SRC_CONTAINER/SRC_PREFIX
# (and uses AZ_STORAGE_KEY for the actual fetch — set on the VM only).
# Required parquet schema:
#   id        : string
#   values    : list<float>   (length must equal VECTOR_DIM)
#   metadata  : string        (JSON object) OR struct  — keys are flattened
export SRC_STORAGE_ACCOUNT="your-storage-acct"
export SRC_CONTAINER="your-container"
export SRC_PREFIX=""

# ───────── Vector geometry & workload size ─────────
export VECTOR_DIM=1024
export TOP_K=10
export NUM_LATENCY_QUERIES=1000
export NUM_THROUGHPUT_QUERIES=1500
export NUM_FILTERED_QUERIES=500
export THROUGHPUT_CONCURRENCY_LEVELS="1,2,4,8,16,32"

# Single metadata field used for the filtered-query benchmark. Must exist
# on every record. The benchmark picks the top-3 most-common values as the
# "common" filter and rarer values as the "rare" filter.
export BENCH_FILTER_FIELD="category"

# ───────── Local paths on the VM ─────────
export BENCH_DATA_DIR="/data/bench"
export BENCH_RESULTS_DIR="/data/bench/results"
