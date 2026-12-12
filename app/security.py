import base64, hashlib, hmac, json, os, time
SECRET = os.environ.get("APP_SECRET", "dev-only-change-me").encode()

def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16)
    d = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return salt.hex() + "$" + d.hex()

def check_pw(pw, stored):
    if not stored: return False
    salt, d = stored.split("$")
    return hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt)).split("$")[1], d)

def make_token(email, ttl=3600):
    body = base64.urlsafe_b64encode(json.dumps({"e": email, "x": int(time.time()) + ttl}).encode()).decode()
    sig = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return body + "." + sig

def read_token(tok):
    try:
        body, sig = tok.split(".")
        if not hmac.compare_digest(hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest(), sig): return None
        p = json.loads(base64.urlsafe_b64decode(body))
        return p["e"] if p["x"] > time.time() else None
    except Exception:
        return None
