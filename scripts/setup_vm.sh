#!/usr/bin/env bash
# Run on the benchmark VM after the bench/ tree has been rsynced over.
# Idempotent.

set -euo pipefail

echo "== apt deps =="
sudo apt-get update -y
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3.11 python3.11-venv python3-pip \
    build-essential git rsync htop tmux jq

echo "== mount big data disk (use ephemeral resource disk if available, else /var/data) =="
if [ -e /dev/disk/cloud/azure_resource-part1 ] && ! mountpoint -q /mnt; then
  sudo mkdir -p /mnt
fi
# Dsv5 sizes have no ephemeral resource disk; everything lives on the OS disk.
# Pull the data dir from the env if env.sh has been sourced; default to /data/bench.
DATA_DIR="${BENCH_DATA_DIR:-/data/bench}"
RESULTS_DIR="${BENCH_RESULTS_DIR:-$DATA_DIR/results}"
sudo mkdir -p "$DATA_DIR" "$RESULTS_DIR"
sudo chown -R "$USER:$USER" "$(dirname "$DATA_DIR")"

echo "== python venv =="
cd "$HOME/bench-root"
if [ ! -d .venv ]; then
  python3.11 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip wheel
pip install -r requirements.txt
echo "Done."
