#!/usr/bin/env python
"""Copy uploaded files from the local uploads folder to the S3 bucket (run once when switching STORAGE_BACKEND to s3).

Usage: UPLOAD_DIR=/data/uploads S3_BUCKET=... [S3_ENDPOINT_URL=...] python scripts/migrate_storage.py [--dry-run]
Files are copied, never deleted; each is verified against its SHA-256 name first and skipped if already in the bucket.
"""
import hashlib, os, pathlib, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import storage
dry = "--dry-run" in sys.argv
src = storage.Local(); dst = storage.S3()
n = skipped = bad = 0
for p in sorted(pathlib.Path(os.environ.get("UPLOAD_DIR", "uploads")).iterdir()):
    if not re.fullmatch(r"[0-9a-f]{64}", p.name): continue
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != p.name: print("corrupt, skipped:", p.name); bad += 1; continue
    if dst.exists(p.name): skipped += 1; continue
    if not dry: dst.put(p.name, data)
    n += 1
print(f"{'would copy' if dry else 'copied'} {n}, already there {skipped}, corrupt {bad}")
