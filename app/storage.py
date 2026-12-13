import base64, binascii, functools, hashlib, os, pathlib, re
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", 10 * 1024 * 1024))
MAGIC = [(b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"%PDF-", "application/pdf"), (b"RIFF", "image/webp")]
class StorageError(ValueError): pass

def root():
    p = pathlib.Path(os.environ.get("UPLOAD_DIR", "uploads")); p.mkdir(parents=True, exist_ok=True); return p


class Local:
    name = "local"
    def put(self, h, data):
        p = root() / h
        if not p.exists():
            tmp = root() / f".{h}.tmp"; tmp.write_bytes(data); os.replace(tmp, p)
    def get(self, h):
        p = root() / h
        if not p.exists(): raise StorageError("missing")
        return p.read_bytes()
    def delete(self, h):
        p = root() / h
        if p.exists(): p.unlink(); return True
        return False
    def exists(self, h): return (root() / h).exists()
    def describe(self): return {"backend": "local", "location": str(root())}
    def check(self):
        t = root() / ".healthcheck"; t.write_bytes(b"ok"); t.unlink(); return True


class S3:
    """Any S3-compatible store (AWS S3, Cloudflare R2, MinIO, Hostinger/Backblaze/Wasabi). Credentials come from the usual AWS_* variables or an instance role."""
    name = "s3"
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.bucket = os.environ["S3_BUCKET"]; self.prefix = os.environ.get("S3_PREFIX", "files/")
        self.sse = os.environ.get("S3_SSE", "AES256"); self.kms = os.environ.get("S3_KMS_KEY_ID")
        self.c = boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None, region_name=os.environ.get("S3_REGION") or None,
                              config=Config(retries={"max_attempts": 4, "mode": "standard"}, connect_timeout=5, read_timeout=30, s3={"addressing_style": os.environ.get("S3_ADDRESSING", "auto")}))
    def key(self, h): return self.prefix + h
    def put(self, h, data):
        if self.exists(h): return
        kw = {"Bucket": self.bucket, "Key": self.key(h), "Body": data, "ContentType": "application/octet-stream", "Metadata": {"sha256": h}}
        if self.sse in ("AES256", "aws:kms"):
            kw["ServerSideEncryption"] = self.sse
            if self.sse == "aws:kms" and self.kms: kw["SSEKMSKeyId"] = self.kms
        try: self.c.put_object(**kw)
        except Exception as e: raise StorageError(f"object storage write failed: {type(e).__name__}")
    def get(self, h):
        try: return self.c.get_object(Bucket=self.bucket, Key=self.key(h))["Body"].read()
        except Exception as e:
            code = getattr(e, "response", {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404"): raise StorageError("missing")
            raise StorageError(f"object storage read failed: {type(e).__name__}")
    def exists(self, h):
        try: self.c.head_object(Bucket=self.bucket, Key=self.key(h)); return True
        except Exception: return False
    def delete(self, h):
        ex = self.exists(h)
        if ex: self.c.delete_object(Bucket=self.bucket, Key=self.key(h))
        return ex
    def describe(self): return {"backend": "s3", "location": f"s3://{self.bucket}/{self.prefix}", "endpoint": os.environ.get("S3_ENDPOINT_URL") or "AWS", "encryption": self.sse}
    def check(self):
        self.c.head_bucket(Bucket=self.bucket); return True


@functools.lru_cache(maxsize=4)
def _backend(key):
    return S3() if key[0] == "s3" else Local()


def backend():
    return _backend((os.environ.get("STORAGE_BACKEND", "local").lower(), os.environ.get("S3_BUCKET"), os.environ.get("S3_PREFIX"), os.environ.get("S3_ENDPOINT_URL"), os.environ.get("UPLOAD_DIR")))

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
    """Content-addressed: the object name is the SHA-256 of its bytes, so client filenames never reach the file system or bucket."""
    h = hashlib.sha256(data).hexdigest(); backend().put(h, data); return h

def load(h):
    if not re.fullmatch(r"[0-9a-f]{64}", h): raise StorageError("bad id")
    data = backend().get(h)
    if hashlib.sha256(data).hexdigest() != h: raise StorageError("stored object failed its integrity check")
    return data

def delete(h):
    if not re.fullmatch(r"[0-9a-f]{64}", h): raise StorageError("bad id")
    return backend().delete(h)
