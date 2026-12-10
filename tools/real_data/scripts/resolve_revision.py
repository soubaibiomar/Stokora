"""Resolve the exact Hugging Face revision and per-file Hub metadata for FreshRetailNet-LT."""
import json, sys, datetime
from huggingface_hub import HfApi

REPO = "Dingdong-Inc/FreshRetailNet-LT"
api = HfApi()
info = api.dataset_info(REPO, files_metadata=True)
out = {
    "repo_id": REPO,
    "resolved_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "sha": info.sha,
    "last_modified": info.last_modified.isoformat() if info.last_modified else None,
    "gated": getattr(info, "gated", None),
    "private": info.private,
    "card_license": (info.card_data or {}).get("license") if info.card_data else None,
    "tags": info.tags,
    "files": [
        {"path": s.rfilename, "size": s.size,
         "lfs_sha256": (s.lfs.sha256 if s.lfs else None),
         "blob_id": s.blob_id}
        for s in info.siblings
    ],
}
json.dump(out, sys.stdout, indent=2, default=str)
