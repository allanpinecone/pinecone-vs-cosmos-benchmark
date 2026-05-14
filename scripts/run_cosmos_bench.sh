#!/usr/bin/env bash
# Cosmos-side benchmark suite. Run after both ingest + remediation are done.
set -euo pipefail
cd "$HOME/bench-root"
source env.sh
source .venv/bin/activate

LOG=$HOME/bench-root/cosmos_bench.log
echo "== cosmos bench started $(date) ==" | tee -a "$LOG"

# Give DiskANN a moment to settle after the remediation upserts.
sleep 60

python -u -m bench.bench_latency    cosmos 2>&1 | tee -a "$LOG"
python -u -m bench.bench_throughput cosmos 2>&1 | tee -a "$LOG"
python -u -m bench.bench_filtered   cosmos 2>&1 | tee -a "$LOG"
python -u -m bench.compute_recall                2>&1 | tee -a "$LOG"
python -u -m bench.report                        2>&1 | tee -a "$LOG"

echo "== cosmos bench done $(date) ==" | tee -a "$LOG"
echo
echo "Final report: $BENCH_RESULTS_DIR/REPORT.md"
