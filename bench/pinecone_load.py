"""Streaming async upsert into Pinecone (alternative to bulk import).

Reads parquet files row-group by row-group, builds small batches of
records, and submits them with bounded async concurrency. Never
materialises all rows in memory.

Schema requirements for the parquet files in DATA_DIR:
    id        : string
    values    : list<float>  (length must equal config.DIM)
    metadata  : string       (JSON object) OR struct  — passed through as-is

Prefer `bench.pinecone_bulk_import` over this script when possible — it is
strictly faster and consumes no client CPU.
"""
from __future__ import annotations

import asyncio
import time

import pyarrow.parquet as pq
from pinecone import PineconeAsyncio
from tqdm import tqdm

from bench import common, config

BATCH_SIZE = 200
MAX_CONCURRENT = 30


def _iter_record_batches(batch_size: int):
    """Stream all parquet files and yield lists of Pinecone-ready records."""
    buf: list[dict] = []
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
                buf.append({"id": vid, "values": vec, "metadata": meta})
                if len(buf) >= batch_size:
                    yield buf
                    buf = []
    if buf:
        yield buf


async def _upsert_all() -> int:
    total = 0
    async with PineconeAsyncio(api_key=config.PINECONE_API_KEY) as pc:
        desc = await pc.describe_index(name=config.PINECONE_INDEX)
        async with pc.IndexAsyncio(host=desc.host) as idx:
            sem = asyncio.Semaphore(MAX_CONCURRENT)
            pbar = tqdm(unit="vec", desc="pinecone upsert")

            async def _send(batch: list[dict]):
                async with sem:
                    await idx.upsert(vectors=batch, namespace=config.PINECONE_NAMESPACE)
                pbar.update(len(batch))

            tasks: list[asyncio.Task] = []
            for batch in _iter_record_batches(BATCH_SIZE):
                total += len(batch)
                tasks.append(asyncio.create_task(_send(batch)))
                if len(tasks) >= MAX_CONCURRENT * 4:
                    await asyncio.gather(*tasks[: MAX_CONCURRENT * 2])
                    tasks = tasks[MAX_CONCURRENT * 2 :]
            if tasks:
                await asyncio.gather(*tasks)
            pbar.close()
    return total


def main() -> None:
    print(
        f"Streaming-upserting into Pinecone "
        f"'{config.PINECONE_INDEX}/{config.PINECONE_NAMESPACE}'...",
        flush=True,
    )
    t0 = time.perf_counter()
    n = asyncio.run(_upsert_all())
    elapsed = time.perf_counter() - t0
    rate = n / elapsed if elapsed > 0 else 0

    result = {
        "system": "pinecone",
        "method": "streaming_async_upsert",
        "index": config.PINECONE_INDEX,
        "namespace": config.PINECONE_NAMESPACE,
        "num_vectors": n,
        "elapsed_s": elapsed,
        "throughput_vec_per_s": rate,
        "batch_size": BATCH_SIZE,
        "max_concurrent": MAX_CONCURRENT,
    }
    common.save_json(config.RESULTS_DIR / "ingest_pinecone.json", result)
    print(f"\nPinecone ingest done: {n} vectors in {elapsed:.1f}s ({rate:.0f} vec/s)")


if __name__ == "__main__":
    main()
