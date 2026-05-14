"""Download the source parquet dataset from Azure Blob Storage to DATA_DIR.

Account / container / prefix are read from config (which reads them from
env vars SRC_STORAGE_ACCOUNT / SRC_CONTAINER / SRC_PREFIX). The account key
itself is read from $AZ_STORAGE_KEY (kept out of config so it never lands
in a results/log file).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from azure.storage.blob import BlobServiceClient

from bench import config


def main() -> None:
    key = os.environ["AZ_STORAGE_KEY"]
    account = config.AZ_STORAGE_ACCOUNT
    container = config.AZ_CONTAINER
    prefix = config.AZ_PREFIX
    dest = config.DATA_DIR
    dest.mkdir(parents=True, exist_ok=True)

    svc = BlobServiceClient(
        account_url=f"https://{account}.blob.core.windows.net",
        credential=key,
    )
    cc = svc.get_container_client(container)
    total = 0
    for blob in cc.list_blobs(name_starts_with=prefix):
        out = dest / Path(blob.name).name
        if out.exists() and out.stat().st_size == blob.size:
            print(f"skip {blob.name} (already downloaded)")
            continue
        print(f"downloading {blob.name} -> {out} ({blob.size/1e6:.1f} MB)")
        with open(out, "wb") as f:
            stream = cc.download_blob(blob.name, max_concurrency=8)
            stream.readinto(f)
        total += blob.size
    print(f"Done. Total downloaded ~{total/1e9:.2f} GB")


if __name__ == "__main__":
    try:
        main()
    except KeyError as e:
        print(f"Missing env var: {e}", file=sys.stderr)
        sys.exit(2)
