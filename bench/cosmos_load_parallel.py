"""Parallel Cosmos DB upsert: one process per parquet file, async client inside.

Each child process owns a subset of parquet files and runs an async upserter
with bounded concurrency. Together they exceed what a single Python event loop
can drive.

Usage:
    python -m bench.cosmos_load_parallel --procs 4
"""
from __future__ import annotations

import argparse
import asyncio
import multiprocessing as mp
import time

import pyarrow.parquet as pq
from azure.cosmos.aio import CosmosClient
from tqdm import tqdm

from bench import common, config

MAX_CONCURRENT_PER_PROC = 150


def _docs_from_file(path: str):
    pf = pq.ParquetFile(path)
    for rg in range(pf.metadata.num_row_groups):
        tbl = pf.read_row_group(rg)
        ids = tbl.column("id").to_pylist()
        vectors = tbl.column("values").to_pylist()
        metas = tbl.column("metadata").to_pylist()
        for vid, vec, meta_raw in zip(ids, vectors, metas):
            meta = common.truncate_strings(
                common.parse_metadata(meta_raw), config.MAX_STRING_FIELD_LEN
            )
            doc: dict = {"id": vid, "values": vec}
            doc.update(meta)
            yield doc


async def _upsert_files(files: list[str], proc_id: int, queue: mp.Queue) -> tuple[int, int]:
    n_ok = 0
    n_err = 0
    async with CosmosClient(config.COSMOS_ENDPOINT, credential=config.COSMOS_KEY) as client:
        db = client.get_database_client(config.COSMOS_DB)
        container = db.get_container_client(config.COSMOS_CONTAINER)
        sem = asyncio.Semaphore(MAX_CONCURRENT_PER_PROC)

        async def _send(doc):
            nonlocal n_ok, n_err
            async with sem:
                try:
                    await container.upsert_item(doc)
                    n_ok += 1
                except Exception:  # noqa: BLE001
                    n_err += 1
            if (n_ok + n_err) % 200 == 0:
                queue.put((proc_id, n_ok, n_err))

        tasks: list[asyncio.Task] = []
        QUEUE_DEPTH = MAX_CONCURRENT_PER_PROC * 4
        for path in files:
            for doc in _docs_from_file(path):
                tasks.append(asyncio.create_task(_send(doc)))
                if len(tasks) >= QUEUE_DEPTH:
                    await asyncio.gather(*tasks[: QUEUE_DEPTH // 2])
                    tasks = tasks[QUEUE_DEPTH // 2 :]
        if tasks:
            await asyncio.gather(*tasks)
    queue.put((proc_id, n_ok, n_err))  # final
    return n_ok, n_err


def _worker(proc_id: int, files: list[str], queue: mp.Queue) -> None:
    asyncio.run(_upsert_files(files, proc_id, queue))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=4)
    args = ap.parse_args()

    all_files = [str(p) for p in common.iter_parquet_files()]
    # Round-robin partition across procs so total work is balanced
    parts: list[list[str]] = [[] for _ in range(args.procs)]
    for i, f in enumerate(all_files):
        parts[i % args.procs].append(f)
    print(f"Launching {args.procs} workers; files per worker: "
          f"{[len(p) for p in parts]}", flush=True)

    queue: mp.Queue = mp.Queue()
    procs = []
    for pi in range(args.procs):
        p = mp.Process(target=_worker, args=(pi, parts[pi], queue), daemon=False)
        p.start()
        procs.append(p)

    t0 = time.perf_counter()
    counts = [(0, 0)] * args.procs
    pbar = tqdm(unit="doc", desc="cosmos parallel upsert")

    while any(p.is_alive() for p in procs):
        try:
            pi, ok, err = queue.get(timeout=2)
            old_ok, old_err = counts[pi]
            delta = (ok - old_ok) + (err - old_err)
            counts[pi] = (ok, err)
            pbar.update(max(delta, 0))
        except Exception:  # noqa: BLE001
            pass
    for p in procs:
        p.join()
    # drain any final messages
    try:
        while True:
            pi, ok, err = queue.get_nowait()
            counts[pi] = (ok, err)
    except Exception:  # noqa: BLE001
        pass
    pbar.close()

    elapsed = time.perf_counter() - t0
    total_ok = sum(c[0] for c in counts)
    total_err = sum(c[1] for c in counts)
    rate = total_ok / elapsed if elapsed else 0

    result = {
        "system": "cosmos_nosql_diskann",
        "method": f"async_parallel_{args.procs}proc",  # remediation pass appended downstream

        "database": config.COSMOS_DB,
        "container": config.COSMOS_CONTAINER,
        "num_vectors": total_ok,
        "num_errors": total_err,
        "elapsed_s": elapsed,
        "throughput_vec_per_s": rate,
        "max_concurrent_per_proc": MAX_CONCURRENT_PER_PROC,
    }
    common.save_json(config.RESULTS_DIR / "ingest_cosmos.json", result)
    print(f"\nCosmos parallel ingest done: {total_ok} OK, {total_err} errors "
          f"in {elapsed:.1f}s ({rate:.0f} vec/s)")


if __name__ == "__main__":
    mp.set_start_method("spawn", force=True)
    main()
