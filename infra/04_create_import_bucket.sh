#!/usr/bin/env bash
# Step 4: Create a public-read storage account, copy the source parquet from
# the private dataset bucket, and arrange it so Pinecone can bulk-import.
#
# IMPORTANT: Pinecone bulk import requires the URI to point INTO the
# container at a sub-path (NOT the container root) and the container to
# allow anonymous LIST. So we lay the data out as:
#
#     <account>/<container>/<import-dir>/<namespace>/*.parquet
#
# and pass the URI as `https://.../<container>/<import-dir>`.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

KEYDIR="$HERE/../.secrets"

# Try to grant ourselves Storage Blob Data Reader on the source storage
# account (best-effort; only works if it lives in the current subscription).
# We then unconditionally pull the account key, which is what's actually
# used for the server-side copy.
echo "[+] Resolving source storage account '$SRC_STORAGE_ACCOUNT'..."
USER_OID=$(az ad signed-in-user show --query id -o tsv)
SRC_SA_ID=$(az storage account list --query "[?name=='$SRC_STORAGE_ACCOUNT'].id" -o tsv 2>/dev/null || true)
if [ -n "$SRC_SA_ID" ]; then
  az role assignment create --assignee-object-id "$USER_OID" --assignee-principal-type User \
    --role "Storage Blob Data Reader" --scope "$SRC_SA_ID" --output none 2>/dev/null || true
fi

if ! SRC_KEY=$(az storage account keys list --account-name "$SRC_STORAGE_ACCOUNT" \
                 --query "[0].value" -o tsv 2>/dev/null); then
  echo "ERROR: cannot read keys for source storage account '$SRC_STORAGE_ACCOUNT'." >&2
  echo "       This script needs the source SA to be in your subscription so we" >&2
  echo "       can copy parquet from it. If it's external, generate a SAS URL or" >&2
  echo "       upload the parquet directly into \$AZ_IMPORT_SA/\$AZ_IMPORT_CONTAINER/\$AZ_IMPORT_DIR/<namespace>/" >&2
  exit 1
fi

echo "[+] Creating import storage account '$AZ_IMPORT_SA' (public-blob enabled)..."
az storage account create --name "$AZ_IMPORT_SA" --resource-group "$AZ_RG" \
  --location "$AZ_LOCATION" --sku Standard_LRS --allow-blob-public-access true \
  --output none

IMPORT_KEY=$(az storage account keys list --account-name "$AZ_IMPORT_SA" \
  --resource-group "$AZ_RG" --query "[0].value" -o tsv)

echo "[+] Creating container '$AZ_IMPORT_CONTAINER' with --public-access container..."
az storage container create --name "$AZ_IMPORT_CONTAINER" \
  --account-name "$AZ_IMPORT_SA" --account-key "$IMPORT_KEY" \
  --public-access container --output none

# Pinecone bulk import requires the layout
#   <container>/<import-dir>/<namespace>/*.parquet
# so we always nest the source files under a $PINECONE_NAMESPACE directory
# inside the import-dir, regardless of the source prefix shape.
echo "[+] Server-side copying parquet from $SRC_STORAGE_ACCOUNT/$SRC_CONTAINER/$SRC_PREFIX"
echo "    -> $AZ_IMPORT_SA/$AZ_IMPORT_CONTAINER/$AZ_IMPORT_DIR/$PINECONE_NAMESPACE/..."
SRC_BLOBS=$(az storage blob list --account-name "$SRC_STORAGE_ACCOUNT" \
  --account-key "$SRC_KEY" --container-name "$SRC_CONTAINER" \
  --prefix "$SRC_PREFIX" --query "[?ends_with(name, '.parquet')].name" -o tsv)
if [ -z "$SRC_BLOBS" ]; then
  echo "ERROR: no *.parquet blobs under $SRC_CONTAINER/$SRC_PREFIX" >&2
  exit 1
fi
for BLOB in $SRC_BLOBS; do
  BASE=$(basename "$BLOB")
  DST="$AZ_IMPORT_DIR/$PINECONE_NAMESPACE/$BASE"
  az storage blob copy start \
    --account-name "$AZ_IMPORT_SA" --account-key "$IMPORT_KEY" \
    --destination-container "$AZ_IMPORT_CONTAINER" --destination-blob "$DST" \
    --source-account-name "$SRC_STORAGE_ACCOUNT" --source-account-key "$SRC_KEY" \
    --source-container "$SRC_CONTAINER" --source-blob "$BLOB" \
    --output none
  echo "    started: $BLOB -> $DST"
done

echo "[+] Waiting for copies to finish..."
SRC_BYTES=$(az storage blob list --account-name "$SRC_STORAGE_ACCOUNT" \
  --account-key "$SRC_KEY" --container-name "$SRC_CONTAINER" --prefix "$SRC_PREFIX" \
  --query "[].properties.contentLength" -o tsv | awk '{s+=$1} END {print s}')
for try in $(seq 1 60); do
  CUR=$(az storage blob list --account-name "$AZ_IMPORT_SA" --account-key "$IMPORT_KEY" \
    --container-name "$AZ_IMPORT_CONTAINER" --prefix "$AZ_IMPORT_DIR/" \
    --query "[].properties.contentLength" -o tsv | awk '{s+=$1} END {print s}')
  printf "  [try %2d] %s/%s bytes\n" "$try" "${CUR:-0}" "$SRC_BYTES"
  if [ "$CUR" = "$SRC_BYTES" ]; then break; fi
  sleep 6
done

URI="https://$AZ_IMPORT_SA.blob.core.windows.net/$AZ_IMPORT_CONTAINER/$AZ_IMPORT_DIR"
echo "$URI" > "$KEYDIR/import_uri.txt"
echo "[done] Pinecone import URI: $URI"
echo "Hand this to: python -m bench.pinecone_bulk_import --uri \"$URI\""
