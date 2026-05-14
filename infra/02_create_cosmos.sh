#!/usr/bin/env bash
# Step 2: Create the Cosmos DB NoSQL account with the EnableNoSQLVectorSearch
# capability. The container itself is created later from the VM by
# `bench/setup_cosmos.py` because configuring the vector index policy is
# easier from the Python SDK than the CLI.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

echo "[+] Creating Cosmos DB account '$AZ_COSMOS_ACCOUNT' (this takes ~5-10 min)..."
az cosmosdb create \
  --name "$AZ_COSMOS_ACCOUNT" \
  --resource-group "$AZ_RG" \
  --kind GlobalDocumentDB \
  --locations regionName="$AZ_LOCATION" failoverPriority=0 isZoneRedundant=False \
  --capabilities EnableNoSQLVectorSearch \
  --default-consistency-level Session \
  --output none

echo "[+] Cosmos endpoint:"
az cosmosdb show --name "$AZ_COSMOS_ACCOUNT" --resource-group "$AZ_RG" \
  --query documentEndpoint -o tsv

echo "[done] Use ./infra/05_export_cosmos_creds.sh to get COSMOS_ENDPOINT/COSMOS_KEY for the VM."
