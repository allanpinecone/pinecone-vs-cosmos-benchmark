#!/usr/bin/env bash
# Ingest both indexes. Pinecone uses bulk-import (server-side); Cosmos uses
# parallel async upserts plus a remediation pass.
#
# Required env (in addition to env.sh):
#   IMPORT_URI  Azure blob URI for Pinecone bulk import. Print from the
#               output of infra/04_create_import_bucket.sh, e.g.
#               https://hollyimportXXXX.blob.core.windows.net/import/dataset
set -euo pipefail
cd "$HOME/bench-root"
source env.sh
source .venv/bin/activate

if [ -z "${IMPORT_URI:-}" ]; then
  echo "ERROR: set IMPORT_URI to the blob URI from infra/04_create_import_bucket.sh" >&2
  exit 2
fi

LOG=$HOME/bench-root/ingest.log
echo "== ingest started $(date) ==" | tee -a "$LOG"

echo "--- pinecone bulk import (server-side, ~9 min) ---" | tee -a "$LOG"
python -u -m bench.pinecone_bulk_import --uri "$IMPORT_URI" 2>&1 | tee -a "$LOG"

echo "--- cosmos parallel upsert (~50 min, 4 procs) ---" | tee -a "$LOG"
python -u -m bench.cosmos_load_parallel --procs 4 2>&1 | tee -a "$LOG"

echo "--- cosmos remediation (recovers any docs missed due to 429) ---" | tee -a "$LOG"
python -u -m bench.cosmos_remediate 2>&1 | tee -a "$LOG"

echo "== ingest done $(date) ==" | tee -a "$LOG"
