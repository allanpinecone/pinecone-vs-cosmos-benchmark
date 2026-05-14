#!/usr/bin/env bash
# Pinecone-side benchmark suite. Safe to run while Cosmos is still ingesting.
set -euo pipefail
cd "$HOME/bench-root"
source env.sh
source .venv/bin/activate

LOG=$HOME/bench-root/pinecone_bench.log
echo "== pinecone bench started $(date) ==" | tee -a "$LOG"

python -u -m bench.bench_latency    pinecone 2>&1 | tee -a "$LOG"
python -u -m bench.bench_throughput pinecone 2>&1 | tee -a "$LOG"
python -u -m bench.bench_filtered   pinecone 2>&1 | tee -a "$LOG"
python -u -m bench.compute_recall                  2>&1 | tee -a "$LOG"

echo "== pinecone bench done $(date) ==" | tee -a "$LOG"
