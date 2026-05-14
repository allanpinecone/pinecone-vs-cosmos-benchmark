"""Find IDs that didn't make it into Cosmos and upsert just those.

Builds the set of expected IDs from parquet, fetches the set of IDs that already
exist in the container (paged SQL), diffs, and upserts the missing ones with
explicit 429 retry.
"""
from __future__ import annotations

import asyncio
import time

import pyarrow.parquet as pq
from azure.cosmos.aio import CosmosClient
from tqdm import tqdm

from bench import common, config

CONCURRENCY = 100
RETRY_429_MAX = 8


async def _list_existing_ids(container) -> set[str]:
    ids: set[str] = set()
    items = container.query_items(
        query="SELECT VALUE c.id FROM c",
        max_item_count=10_000,
    )
    pbar = tqdm(unit="id", desc="listing existing")
    async for x in items:
        ids.add(x)
        pbar.update(1)
    pbar.close()
    return ids


def _build_doc(vid: str, vec: list[float], meta_raw) -> dict:
    meta = common.truncate_strings(
        common.parse_metadata(meta_raw), config.MAX_STRING_FIELD_LEN
    )
    doc: dict = {"id": vid, "values": vec}
    doc.update(meta)
    return doc


def _iter_all_docs():
    for f in common.iter_parquet_files():
        pf = pq.ParquetFile(str(f))
        for rg in range(pf.metadata.num_row_groups):
            tbl = pf.read_row_group(rg)
            ids = tbl.column("id").to_pylist()
            vectors = tbl.column("values").to_pylist()
            metas = tbl.column("metadata").to_pylist()
            for vid, vec, meta_raw in zip(ids, vectors, metas):
                yield _build_doc(vid, vec, meta_raw)


async def _upsert_with_retry(container, doc, sem) -> bool:
    delay = 0.05
    async with sem:
        for _ in range(RETRY_429_MAX):
            try:
                await container.upsert_item(doc)
                return True
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                if "429" in msg or "TooMany" in msg or "RequestRateTooLarge" in msg:
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4.0)
                    continue
                return False
        return False


async def _amain() -> None:
    async with CosmosClient(config.COSMOS_ENDPOINT, credential=config.COSMOS_KEY) as client:
        db = client.get_database_client(config.COSMOS_DB)
        container = db.get_container_client(config.COSMOS_CONTAINER)

        print("Listing existing ids in Cosmos...", flush=True)
        existing = await _list_existing_ids(container)
        print(f"  existing in Cosmos: {len(existing)}", flush=True)

        print("Streaming parquet to find missing docs...", flush=True)
        missing: list[dict] = []
        n_total = 0
        for doc in _iter_all_docs():
            n_total += 1
            if doc["id"] not in existing:
                missing.append(doc)
        print(f"  total expected: {n_total}", flush=True)
        print(f"  missing:        {len(missing)}", flush=True)

        if not missing:
            print("Nothing to remediate.")
            return

        sem = asyncio.Semaphore(CONCURRENCY)
        ok = 0
        fail = 0
        pbar = tqdm(total=len(missing), unit="doc", desc="upsert missing")

        async def _go(doc):
            nonlocal ok, fail
            res = await _upsert_with_retry(container, doc, sem)
            if res:
                ok += 1
            else:
                fail += 1
            pbar.update(1)

        await asyncio.gather(*[_go(d) for d in missing])
        pbar.close()
        print(f"Remediation: {ok} upserted, {fail} failed (after retries)", flush=True)


def main() -> None:
    t0 = time.perf_counter()
    asyncio.run(_amain())
    print(f"Done in {time.perf_counter() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
