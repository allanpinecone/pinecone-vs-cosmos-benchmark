#!/usr/bin/env bash
# Pre-benchmark steps that run on the VM:
#  1. download the source dataset from blob
#  2. sample queries
#  3. create the Cosmos container with the DiskANN vector index
#  4. compute brute-force ground-truth top-K for the query set
set -euo pipefail
cd "$HOME/bench-root"
source env.sh
source .venv/bin/activate

LOG=$HOME/bench-root/prep.log
echo "== prep started $(date) ==" | tee -a "$LOG"

echo "--- download_data ---" | tee -a "$LOG"
python -u -m bench.download_data 2>&1 | tee -a "$LOG"

echo "--- prep_queries ---" | tee -a "$LOG"
python -u -m bench.prep_queries 2>&1 | tee -a "$LOG"

echo "--- setup_cosmos ---" | tee -a "$LOG"
python -u -m bench.setup_cosmos 2>&1 | tee -a "$LOG"

echo "--- ground_truth ---" | tee -a "$LOG"
python -u -m bench.ground_truth 2>&1 | tee -a "$LOG"

echo "== prep done $(date) ==" | tee -a "$LOG"
