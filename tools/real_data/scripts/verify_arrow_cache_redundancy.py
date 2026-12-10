"""Prove (read-only) that the `datasets` Arrow cache duplicates the source Parquet content.

Usage: python -I verify_arrow_cache_redundancy.py <dataset_root> <output_json>

For each split, the Arrow cache shards are streamed in order and compared, chunk by chunk, with the
Parquet rows (same row order, same values after casting to the Parquet schema). Nothing is written
under the dataset root, and nothing is deleted.
"""
import json, sys, time
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

root = Path(sys.argv[1]).resolve()
out_path = Path(sys.argv[2]).resolve()
REV = "dcf724623c45d4b0029521297618eff1a95668ec"
cache = root / "raw/hf_home/datasets/Dingdong-Inc___fresh_retail_net-lt/default/0.0.0" / REV
CHUNK = 200_000


def rechunk(batches, size):
    buf, n = [], 0
    for b in batches:
        buf.append(b); n += b.num_rows
        while n >= size:
            t = pa.Table.from_batches(buf).combine_chunks()
            yield t.slice(0, size)
            rest = t.slice(size)
            buf, n = (rest.to_batches() if rest.num_rows else []), rest.num_rows
    if n:
        yield pa.Table.from_batches(buf).combine_chunks()


def arrow_batches(files):
    for f in files:
        with pa.memory_map(str(f)) as src:
            reader = pa.ipc.open_stream(src)
            for b in reader:
                yield b


R = {"revision": REV, "chunk_rows": CHUNK, "splits": {}}
for split, pattern in (("train", "fresh_retail_net-lt-train-*.arrow"), ("eval", "fresh_retail_net-lt-eval.arrow")):
    t0 = time.perf_counter()
    files = sorted(cache.glob(pattern))
    pf = pq.ParquetFile(root / f"parquet/{split}/{split}.parquet")
    schema = pf.schema_arrow
    rows = mismatched_chunks = 0
    a_iter = rechunk(arrow_batches(files), CHUNK)
    p_iter = rechunk(pf.iter_batches(batch_size=65_536), CHUNK)
    for a, p in zip(a_iter, p_iter, strict=True):
        a = a.select(schema.names).cast(schema)
        if a.num_rows != p.num_rows or not a.equals(p):
            mismatched_chunks += 1
        rows += p.num_rows
    R["splits"][split] = {
        "arrow_files": [f.name for f in files],
        "arrow_bytes": sum(f.stat().st_size for f in files),
        "parquet_rows": pf.metadata.num_rows, "rows_compared": rows,
        "mismatched_chunks": mismatched_chunks,
        "identical": mismatched_chunks == 0 and rows == pf.metadata.num_rows,
        "seconds": round(time.perf_counter() - t0, 1),
    }
R["arrow_cache_bytes_total"] = sum(s["arrow_bytes"] for s in R["splits"].values())
R["all_identical"] = all(s["identical"] for s in R["splits"].values())
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(R, indent=2), encoding="utf-8")
print(json.dumps(R, indent=2))
