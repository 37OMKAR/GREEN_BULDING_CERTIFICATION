"""OpenID Connect sign-in (authorisation code flow with PKCE). Works with any standards-based provider (Microsoft Entra ID, Google, Okta, Keycloak...)."""
import base64
import hashlib
import os
import secrets
import urllib.parse
import httpx, jwt

TIMEOUT = 10
ALGS = ["RS256", "RS384", "RS512", "ES256", "ES384"]
SAFE_ROLES = ("owner", "consultant", "contractor", "facility_manager", "investor", "regulator")   # roles SSO may sign in or create without the privileged opt-in


class SsoError(Exception): pass


def _private_host(host):
    """True for localhost, internal-only names and literal private, loopback, link-local or reserved IP addresses (SSRF guard; DNS names are not resolved here)."""
    import ipaddress
    h = (host or "").lower().rstrip(".")
    if h == "localhost" or h.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")) or "." not in h and ":" not in h: return True
    try: ip = ipaddress.ip_address(h.strip("[]"))
    except ValueError: return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified


def check_issuer(url):
    u = urllib.parse.urlparse(url or "")
    if u.hostname and _private_host(u.hostname) and os.environ.get("SSO_ALLOW_PRIVATE") != "1": raise SsoError("the issuer must be a public address (set SSO_ALLOW_PRIVATE=1 only for a trusted internal identity provider)")
    if u.scheme == "https" and u.hostname: return url.rstrip("/")
    if u.scheme == "http" and os.environ.get("SSO_ALLOW_HTTP") == "1" and u.hostname: return url.rstrip("/")
    raise SsoError("the issuer must be an https:// address")


def http_get(url):
    try:
        r = httpx.get(url, timeout=TIMEOUT, follow_redirects=False); r.raise_for_status(); return r.json()
    except (httpx.HTTPError, ValueError) as e: raise SsoError(f"could not reach the identity provider: {type(e).__name__}")


def http_post(url, data, basic=None):
    try:
        r = httpx.post(url, data=data, auth=basic, timeout=TIMEOUT, follow_redirects=False); body = r.json() if r.content else {}
    except (httpx.HTTPError, ValueError) as e: raise SsoError(f"could not reach the identity provider: {type(e).__name__}")
    if r.status_code >= 400: raise SsoError("the identity provider refused the sign-in" + (f" ({body.get('error')})" if isinstance(body, dict) and body.get("error") else ""))
    return body


def discover(issuer):
    d = http_get(check_issuer(issuer) + "/.well-known/openid-configuration")
    if d.get("issuer", "").rstrip("/") != issuer.rstrip("/"): raise SsoError("the provider's discovery document names a different issuer")
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not str(d.get(k, "")).startswith(("https://", "http://")): raise SsoError(f"discovery document has no {k}")
    return d


def pkce():
    v = secrets.token_urlsafe(48); c = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode(); return v, c


def auth_url(doc, client_id, redirect_uri, state, nonce, challenge, scopes="openid email profile"):
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": scopes, "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"}
    return doc["authorization_endpoint"] + ("&" if "?" in doc["authorization_endpoint"] else "?") + urllib.parse.urlencode(q)


def exchange(doc, client_id, secret, code, redirect_uri, verifier):
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "code_verifier": verifier}
    methods = doc.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if "client_secret_basic" in methods or "client_secret_post" not in methods: tok = http_post(doc["token_endpoint"], data, (client_id, secret))
    else: tok = http_post(doc["token_endpoint"], {**data, "client_id": client_id, "client_secret": secret})
    if not tok.get("id_token"): raise SsoError("the provider returned no id_token")
    return tok["id_token"]


def verify_id_token(doc, id_token, client_id, nonce, issuer):
    jwks = http_get(doc["jwks_uri"]); hdr = jwt.get_unverified_header(id_token); alg = hdr.get("alg")
    if alg not in ALGS: raise SsoError("unsupported signing algorithm")
    keys = [k for k in jwks.get("keys", []) if k.get("kid") == hdr.get("kid")] or ([k for k in jwks.get("keys", []) if len(jwks.get("keys", [])) == 1] if not hdr.get("kid") else [])
    if not keys: raise SsoError("the signing key is not published by the provider")
    try:
        claims = jwt.decode(id_token, jwt.PyJWK(keys[0]).key, algorithms=[alg], audience=client_id, issuer=issuer.rstrip("/"), leeway=60,
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except jwt.PyJWTError as e: raise SsoError(f"the id_token is not valid ({type(e).__name__})")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce): raise SsoError("the id_token nonce does not match this sign-in")
    return claims


def email_of(claims):
    em = (claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    verified = claims.get("email_verified")
    if isinstance(verified, str): verified = verified.lower() == "true"
    if "@" not in em: raise SsoError("the provider did not return an e-mail address")
    if verified is False: raise SsoError("the provider says this e-mail address is not verified")
    return em, claims.get("amr") or []
