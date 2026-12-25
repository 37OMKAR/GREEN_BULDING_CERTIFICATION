import base64, hashlib, hmac, json, os, secrets, struct, time
from .config import env
SECRET = env("APP_SECRET", "dev-only-change-me").encode()

def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16)
    d = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return salt.hex() + "$" + d.hex()

def check_pw(pw, stored):
    if not stored: return False
    salt, d = stored.split("$")
    return hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt)).split("$")[1], d)

def make_token(email, ttl=3600, jti=None, scope="full", iat=None):
    p = {"e": email, "x": int(time.time()) + ttl, "s": scope, "i": iat or int(time.time())}
    if jti: p["j"] = jti
    body = base64.urlsafe_b64encode(json.dumps(p).encode()).decode()
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig

def read_claims(tok):
    """Verified, unexpired token claims as a dict (e=email, j=session id, s=scope, i=issued-at), else None."""
    try:
        body, sig = tok.split(".")
        if not hmac.compare_digest(hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest(), sig): return None
        p = json.loads(base64.urlsafe_b64decode(body))
        return p if p["x"] > time.time() else None
    except Exception:
        return None

def read_token(tok):
    p = read_claims(tok)
    return p["e"] if p else None

def new_jti(): return secrets.token_urlsafe(16)

# ---- TOTP (RFC 6238, SHA-1, 6 digits, 30 s) ----
def new_totp_secret(): return base64.b32encode(os.urandom(20)).decode().rstrip("=")

def _hotp(secret, counter):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7fffffff) % 1_000_000)

def totp_now(secret, at=None): return _hotp(secret, int((at or time.time()) // 30))

def totp_verify(secret, code, last_step=0, at=None):
    """Return the matched time step (accepts +-1 step of clock drift) or None. Steps <= last_step are refused (replay)."""
    code = (code or "").strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6): return None
    cur = int((at or time.time()) // 30)
    for st in (cur - 1, cur, cur + 1):
        if st > (last_step or 0) and hmac.compare_digest(_hotp(secret, st), code): return st
    return None

def otpauth_uri(secret, email, issuer="GreenCert"):
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(email)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"

# ---- encryption of the TOTP secret at rest (Fernet; key from MFA_ENC_KEY or derived from APP_SECRET) ----
def _fernet():
    from cryptography.fernet import Fernet
    k = os.environ.get("MFA_ENC_KEY")
    key = k.encode() if k else base64.urlsafe_b64encode(hashlib.sha256(b"mfa|" + SECRET).digest())
    return Fernet(key)

def enc_secret(s): return _fernet().encrypt(s.encode()).decode()
def dec_secret(s): return _fernet().decrypt(s.encode()).decode()

# ---- recovery codes ----
def new_recovery_codes(n=8):
    return ["%s-%s" % (secrets.token_hex(2), secrets.token_hex(2)) for _ in range(n)]

def hash_recovery(code): return hashlib.sha256(SECRET + b"|rc|" + code.strip().lower().encode()).hexdigest()

DUMMY_HASH = None
def burn_time(pw):
    """Spend the same time as a real check so unknown emails are not distinguishable by latency."""
    global DUMMY_HASH
    if DUMMY_HASH is None: DUMMY_HASH = hash_pw("dummy")
    check_pw(pw, DUMMY_HASH)
