"""Shared utilities for the benchmark."""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import numpy as np
import pyarrow.parquet as pq

from bench import config


def iter_parquet_files() -> Iterator[Path]:
    """Yield every *.parquet file under DATA_DIR in deterministic order."""
    files = sorted(config.DATA_DIR.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"No *.parquet files in {config.DATA_DIR}")
    for f in files:
        yield f


def load_all_vectors() -> tuple[np.ndarray, list[str], list[dict]]:
    """Load every vector + id + parsed metadata into memory.

    Returns:
        vectors: float32 ndarray of shape (N, DIM)
        ids: list of N string ids
        metas: list of N parsed metadata dicts
    """
    vec_chunks: list[np.ndarray] = []
    ids: list[str] = []
    metas: list[dict] = []
    for f in iter_parquet_files():
        table = pq.read_table(str(f))
        df = table.to_pandas()
        # values column is a list of float32 — stack into a 2-D array
        v = np.stack([np.asarray(x, dtype=np.float32) for x in df["values"].tolist()])
        vec_chunks.append(v)
        ids.extend(df["id"].tolist())
        for s in df["metadata"].tolist():
            metas.append(json.loads(s))
    vectors = np.concatenate(vec_chunks, axis=0)
    return vectors, ids, metas


def parse_metadata(meta_value) -> dict:
    """Best-effort parse of the parquet `metadata` column into a dict.

    Accepts: a JSON string, a dict, or anything dict-like. Returns {} if the
    value is None or unparseable.
    """
    if meta_value is None:
        return {}
    if isinstance(meta_value, dict):
        return meta_value
    if isinstance(meta_value, (bytes, bytearray)):
        meta_value = meta_value.decode("utf-8", errors="replace")
    if isinstance(meta_value, str):
        try:
            parsed = json.loads(meta_value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def truncate_strings(d: dict, max_len: int) -> dict:
    """Return a copy of `d` with every string value truncated to max_len.

    Walks one level deep — sufficient for the flat metadata schemas this
    harness expects.
    """
    out: dict = {}
    for k, v in d.items():
        if isinstance(v, str) and len(v) > max_len:
            out[k] = v[:max_len]
        else:
            out[k] = v
    return out


def normalize(vectors: np.ndarray) -> np.ndarray:
    """L2-normalize rows in-place; returns the same array."""
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    vectors /= norms
    return vectors


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, default=str)


def load_json(path: Path):
    with open(path) as f:
        return json.load(f)


@contextmanager
def timer(label: str):
    start = time.perf_counter()
    print(f"[{label}] start...", flush=True)
    yield
    elapsed = time.perf_counter() - start
    print(f"[{label}] done in {elapsed:.2f}s", flush=True)


def percentile(latencies_ms: list[float], p: float) -> float:
    if not latencies_ms:
        return float("nan")
    return float(np.percentile(latencies_ms, p))


def latency_stats(latencies_ms: list[float]) -> dict:
    arr = np.asarray(latencies_ms, dtype=np.float64)
    return {
        "n": int(arr.size),
        "mean_ms": float(arr.mean()),
        "p50_ms": float(np.percentile(arr, 50)),
        "p90_ms": float(np.percentile(arr, 90)),
        "p95_ms": float(np.percentile(arr, 95)),
        "p99_ms": float(np.percentile(arr, 99)),
        "max_ms": float(arr.max()),
        "min_ms": float(arr.min()),
    }


def recall_at_k(predicted_ids: list[list[str]], truth_ids: list[list[str]], k: int) -> float:
    """Average set-overlap recall@k between predicted and ground-truth id lists."""
    assert len(predicted_ids) == len(truth_ids)
    total = 0.0
    for pred, truth in zip(predicted_ids, truth_ids):
        if not truth:
            continue
        truth_set = set(truth[:k])
        pred_set = set(pred[:k])
        total += len(truth_set & pred_set) / len(truth_set)
    return total / len(predicted_ids)
