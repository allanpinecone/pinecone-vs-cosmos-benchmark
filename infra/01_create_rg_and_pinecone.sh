#!/usr/bin/env bash
# Step 1: Create the Azure resource group and the Pinecone serverless index.
# Idempotent.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

echo "[+] Creating resource group $AZ_RG in $AZ_LOCATION..."
az group create --name "$AZ_RG" --location "$AZ_LOCATION" --output none

echo "[+] Registering Microsoft.DocumentDB provider (no-op if already registered)..."
az provider register --namespace Microsoft.DocumentDB --wait --output none

echo "[+] Creating Pinecone serverless index $PINECONE_INDEX (cloud=azure, region=$AZ_LOCATION, dim=$VECTOR_DIM)..."
RESP=$(curl -s -X POST "https://api.pinecone.io/indexes" \
  -H "Api-Key: $PINECONE_API_KEY" \
  -H "X-Pinecone-API-Version: 2025-10" \
  -H "Content-Type: application/json" \
  -d "{
    \"name\":\"$PINECONE_INDEX\",
    \"dimension\":$VECTOR_DIM,
    \"metric\":\"cosine\",
    \"spec\":{\"serverless\":{\"cloud\":\"azure\",\"region\":\"$AZ_LOCATION\"}},
    \"deletion_protection\":\"disabled\",
    \"tags\":{\"purpose\":\"benchmark\"}
  }")
echo "  -> $RESP"
echo "[done]"
