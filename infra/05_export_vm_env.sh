#!/usr/bin/env bash
# Step 5: Build the env file the VM needs (with all secrets), and SCP it +
# the bench code over to the VM.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

KEYDIR="$HERE/../.secrets"
KEY="$KEYDIR/bench_vm_key"
VM_IP=$(cat "$KEYDIR/vm_ip.txt")

COSMOS_ENDPOINT=$(az cosmosdb show --name "$AZ_COSMOS_ACCOUNT" --resource-group "$AZ_RG" \
  --query documentEndpoint -o tsv)
COSMOS_KEY=$(az cosmosdb keys list --name "$AZ_COSMOS_ACCOUNT" --resource-group "$AZ_RG" \
  --query primaryMasterKey -o tsv)
SRC_KEY=$(az storage account keys list --account-name "$SRC_STORAGE_ACCOUNT" \
  --query "[0].value" -o tsv)

cat > "$KEYDIR/vm_env.sh" <<EOF
export PINECONE_API_KEY="$PINECONE_API_KEY"
export PINECONE_INDEX="$PINECONE_INDEX"
export PINECONE_NAMESPACE="$PINECONE_NAMESPACE"

export COSMOS_ENDPOINT="$COSMOS_ENDPOINT"
export COSMOS_KEY="$COSMOS_KEY"
export COSMOS_DB="$AZ_COSMOS_DB"
export COSMOS_CONTAINER="$AZ_COSMOS_CONTAINER"

export AZ_STORAGE_KEY="$SRC_KEY"

export BENCH_DATA_DIR="$BENCH_DATA_DIR"
export BENCH_RESULTS_DIR="$BENCH_RESULTS_DIR"
EOF
chmod 600 "$KEYDIR/vm_env.sh"

echo "[+] Pushing bench code + env to VM..."
ssh -i "$KEY" -o StrictHostKeyChecking=accept-new "$AZ_VM_USER@$VM_IP" \
  "rm -rf bench-root && mkdir -p bench-root"
rsync -az -e "ssh -i $KEY" \
  --exclude __pycache__ --exclude '.DS_Store' \
  "$HERE/../bench" \
  "$AZ_VM_USER@$VM_IP:bench-root/"
rsync -az -e "ssh -i $KEY" \
  "$HERE/../requirements.txt" \
  "$HERE/../scripts/setup_vm.sh" \
  "$HERE/../scripts/run_prep.sh" \
  "$HERE/../scripts/run_pinecone_bench.sh" \
  "$HERE/../scripts/run_cosmos_bench.sh" \
  "$AZ_VM_USER@$VM_IP:bench-root/"
scp -i "$KEY" "$KEYDIR/vm_env.sh" "$AZ_VM_USER@$VM_IP:bench-root/env.sh"
ssh -i "$KEY" "$AZ_VM_USER@$VM_IP" 'chmod 600 bench-root/env.sh'

echo "[done] VM is ready. Next: ssh in and bash bench-root/setup_vm.sh"
echo "       ssh -i $KEY $AZ_VM_USER@$VM_IP"
