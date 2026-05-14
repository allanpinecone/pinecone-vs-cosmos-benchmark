#!/usr/bin/env bash
# Step 3: Create the benchmark VM with an SSH key, open port 22 from internet.
# Idempotent for the VM itself; will fail loudly if the keypair already exists.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../env.sh"

KEYDIR="$HERE/../.secrets"
KEY="$KEYDIR/bench_vm_key"
mkdir -p "$KEYDIR"
chmod 700 "$KEYDIR"

if [ ! -f "$KEY" ]; then
  echo "[+] Generating SSH keypair at $KEY..."
  ssh-keygen -t ed25519 -f "$KEY" -N "" -C "$AZ_VM_NAME"
fi

echo "[+] Creating VM '$AZ_VM_NAME' ($AZ_VM_SIZE) in $AZ_LOCATION..."
az vm create \
  --resource-group "$AZ_RG" \
  --name "$AZ_VM_NAME" \
  --location "$AZ_LOCATION" \
  --image Ubuntu2204 \
  --size "$AZ_VM_SIZE" \
  --admin-username "$AZ_VM_USER" \
  --ssh-key-values "$KEY.pub" \
  --public-ip-sku Standard \
  --nsg-rule SSH \
  --storage-sku Premium_LRS \
  --os-disk-size-gb 128 \
  --output json > "$KEYDIR/vm_create.json"

VM_IP=$(jq -r .publicIpAddress "$KEYDIR/vm_create.json")
echo "$VM_IP" > "$KEYDIR/vm_ip.txt"
echo "[+] VM is up at $VM_IP"
echo "    SSH:  ssh -i $KEY $AZ_VM_USER@$VM_IP"
