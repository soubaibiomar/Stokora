"""Official FreshRetailNet-LT acquisition: datasets.load_dataset at a pinned revision.

HF_HOME must point inside data/external/freshretailnet_lt/raw so the Hub cache
(original Parquet files) and the datasets Arrow cache stay local and Git-ignored.
"""
import datetime, hashlib, json, os, sys, time
from pathlib import Path

REPO = "Dingdong-Inc/FreshRetailNet-LT"
REVISION = sys.argv[1]
ROOT = Path(sys.argv[2]).resolve()
assert os.environ.get("HF_HOME", "").startswith(str(ROOT)), "HF_HOME must be under the dataset root"

from datasets import load_dataset
from huggingface_hub import hf_hub_download
import datasets, huggingface_hub, pyarrow

t0 = time.perf_counter()
started = datetime.datetime.now(datetime.timezone.utc)
ds = load_dataset(REPO, revision=REVISION)
elapsed = time.perf_counter() - t0
card = hf_hub_download(REPO, "README.md", repo_type="dataset", revision=REVISION)

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

hub = Path(os.environ["HF_HOME"]) / "hub"
snap = next(hub.glob(f"datasets--Dingdong-Inc--FreshRetailNet-LT/snapshots/{REVISION}"))
files = []
for p in sorted(snap.rglob("*")):
    if p.is_file():
        files.append({"relative_path": p.relative_to(snap).as_posix(), "local_path": str(p),
                      "size_bytes": p.stat().st_size, "sha256_local": sha256(p)})
out = {
    "repo_id": REPO, "revision": REVISION,
    "download_started_utc": started.isoformat(),
    "download_finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "load_dataset_seconds": round(elapsed, 2),
    "library_versions": {"datasets": datasets.__version__, "huggingface_hub": huggingface_hub.__version__,
                          "pyarrow": pyarrow.__version__, "python": sys.version.split()[0]},
    "splits": {k: {"num_rows": v.num_rows, "features": {n: str(f) for n, f in v.features.items()},
                   "arrow_cache_files": [c["filename"] for c in v.cache_files]} for k, v in ds.items()},
    "snapshot_files": files,
    "card_path": card,
}
json.dump(out, sys.stdout, indent=2)
