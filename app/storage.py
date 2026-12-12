import base64, binascii, hashlib, os, pathlib, re
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 10 * 1024 * 1024))
MAGIC = [(b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"%PDF-", "application/pdf"), (b"RIFF", "image/webp")]
class StorageError(ValueError): pass

def root():
    p = pathlib.Path(os.environ.get("UPLOAD_DIR", "uploads")); p.mkdir(parents=True, exist_ok=True); return p

def sniff(data):
    for sig, mime in MAGIC:
        if data.startswith(sig) and (mime != "image/webp" or data[8:12] == b"WEBP"): return mime
    raise StorageError("unsupported file type (allowed: JPEG, PNG, WebP, PDF)")

def decode(b64):
    try: data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError): raise StorageError("content is not valid base64")
    if not data: raise StorageError("empty file")
    if len(data) > MAX_BYTES: raise StorageError(f"file exceeds {MAX_BYTES} bytes")
    return data

def save(data):
    """Content-addressed: file name is its SHA-256, so client filenames never touch the filesystem."""
    h = hashlib.sha256(data).hexdigest(); path = root() / h
    if not path.exists(): path.write_bytes(data)
    return h

def load(h):
    if not re.fullmatch(r"[0-9a-f]{64}", h): raise StorageError("bad id")
    p = root() / h
    if not p.exists(): raise StorageError("missing")
    return p.read_bytes()
