#!/usr/bin/env bash
# Tear down everything provisioned by infra/01..04. Interactive — prompts
# before doing anything destructive.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

# 1. Pinecone index
echo "[1/3] Pinecone index '$PINECONE_INDEX'"
read -p "      Delete? [y/N] " yn
if [[ "$yn" == "y" || "$yn" == "Y" ]]; then
  curl -s -X DELETE "https://api.pinecone.io/indexes/$PINECONE_INDEX" \
    -H "Api-Key: $PINECONE_API_KEY" \
    -H "X-Pinecone-API-Version: 2025-10"
  echo "      deleted."
else
  echo "      kept."
fi

# 2. Azure resource group (Cosmos, VM, NICs, NSG, public IP, OS disk,
#    import storage account — everything in this RG)
echo "[2/3] Azure resource group '$AZ_RG' (Cosmos + VM + import bucket)"
read -p "      Delete the entire RG? [y/N] " yn
if [[ "$yn" == "y" || "$yn" == "Y" ]]; then
  az group delete --name "$AZ_RG" --yes --no-wait
  echo "      delete in progress (no-wait)."
else
  echo "      kept."
fi

# 3. Revoke the temporary Storage Blob Data Reader on the source dataset SA
#    (only present if it lives in the current subscription).
echo "[3/3] Revoking own Storage Blob Data Reader on '$SRC_STORAGE_ACCOUNT' (best-effort)"
USER_OID=$(az ad signed-in-user show --query id -o tsv)
SRC_SA_ID=$(az storage account list --query "[?name=='$SRC_STORAGE_ACCOUNT'].id" -o tsv 2>/dev/null || true)
if [ -n "$SRC_SA_ID" ]; then
  az role assignment delete --assignee "$USER_OID" \
    --role "Storage Blob Data Reader" --scope "$SRC_SA_ID" 2>/dev/null || true
  echo "      done."
else
  echo "      source storage account not in current subscription; skipping."
fi

echo
echo "Local .secrets/ folder still has the SSH key, env vars, and import URI."
echo "Wipe it manually if you want a clean slate:  rm -rf $HERE/../.secrets"
