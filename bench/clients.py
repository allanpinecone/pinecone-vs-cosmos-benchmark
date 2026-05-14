"""Async query clients for Pinecone and Cosmos DB NoSQL.

Both expose:
    async def query(vec: list[float], k: int, filter: dict | None) -> list[str]:
        # returns the top-K matching ids
"""
from __future__ import annotations

import asyncio
import random
from typing import Any

from azure.cosmos.aio import CosmosClient
from pinecone import PineconeAsyncio

from bench import config


async def _retry_429(fn, *, max_tries: int = 8):
    """Retry on 429-style rate-limit responses with exponential backoff + jitter."""
    delay = 0.05
    last: Exception | None = None
    for _ in range(max_tries):
        try:
            return await fn()
        except Exception as e:  # noqa: BLE001
            msg = str(e).lower()
            if "429" in msg or "too many" in msg or "rate limit" in msg or "quota" in msg or "ratelimit" in msg:
                last = e
                await asyncio.sleep(delay + random.uniform(0, delay))
                delay = min(delay * 2, 2.0)
                continue
            raise
    if last is not None:
        raise last
    raise RuntimeError("unreachable")


class PineconeClient:
    def __init__(self) -> None:
        self._pc: PineconeAsyncio | None = None
        self._idx = None

    async def __aenter__(self):
        self._pc = PineconeAsyncio(api_key=config.PINECONE_API_KEY)
        desc = await self._pc.describe_index(name=config.PINECONE_INDEX)
        self._idx = self._pc.IndexAsyncio(host=desc.host)
        await self._idx.__aenter__()
        return self

    async def __aexit__(self, *a):
        if self._idx is not None:
            await self._idx.__aexit__(*a)
        if self._pc is not None:
            await self._pc.__aexit__(*a)

    async def query(self, vec, k: int, filt: dict[str, Any] | None = None) -> list[str]:
        kwargs = dict(
            namespace=config.PINECONE_NAMESPACE,
            vector=vec.tolist() if hasattr(vec, "tolist") else list(vec),
            top_k=k,
            include_metadata=False,
            include_values=False,
        )
        if filt:
            kwargs["filter"] = filt

        async def _do():
            return await self._idx.query(**kwargs)

        resp = await _retry_429(_do)
        matches = getattr(resp, "matches", None)
        if matches is None and isinstance(resp, dict):
            matches = resp.get("matches", [])
        return [m["id"] if isinstance(m, dict) else m.id for m in matches]


class CosmosClient_:
    """Wrapper around azure-cosmos async client for vector top-K."""

    def __init__(self) -> None:
        self._client: CosmosClient | None = None
        self._container = None

    async def __aenter__(self):
        self._client = CosmosClient(config.COSMOS_ENDPOINT, credential=config.COSMOS_KEY)
        await self._client.__aenter__()
        db = self._client.get_database_client(config.COSMOS_DB)
        self._container = db.get_container_client(config.COSMOS_CONTAINER)
        return self

    async def __aexit__(self, *a):
        if self._client is not None:
            await self._client.__aexit__(*a)

    async def query(self, vec, k: int, filt: dict[str, Any] | None = None) -> list[str]:
        vec_list = vec.tolist() if hasattr(vec, "tolist") else list(vec)
        # Cosmos DB NoSQL vector query syntax (per Azure docs):
        #   SELECT TOP @k c.id FROM c [WHERE ...] ORDER BY VectorDistance(c.values, @v)
        where = ""
        params: list[dict[str, Any]] = [
            {"name": "@k", "value": k},
            {"name": "@v", "value": vec_list},
        ]
        # Generic equality / IN filter on any single top-level field. Each
        # entry of `filt` is treated as `<field> = <scalar>` or — if the
        # value is a list — `<field> IN (<list>)`.
        if filt:
            clauses: list[str] = []
            for i, (field, value) in enumerate(filt.items()):
                if not field.replace("_", "").isalnum():
                    raise ValueError(f"unsafe Cosmos field name: {field!r}")
                if isinstance(value, (list, tuple, set)):
                    lits = ",".join(
                        f"'{str(v).replace(chr(39), chr(39) + chr(39))}'" for v in value
                    )
                    clauses.append(f"c.{field} IN ({lits})")
                else:
                    pname = f"@f{i}"
                    clauses.append(f"c.{field} = {pname}")
                    params.append({"name": pname, "value": value})
            if clauses:
                where = "WHERE " + " AND ".join(clauses)
        sql = (
            f"SELECT TOP @k c.id FROM c {where} "
            f"ORDER BY VectorDistance(c.values, @v)"
        )

        async def _do():
            items_iter = self._container.query_items(
                query=sql,
                parameters=params,
            )
            ids: list[str] = []
            async for item in items_iter:
                ids.append(item["id"])
                if len(ids) >= k:
                    break
            return ids

        return await _retry_429(_do)
