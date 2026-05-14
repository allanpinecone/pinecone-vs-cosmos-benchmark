"""Pinecone serverless bulk import from Azure Blob Storage.

Triggers an asynchronous import job over an Azure Blob URI that is laid out
exactly as Pinecone expects:

    https://<account>.blob.core.windows.net/<container>/<import-dir>/
        <namespace-A>/
            *.parquet
        <namespace-B>/
            *.parquet

Notes (the gotchas we hit during the live run):

  * The URI must point INTO the container — passing the container root
    (`.../<container>`) makes Pinecone respond "No Parquet files found".
    The URI must be at least one path segment deep (e.g. `.../<container>/dataset`).
  * The container must allow anonymous LIST. `--public-access blob` is not
    enough; you need `--public-access container`. Without LIST you'll see a
    401 NoAuthenticationInformation error from the import job.
  * For private containers, set up an Azure Blob Storage integration in the
    Pinecone console and pass `integration_id`.
  * Pinecone bulk import refuses to write into an existing namespace.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import httpx

from bench import common, config

POLL_INTERVAL_S = 15


def _api(host: str, key: str) -> httpx.Client:
    return httpx.Client(
        base_url=f"https://{host}",
        headers={"Api-Key": key, "X-Pinecone-API-Version": "2025-10"},
        timeout=30,
    )


def start_import(
    *,
    index_host: str,
    api_key: str,
    uri: str,
    integration_id: str | None = None,
    error_mode: str = "continue",
) -> str:
    """Kick off a bulk import. Returns the import id."""
    body: dict = {"uri": uri, "errorMode": {"onError": error_mode}}
    if integration_id:
        body["integrationId"] = integration_id
    with _api(index_host, api_key) as client:
        r = client.post("/bulk/imports", json=body)
        r.raise_for_status()
        return r.json()["id"]


def get_import(*, index_host: str, api_key: str, import_id: str) -> dict:
    with _api(index_host, api_key) as client:
        r = client.get(f"/bulk/imports/{import_id}")
        r.raise_for_status()
        return r.json()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--uri",
        required=True,
        help="Azure blob URI of the import directory, e.g. "
        "https://acct.blob.core.windows.net/container/dataset",
    )
    ap.add_argument("--integration-id", default=None,
                    help="Pinecone storage integration id (required for private buckets).")
    ap.add_argument("--no-poll", action="store_true",
                    help="Print the import id and exit; do not block on completion.")
    args = ap.parse_args()

    # Resolve index host
    with httpx.Client(
        base_url="https://api.pinecone.io",
        headers={"Api-Key": config.PINECONE_API_KEY,
                 "X-Pinecone-API-Version": "2025-10"},
        timeout=30,
    ) as control:
        r = control.get(f"/indexes/{config.PINECONE_INDEX}")
        r.raise_for_status()
        host = r.json()["host"]

    print(f"index host: {host}", flush=True)
    print(f"importing from: {args.uri}", flush=True)
    import_id = start_import(
        index_host=host,
        api_key=config.PINECONE_API_KEY,
        uri=args.uri,
        integration_id=args.integration_id,
    )
    print(f"started import id={import_id}", flush=True)
    if args.no_poll:
        return

    t0 = time.perf_counter()
    last_pct = -1
    while True:
        info = get_import(
            index_host=host, api_key=config.PINECONE_API_KEY, import_id=import_id
        )
        status = info["status"]
        pct = info.get("percentComplete", 0)
        if pct != last_pct:
            print(f"  status={status} pct={pct} records={info.get('recordsImported', 0)}",
                  flush=True)
            last_pct = pct
        if status in {"Completed", "Failed", "Cancelled"}:
            elapsed = time.perf_counter() - t0
            n = info.get("recordsImported", 0)
            rate = n / elapsed if elapsed > 0 else 0
            result = {
                "system": "pinecone",
                "method": "bulk_import_from_azure_blob",
                "index": config.PINECONE_INDEX,
                "namespace": config.PINECONE_NAMESPACE,
                "num_vectors": n,
                "elapsed_s": elapsed,
                "throughput_vec_per_s": rate,
                "import_id": import_id,
                "source_uri": args.uri,
                "status": status,
                "info": info,
            }
            common.save_json(config.RESULTS_DIR / "ingest_pinecone.json", result)
            if status != "Completed":
                print(f"\nImport finished with status={status}: {info.get('error')}",
                      file=sys.stderr)
                sys.exit(2)
            print(f"\nDone: {n} vectors in {elapsed:.1f}s ({rate:.0f} vec/s).")
            return
        time.sleep(POLL_INTERVAL_S)


if __name__ == "__main__":
    main()
