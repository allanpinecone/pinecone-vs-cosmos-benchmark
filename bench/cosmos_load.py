"""Streaming async upsert into Cosmos DB NoSQL.

Schema requirements for the parquet files in DATA_DIR:
    id        : string
    values    : list<float>  (length must equal config.DIM)
    metadata  : string       (JSON object) OR struct  — flattened to top level

For larger datasets prefer `cosmos_load_parallel.py` (4× CPU usage) plus
`cosmos_remediate.py` (recovers any docs lost to 429 throttling).
"""
from __future__ import annotations

import asyncio
import time

import pyarrow.parquet as pq
from azure.cosmos.aio import CosmosClient
from tqdm import tqdm

from bench import common, config

MAX_CONCURRENT = 200
QUEUE_DEPTH = MAX_CONCURRENT * 4


def _iter_documents():
    for f in common.iter_parquet_files():
        pf = pq.ParquetFile(str(f))
        for rg in range(pf.metadata.num_row_groups):
            tbl = pf.read_row_group(rg)
            ids = tbl.column("id").to_pylist()
            vectors = tbl.column("values").to_pylist()
            metas = tbl.column("metadata").to_pylist()
            for vid, vec, meta_raw in zip(ids, vectors, metas):
                meta = common.truncate_strings(
                    common.parse_metadata(meta_raw), config.MAX_STRING_FIELD_LEN
                )
                # Flatten metadata to top level so Cosmos filter expressions
                # can reference fields directly (e.g. WHERE c.<field> = ...).
                doc: dict = {"id": vid, "values": vec}
                doc.update(meta)
                yield doc


async def _upsert_all() -> tuple[int, int]:
    n_ok = 0
    n_err = 0
    pbar = tqdm(unit="doc", desc="cosmos upsert")

    async with CosmosClient(config.COSMOS_ENDPOINT, credential=config.COSMOS_KEY) as client:
        db = client.get_database_client(config.COSMOS_DB)
        container = db.get_container_client(config.COSMOS_CONTAINER)
        sem = asyncio.Semaphore(MAX_CONCURRENT)

        async def _send(doc):
            nonlocal n_ok, n_err
            async with sem:
                try:
                    await container.upsert_item(doc)
                    n_ok += 1
                except Exception as e:  # noqa: BLE001
                    n_err += 1
                    if n_err <= 5:
                        print(f"  err: {type(e).__name__}: {str(e)[:200]}", flush=True)
            pbar.update(1)

        tasks: list[asyncio.Task] = []
        for doc in _iter_documents():
            tasks.append(asyncio.create_task(_send(doc)))
            if len(tasks) >= QUEUE_DEPTH:
                await asyncio.gather(*tasks[: QUEUE_DEPTH // 2])
                tasks = tasks[QUEUE_DEPTH // 2 :]
        if tasks:
            await asyncio.gather(*tasks)
    pbar.close()
    return n_ok, n_err


def main() -> None:
    print(
        f"Streaming-upserting into Cosmos '{config.COSMOS_DB}/{config.COSMOS_CONTAINER}' "
        f"(concurrency={MAX_CONCURRENT})...",
        flush=True,
    )
    t0 = time.perf_counter()
    n_ok, n_err = asyncio.run(_upsert_all())
    elapsed = time.perf_counter() - t0
    rate = n_ok / elapsed if elapsed > 0 else 0

    result = {
        "system": "cosmos_nosql_diskann",
        "method": "streaming_async_upsert",
        "database": config.COSMOS_DB,
        "container": config.COSMOS_CONTAINER,
        "num_vectors": n_ok,
        "num_errors": n_err,
        "elapsed_s": elapsed,
        "throughput_vec_per_s": rate,
        "max_concurrent": MAX_CONCURRENT,
    }
    common.save_json(config.RESULTS_DIR / "ingest_cosmos.json", result)
    print(f"\nCosmos ingest done: {n_ok} OK, {n_err} errors in {elapsed:.1f}s ({rate:.0f} vec/s)")


if __name__ == "__main__":
    main()
