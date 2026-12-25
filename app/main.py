import hashlib, json, logging, pathlib
from typing import Annotated
from pydantic import StringConstraints
from fastapi.responses import HTMLResponse, Response
from fastapi import FastAPI, Depends, Header, HTTPException, Query, Request
import datetime as dt
from sqlalchemy.exc import StatementError
from fastapi.responses import JSONResponse
from .config import env
from .finite import StrictModel as BaseModel, StrictRoute, SafeJSONResponse, NonFinite, bad_number
from . import finite
from .models import *
from .scoring import score, cap_for
from .security import *
import os, re

def production_checks():
    """With APP_ENV=production the app refuses to start on unsafe settings."""
    if os.environ.get("APP_ENV") != "production": return
    bad = []
    if len(os.environ.get("APP_SECRET", "")) < 32: bad.append("APP_SECRET must be set to a random value of at least 32 characters")
    if os.environ.get("ALLOW_DEV_HEADER") == "1": bad.append("ALLOW_DEV_HEADER must not be 1 in production (it lets anyone act as any user)")
    if not os.environ.get("PUBLIC_BASE_URL", "").startswith("https://"): bad.append("PUBLIC_BASE_URL must be an https:// address")
    if os.environ.get("DATABASE_URL", "").startswith("sqlite") or not os.environ.get("DATABASE_URL"): bad.append("DATABASE_URL must point to PostgreSQL (restricted role, so row-level security applies)")
    if os.environ.get("SCAN_REQUIRED") == "1" and not (os.environ.get("CLAMD_HOST") or os.environ.get("CLAMD_SOCKET")): bad.append("SCAN_REQUIRED=1 but ClamAV is not configured (CLAMD_HOST or CLAMD_SOCKET)")
    if env("STORAGE_BACKEND", "local").lower() == "s3" and not os.environ.get("S3_BUCKET"): bad.append("STORAGE_BACKEND=s3 needs S3_BUCKET")
    if os.environ.get("SIGNING_REQUIRED") == "1":
        from . import pki
        st = pki.status()
        if not st.get("ok"): bad.append("SIGNING_REQUIRED=1 but the signing key/certificate is not configured or cannot be loaded" + (": " + st["error"] if st.get("error") else ""))
        elif st["days_left"] < 0: bad.append("the signing certificate has expired")
    if bad: raise RuntimeError("unsafe production configuration: " + "; ".join(bad))

def mfa_roles():
    """Roles that must enrol in MFA. REQUIRE_MFA_ROLES wins when set (an empty value turns it off); in production, when unset, administrators, authorities and assessors are required."""
    v = os.environ.get("REQUIRE_MFA_ROLES")
    if v is None: v = "admin,authority,assessor" if os.environ.get("APP_ENV") == "production" else ""
    return [x.strip() for x in v.split(",") if x.strip()]

def create_app(db_url=None):
    production_checks()
    app = FastAPI(title="Green Building Certification Platform", docs_url=None if os.environ.get("APP_ENV") == "production" else "/docs", redoc_url=None, openapi_url=None if os.environ.get("APP_ENV") == "production" else "/openapi.json", default_response_class=SafeJSONResponse)
    app.router.route_class = StrictRoute      # must be set before any route is declared: request JSON with NaN, Infinity or 1e400 is refused
    @app.exception_handler(StatementError)
    def non_finite_write(request: Request, exc: StatementError):
        if isinstance(exc.orig, NonFinite): return JSONResponse({"detail": "a number in this request, or a result calculated from it, is not finite"}, status_code=422)
        raise exc
    def finite_result(r):
        """A calculation that overflows (for example a huge figure divided by a tiny one) is refused, not stored or returned."""
        if bad_number(r): raise HTTPException(422, "these inputs give a result that is not a finite number; check the figures and their units")
        return r
    S = make_session(db_url); app.state.session_factory = S

    def tile_origin():
        """The map tile server, so the content security policy lets its images load. Only a plain http(s) host is accepted."""
        m = re.match(r"(https?://[A-Za-z0-9.-]+(?::\d+)?)/", os.environ.get("MAP_TILE_URL", ""))
        return " " + m.group(1) if m else ""
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        r = await call_next(request)
        r.headers.setdefault("X-Content-Type-Options", "nosniff"); r.headers.setdefault("X-Frame-Options", "DENY"); r.headers.setdefault("Referrer-Policy", "same-origin")
        r.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self), payment=()"); r.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if not request.url.path.startswith("/docs"):
            # No inline script is allowed anywhere: page code is served from /static, and event handlers are data-attributes parsed by that code. Inline style *attributes* stay allowed
            # (they cannot run code); web fonts come from Google Fonts.
            r.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; style-src-attr 'unsafe-inline'; font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:" + tile_origin() + "; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
        if (r.headers.get("content-type") or "").startswith("application/json"): r.headers.setdefault("Cache-Control", "no-store")
        if os.environ.get("APP_ENV") == "production" or os.environ.get("PUBLIC_BASE_URL", "").startswith("https://"): r.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return r
    MAX_BODY = int(env("MAX_BODY_BYTES", str(20 * 1024 * 1024)))
    @app.middleware("http")
    async def body_limit(request: Request, call_next):
        """Refuse oversize bodies early. Uploads are base64 inside JSON, so this sits above MAX_UPLOAD_BYTES; a request without Content-Length is not measured here (the reverse proxy must cap it too)."""
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > MAX_BODY: return Response("request body too large", status_code=413)
        return await call_next(request)
    @app.get("/healthz")
    def healthz():
        from sqlalchemy import text
        s = S()
        try: s.execute(text("select 1")); return {"ok": True}
        except Exception: raise HTTPException(503, "database unreachable")
        finally: s.close()

    # coarse per-client request limiter (in-process, so per worker; login lockout below is database-backed and shared)
    import collections, time as _time
    hits = collections.defaultdict(collections.deque)
    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        lim = int(env("RATE_LIMIT_PER_MIN", "600" if os.environ.get("APP_ENV") == "production" else "0"))
        if lim:
            # a bearer token is its own bucket only when it verifies: made-up tokens share the caller's address bucket
            auth = request.headers.get("authorization", "")
            key = auth[-24:] if auth.startswith("Bearer ") and read_claims(auth[7:]) else "ip:" + client_ip(request)
            q = hits[key]; t0 = _time.time()
            while q and q[0] < t0 - 60: q.popleft()
            if len(q) >= lim: return Response("rate limit exceeded", status_code=429, headers={"Retry-After": "60"})
            q.append(t0)
            if len(hits) > 5000:      # keep memory bounded: drop keys with no hit in the last minute
                for k in [k for k, v in hits.items() if not v or v[-1] < t0 - 60]: hits.pop(k, None)
        return await call_next(request)

    def db():
        s = S()
        try: yield s
        finally: s.close()

    TOKEN_TTL = int(env("TOKEN_TTL_SECONDS", "3600")); SESSION_MAX = int(env("SESSION_MAX_SECONDS", str(12 * 3600)))
    def utc(d): return d if d is None or d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    def client_ip(req):
        if os.environ.get("TRUST_PROXY") == "1" and req.headers.get("x-forwarded-for"): return req.headers["x-forwarded-for"].split(",")[0].strip()
        return req.client.host if req.client else "?"

    # Roles added later share an existing database policy class: applicant-side roles read like 'owner', the regulator reads like a staff role.
    # What each may actually do is decided by need() and by project-team access in the application.
    RLS_ROLE = {"contractor": "owner", "facility_manager": "owner", "investor": "owner", "regulator": "reviewer"}
    APPLICANT_SIDE = ("owner", "consultant", "contractor", "facility_manager", "investor")
    OVERSIGHT = ("admin", "authority", "assessor", "reviewer", "regulator")
    OPS = ("owner", "consultant", "admin", "facility_manager")      # operations data: meters, readings, sensors, alerts, feeds, bills
    def resolve(authorization, x_user, s, scopes=("full",)):
        """Bearer token -> active user. Checks signature, expiry, scope, server-side session (revocation) and account status."""
        set_ctx(s, "auth")        # may only look the user up; replaced by the user's own context below
        email = None; sess = None
        if authorization and authorization.startswith("Bearer "):
            cl = read_claims(authorization[7:])
            if not cl or cl.get("s", "full") not in scopes: raise HTTPException(401, "authentication required")
            email = cl["e"]
            if cl.get("s", "full") == "full":
                sess = s.query(AuthSession).filter_by(jti=cl.get("j")).first() if cl.get("j") else None
                if not sess or sess.revoked or utc(sess.expires) < now(): raise HTTPException(401, "session ended")
        elif x_user and os.environ.get("ALLOW_DEV_HEADER") == "1": email = x_user  # dev/test only
        u = s.query(User).filter_by(email=email).first() if email else None
        if not u or not u.is_active: raise HTTPException(401, "authentication required")
        if sess and (sess.user_id != u.id or cl.get("i", 0) < (u.sessions_valid_after or 0)): raise HTTPException(401, "session ended")
        set_ctx(s, RLS_ROLE.get(u.role, u.role), u.org_id, u.id)   # PostgreSQL row-level security now sees this user's organisation and role
        if sess:
            u._session = sess
            if (now() - utc(sess.last_seen)).total_seconds() > 300: sess.last_seen = now(); s.commit()
        return u

    # Capabilities a custom role can take away. A custom role never adds access: the base role's checks, tenant isolation and row-level security all still apply.
    CAPABILITIES = {
        "read_only": ("Any change at all", None, None),
        "submit": ("Submit, resubmit or withdraw applications", ("POST",), r"^/applications/\d+/(submit|withdraw|resubmit)$"),
        "claims": ("Claim or change credits", ("POST", "PUT", "DELETE", "PATCH"), r"^/applications/\d+/claims"),
        "evidence": ("Upload or remove evidence", ("POST", "PUT", "DELETE", "PATCH"), r"^/(applications/\d+/evidence|evidence/|extractions/)"),
        "buildings": ("Register or edit buildings", ("POST", "PUT", "PATCH", "DELETE"),
                      r"^/(buildings(/import)?$|buildings/\d+$|campuses|(milestones|inspection-schedule|adaptation-actions|carbon-scenarios|surveys)/"
                      r"|buildings/\d+/(stage|floors|bim|campus|transfer|boundary|climate|climate-data|land-cover|milestones|checklist|inspection-schedule|materials|materials-summary"
                      r"|risk-inputs|adaptation-actions|carbon-target|carbon-scenarios|tenant-portal|surveys)(/|$))"),
        "team": ("Manage project teams", ("POST", "PUT", "DELETE"), r"^/buildings/\d+/team"),
        "data_feeds": ("Meters, readings, bills and feeds", ("POST", "PUT", "DELETE", "PATCH"),
                       r"^/(buildings/\d+/(meters|readings|utility|bills|feeds|consumption|ingest-keys|alert-rules|sensors|bms-points|ieq|ieq-limits|tariffs|water|water-balance|waste|waste-summary|baselines)(/|$)"
                       r"|(meters|readings|utility|ingest-keys|alert-rules|alerts|sensors|bms-points|tariffs|waste)(/|$))"),
        "finance": ("Invoices, listings and enquiries", ("POST", "PUT", "DELETE"), r"^/(invoices|listings)"),
        "appeals": ("File appeals", ("POST",), r"^/applications/\d+/appeal"),
        "exports": ("Download exports", ("GET",), r"(\.(pdf|xlsx|csv|zip)$|/pdf$|/export$)"),      # by the shape of the path, so a new export route is covered too
    }
    def enforce_custom_role(s, u, request):
        import re as _re
        r = as_system(s, lambda: (lambda x: None if not x else list(x.denied or []))(s.get(CustomRole, u.custom_role_id)))
        if not r: return
        path = request.url.path; method = request.method
        for cap in r:
            label, methods, pat = CAPABILITIES.get(cap, (None, None, None))
            if not label: continue
            if cap == "read_only": hit = method not in ("GET", "HEAD", "OPTIONS") and not path.startswith(("/logout", "/me/", "/mfa", "/password", "/notifications", "/sessions/", "/token/refresh"))
            else: hit = method in methods and bool(_re.search(pat, path))
            if hit: raise HTTPException(403, f"your role profile does not allow: {label}")
    def user(request: Request, authorization: str | None = Header(None), x_user: str | None = Header(None), s=Depends(db)):
        u = resolve(authorization, x_user, s); u._write = request.method not in ("GET", "HEAD", "OPTIONS")
        if u.custom_role_id: enforce_custom_role(s, u, request)
        need_mfa = mfa_roles()
        if u.role in need_mfa and not u.mfa_enabled and getattr(u, "_session", None) is not None:
            raise HTTPException(403, "mfa enrolment required: use /mfa/setup")
        return u

    def user_mfa_setup(authorization: str | None = Header(None), x_user: str | None = Header(None), s=Depends(db)):
        return resolve(authorization, x_user, s, scopes=("full", "mfa_setup"))

    def need(u, *roles):
        if u.role not in roles: raise HTTPException(403, f"role {u.role} not allowed")

    def log(s, actor, action, entity, detail=None):
        s.add(Audit(actor=actor, action=action, entity=entity, detail=detail or {}))

    def sees(s, u, b): return b.org_id == u.org_id or member(s, u, b.id) is not None
    def member(s, u, bid): return s.query(ProjectMember).filter_by(building_id=bid, user_id=u.id).first()
    def own(s, u, building):  # tenant isolation (ORG-005) plus project-team access
        if u.role in OVERSIGHT: return
        if building.org_id == u.org_id: return
        m = member(s, u, building.id)
        if not m: raise HTTPException(404, "not found")
        if getattr(u, "_write", False) and m.access == "view": raise HTTPException(403, "you have view-only access to this project")

    Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    Email = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[^@\s]+@[^@\s]+$", max_length=200)]
    class OrgIn(BaseModel): name: Name; type: str = "developer"; admin_password: str | None = None
    class UserIn(BaseModel): email: Email; role: str; org_id: int; password: str | None = None
    class LoginIn(BaseModel): email: str; password: str
    @app.post("/bootstrap")  # prototype: create first admin
    def bootstrap(o: OrgIn, request: Request, s=Depends(db)):
        want = env("BOOTSTRAP_TOKEN")      # when set, first-run set-up needs this value in X-Bootstrap-Token; production refuses to run it without one
        if want and not hmac.compare_digest(request.headers.get("x-bootstrap-token", "").encode(), want.encode()): raise HTTPException(403, "bootstrap token required")
        set_ctx(s, "system")
        if s.query(User).count(): raise HTTPException(409, "already bootstrapped")
        if not want and os.environ.get("APP_ENV") == "production": raise HTTPException(403, "set BOOTSTRAP_TOKEN on the server, restart, and send it in the X-Bootstrap-Token header")
        org = Org(name=o.name, type=o.type); s.add(org); s.flush()
        s.add(User(email="admin@platform", role="admin", org_id=org.id, password_hash=hash_pw(o.admin_password) if o.admin_password else None)); s.commit(); return {"org_id": org.id}
    # ---- sign-in: rate limiting, MFA, server-side sessions ----
    LOCK_N = int(env("LOGIN_MAX_FAILURES", "5")); LOCK_MIN = int(env("LOGIN_LOCK_MINUTES", "15"))
    def throttle(s, email, ip):
        """DB-backed so it holds across workers. Raises 429 when this email+IP, this IP or this email failed too often recently."""
        since = now() - dt.timedelta(minutes=LOCK_MIN); email = (email or "").lower()
        q = s.query(LoginAttempt).filter(LoginAttempt.ok == False, LoginAttempt.at > since)
        if q.filter_by(email=email, ip=ip).count() >= LOCK_N or q.filter_by(ip=ip).count() >= LOCK_N * 4 or q.filter_by(email=email).count() >= LOCK_N * 4:
            raise HTTPException(429, "too many failed attempts; try again later", headers={"Retry-After": str(LOCK_MIN * 60)})
    def attempt(s, email, ip, ok):
        s.add(LoginAttempt(email=(email or "").lower(), ip=ip, ok=ok)); s.commit()
    def start_session(s, u, req):
        jti = new_jti(); exp = now() + dt.timedelta(seconds=TOKEN_TTL)
        s.add(AuthSession(jti=jti, user_id=u.id, expires=exp, last_seen=now(), ip=client_ip(req), user_agent=(req.headers.get("user-agent") or "")[:200]))
        return {"token": make_token(u.email, TOKEN_TTL, jti), "role": u.role, "expires_in": TOKEN_TTL}
    def use_mfa_code(u, code):
        """True if `code` is a valid TOTP (not replayed) or an unused recovery code. Consumes what it matches."""
        st = totp_verify(dec_secret(u.mfa_secret_enc), code, u.mfa_last_step) if u.mfa_secret_enc else None
        if st: u.mfa_last_step = st; return True
        h = hash_recovery(code or "")
        if h in (u.recovery_hashes or []): u.recovery_hashes = [x for x in u.recovery_hashes if x != h]; return "recovery"
        return False
    @app.post("/login")
    def login(i: LoginIn, req: Request, s=Depends(db)):
        set_ctx(s, "auth"); ip = client_ip(req); throttle(s, i.email, ip)
        u = s.query(User).filter_by(email=i.email).first()
        ok = check_pw(i.password, u.password_hash) if u else (burn_time(i.password), False)[1]
        if not u or not ok or not u.is_active:
            attempt(s, i.email, ip, False); raise HTTPException(401, "invalid credentials")
        if u.mfa_enabled:       # password is right; second factor still needed, no session yet
            return {"mfa_required": True, "mfa_token": make_token(u.email, 300, scope="mfa_pending")}
        attempt(s, i.email, ip, True)
        r = start_session(s, u, req); log(s, u.email, "login", f"user:{u.id}"); s.commit()
        need_mfa = mfa_roles()
        if u.role in need_mfa: r["mfa_setup_required"] = True
        return r
    class MfaLoginIn(BaseModel): mfa_token: str; code: str
    @app.post("/login/mfa")
    def login_mfa(i: MfaLoginIn, req: Request, s=Depends(db)):
        set_ctx(s, "auth"); ip = client_ip(req); cl = read_claims(i.mfa_token)
        if not cl or cl.get("s") != "mfa_pending": raise HTTPException(401, "invalid or expired mfa token")
        throttle(s, cl["e"], ip)
        u = s.query(User).filter_by(email=cl["e"]).first()
        how = use_mfa_code(u, i.code) if u and u.is_active and u.mfa_enabled else False
        if not how: attempt(s, cl["e"], ip, False); raise HTTPException(401, "invalid code")
        attempt(s, cl["e"], ip, True)
        r = start_session(s, u, req); log(s, u.email, "login.mfa" + (".recovery" if how == "recovery" else ""), f"user:{u.id}"); s.commit()
        if how == "recovery": r["recovery_codes_left"] = len(u.recovery_hashes or [])
        return r
    @app.post("/logout")
    def logout(u=Depends(user), s=Depends(db)):
        ss = getattr(u, "_session", None)
        if ss: ss.revoked = True; log(s, u.email, "logout", f"user:{u.id}"); s.commit()
        return {"ok": True}
    @app.post("/logout-all")
    def logout_all(u=Depends(user), s=Depends(db)):
        n = s.query(AuthSession).filter_by(user_id=u.id, revoked=False).update({"revoked": True}); log(s, u.email, "logout.all", f"user:{u.id}", {"sessions": n}); s.commit()
        return {"revoked": n}
    @app.get("/sessions")
    def my_sessions(u=Depends(user), s=Depends(db)):
        cur = getattr(u, "_session", None)
        rows = s.query(AuthSession).filter_by(user_id=u.id, revoked=False).order_by(AuthSession.id.desc()).all()
        return [dict(id=r.id, created=str(r.created), last_seen=str(r.last_seen), expires=str(r.expires), ip=r.ip, user_agent=r.user_agent, current=bool(cur and cur.id == r.id))
                for r in rows if utc(r.expires) > now()]
    @app.delete("/sessions/{sid}")
    def end_session(sid: int, u=Depends(user), s=Depends(db)):
        r = s.query(AuthSession).filter_by(id=sid, user_id=u.id).first()
        if not r: raise HTTPException(404, "not found")
        r.revoked = True; log(s, u.email, "session.revoke", f"user:{u.id}", {"session": sid}); s.commit(); return {"ok": True}
    @app.post("/token/refresh")
    def refresh(u=Depends(user), s=Depends(db)):
        ss = getattr(u, "_session", None)
        if not ss: raise HTTPException(400, "no session to refresh")
        left = (utc(ss.created) + dt.timedelta(seconds=SESSION_MAX) - now()).total_seconds()
        if left <= 0: raise HTTPException(401, "session reached its maximum lifetime; sign in again")
        ttl = int(min(TOKEN_TTL, left)); ss.expires = now() + dt.timedelta(seconds=ttl); s.commit()
        return {"token": make_token(u.email, ttl, ss.jti), "expires_in": ttl}
    class PwIn(BaseModel): current: str; new: str
    @app.post("/password")
    def change_pw(i: PwIn, u=Depends(user), s=Depends(db)):
        minlen = int(env("MIN_PASSWORD_LENGTH", "10"))
        if not check_pw(i.current, u.password_hash): raise HTTPException(403, "current password is wrong")
        if len(i.new) < minlen: raise HTTPException(422, f"password must be at least {minlen} characters")
        if i.new == i.current: raise HTTPException(422, "new password must differ")
        u.password_hash = hash_pw(i.new); u.password_changed_at = now()
        ss = getattr(u, "_session", None)
        n = s.query(AuthSession).filter(AuthSession.user_id == u.id, AuthSession.revoked == False, AuthSession.id != (ss.id if ss else 0)).update({"revoked": True})
        log(s, u.email, "password.change", f"user:{u.id}", {"other_sessions_revoked": n}); s.commit(); return {"ok": True, "other_sessions_revoked": n}
    # ---- MFA (TOTP) ----
    @app.post("/mfa/setup")
    def mfa_setup(u=Depends(user_mfa_setup), s=Depends(db)):
        if u.mfa_enabled: raise HTTPException(409, "mfa already enabled; disable it first")
        sec = new_totp_secret(); u.mfa_pending_enc = enc_secret(sec); s.commit()
        return {"secret": sec, "otpauth_uri": otpauth_uri(sec, u.email)}
    class CodeIn(BaseModel): code: str
    @app.post("/mfa/enable")
    def mfa_enable(i: CodeIn, u=Depends(user_mfa_setup), s=Depends(db)):
        if u.mfa_enabled or not u.mfa_pending_enc: raise HTTPException(409, "start with /mfa/setup")
        st = totp_verify(dec_secret(u.mfa_pending_enc), i.code)
        if not st: raise HTTPException(422, "code does not match; check your authenticator's clock")
        codes = new_recovery_codes()
        u.mfa_secret_enc, u.mfa_pending_enc, u.mfa_enabled, u.mfa_last_step = u.mfa_pending_enc, None, True, st
        u.recovery_hashes = [hash_recovery(c) for c in codes]
        log(s, u.email, "mfa.enable", f"user:{u.id}"); s.commit()
        return {"enabled": True, "recovery_codes": codes}   # shown once
    class MfaOffIn(BaseModel): password: str; code: str
    @app.post("/mfa/disable")
    def mfa_disable(i: MfaOffIn, u=Depends(user), s=Depends(db)):
        if not u.mfa_enabled: raise HTTPException(409, "mfa is not enabled")
        if not check_pw(i.password, u.password_hash) or not use_mfa_code(u, i.code): raise HTTPException(403, "password or code is wrong")
        u.mfa_enabled = False; u.mfa_secret_enc = None; u.recovery_hashes = None; u.mfa_last_step = 0
        log(s, u.email, "mfa.disable", f"user:{u.id}"); s.commit(); return {"enabled": False}
    @app.get("/me")
    def me(u=Depends(user)):
        return dict(email=u.email, role=u.role, org_id=u.org_id, mfa_enabled=u.mfa_enabled, recovery_codes_left=len(u.recovery_hashes or []))
    @app.post("/users/{uid}/disable")
    def disable_user(uid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        if x.id == u.id: raise HTTPException(400, "you cannot disable yourself")
        x.is_active = False; s.query(AuthSession).filter_by(user_id=x.id, revoked=False).update({"revoked": True}); log(s, u.email, "user.disable", f"user:{x.id}"); s.commit(); return {"ok": True}
    @app.post("/users/{uid}/enable")
    def enable_user(uid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        if x.email == f"erased-{x.id}@invalid.example": raise HTTPException(409, "this account was erased and cannot be re-enabled; create a new one")
        x.is_active = True; log(s, u.email, "user.enable", f"user:{x.id}"); s.commit(); return {"ok": True}
    @app.post("/users/{uid}/mfa-reset")
    def mfa_reset(uid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        x.mfa_enabled = False; x.mfa_secret_enc = None; x.mfa_pending_enc = None; x.recovery_hashes = None
        s.query(AuthSession).filter_by(user_id=x.id, revoked=False).update({"revoked": True}); log(s, u.email, "mfa.reset", f"user:{x.id}"); s.commit(); return {"ok": True}
    ROLES = ("admin", "owner", "consultant", "assessor", "reviewer", "authority", "contractor", "facility_manager", "regulator", "investor")
    @app.get("/orgs")
    def list_orgs(u=Depends(user), s=Depends(db)):
        need(u, "admin"); return [dict(id=o.id, name=o.name, type=o.type, users=s.query(User).filter_by(org_id=o.id).count()) for o in s.query(Org).order_by(Org.id)]
    @app.get("/users")
    def list_users(u=Depends(user), s=Depends(db)):
        need(u, "admin")
        return [dict(id=x.id, email=x.email, role=x.role, org_id=x.org_id, active=x.is_active, mfa=x.mfa_enabled, has_password=bool(x.password_hash), custom_role_id=x.custom_role_id) for x in s.query(User).order_by(User.id)]
    class CustomRoleIn(BaseModel): name: str; base_role: str; denied: list[str] = []; description: str | None = None
    def crole_json(x, n=0): return dict(id=x.id, name=x.name, base_role=x.base_role, denied=list(x.denied or []), description=x.description, users=n)
    @app.get("/admin/capabilities")
    def capability_list(u=Depends(user)):
        need(u, "admin"); return [dict(key=k, label=v[0]) for k, v in CAPABILITIES.items()]
    @app.get("/admin/custom-roles")
    def croles(u=Depends(user), s=Depends(db)):
        need(u, "admin"); return [crole_json(x, s.query(User).filter_by(custom_role_id=x.id).count()) for x in s.query(CustomRole).order_by(CustomRole.name)]
    @app.post("/admin/custom-roles")
    def crole_add(i: CustomRoleIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if not i.name.strip(): raise HTTPException(422, "name required")
        if i.base_role not in ROLES or i.base_role == "admin": raise HTTPException(422, "base role must be a non-admin role")
        bad = [d for d in i.denied if d not in CAPABILITIES]
        if bad: raise HTTPException(422, f"unknown capabilities: {bad}")
        if s.query(CustomRole).filter_by(name=i.name.strip()).first(): raise HTTPException(409, "a custom role with that name exists")
        x = CustomRole(name=i.name.strip(), base_role=i.base_role, denied=sorted(set(i.denied)), description=i.description, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "customrole.add", f"customrole:{x.id}", {"name": x.name}); s.commit(); return crole_json(x)
    @app.put("/admin/custom-roles/{rid}")
    def crole_put(rid: int, i: CustomRoleIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(CustomRole, rid)
        if not x: raise HTTPException(404)
        bad = [d for d in i.denied if d not in CAPABILITIES]
        if bad: raise HTTPException(422, f"unknown capabilities: {bad}")
        if i.base_role != x.base_role and s.query(User).filter_by(custom_role_id=rid).count(): raise HTTPException(409, "the base role cannot change while users have this profile")
        x.name = i.name.strip() or x.name; x.denied = sorted(set(i.denied)); x.description = i.description
        log(s, u.email, "customrole.edit", f"customrole:{rid}", {}); s.commit(); return crole_json(x)
    @app.delete("/admin/custom-roles/{rid}")
    def crole_del(rid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(CustomRole, rid)
        if not x: raise HTTPException(404)
        if s.query(User).filter_by(custom_role_id=rid).count(): raise HTTPException(409, "users still have this profile; reassign them first")
        s.delete(x); log(s, u.email, "customrole.delete", f"customrole:{rid}", {}); s.commit(); return {"ok": True}
    class UserEdit(BaseModel): role: str | None = None; org_id: int | None = None; password: str | None = None; custom_role_id: int | None = None; clear_custom_role: bool = False
    @app.put("/users/{uid}")
    def edit_user(uid: int, e: UserEdit, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        ch = {}
        if e.role is not None:
            if e.role not in ROLES: raise HTTPException(422, "unknown role")
            if x.id == u.id and e.role != "admin": raise HTTPException(400, "you cannot remove your own admin role")
            x.role = e.role; ch["role"] = e.role
            if x.custom_role_id and (s.get(CustomRole, x.custom_role_id) or CustomRole(base_role="")).base_role != e.role: x.custom_role_id = None
        if e.clear_custom_role: x.custom_role_id = None; ch["custom_role"] = None
        if e.custom_role_id is not None:
            cr_ = s.get(CustomRole, e.custom_role_id)
            if not cr_: raise HTTPException(422, "unknown custom role")
            if cr_.base_role != x.role: raise HTTPException(422, f"this profile is for the {cr_.base_role} role; the user is a {x.role}")
            x.custom_role_id = cr_.id; ch["custom_role"] = cr_.name
        if e.org_id is not None:
            if not s.get(Org, e.org_id): raise HTTPException(422, "unknown organisation")
            x.org_id = e.org_id; ch["org_id"] = e.org_id
        if e.password:
            if len(e.password) < int(env("MIN_PASSWORD_LENGTH", "10")): raise HTTPException(422, "password too short")
            x.password_hash = hash_pw(e.password); x.password_changed_at = now(); ch["password"] = "reset"
        if ch: s.query(AuthSession).filter_by(user_id=x.id, revoked=False).update({"revoked": True})   # privileges changed: sign in again
        log(s, u.email, "user.edit", f"user:{x.id}", ch); s.commit(); return {"ok": True}
    ORG_FIELDS = ("legal_name", "registration_number", "address", "country", "state", "district", "postal_code", "contact_name", "contact_email", "contact_phone",
                  "authorised_admin_email", "billing_email", "billing_address", "tax_registration")
    class OrgProfileIn(BaseModel):
        type: str | None = None; profile: dict
    def org_profile_out(o): return {"id": o.id, "name": o.name, "type": o.type, "profile": o.profile or {}, "verification_status": o.verification_status, "verified_by": o.verified_by, "verified_at": o.verified_at.isoformat() if o.verified_at else None,
                                    "missing": [k for k in ("legal_name", "registration_number", "address", "country", "state", "postal_code", "contact_email", "authorised_admin_email") if not (o.profile or {}).get(k)]}
    @app.get("/orgs/{oid}/profile")
    def org_get(oid: int, u=Depends(user), s=Depends(db)):
        o = s.get(Org, oid)
        if not o or (u.role != "admin" and u.org_id != oid): raise HTTPException(404, "organisation not found")
        return org_profile_out(o)
    @app.put("/orgs/{oid}/profile")
    def org_put(oid: int, i: OrgProfileIn, u=Depends(user), s=Depends(db)):
        """An organisation's owner or consultant (or an admin) edits the registration details. Any change after verification returns the organisation to 'pending' for re-verification."""
        o = s.get(Org, oid)
        if not o or (u.role != "admin" and u.org_id != oid): raise HTTPException(404, "organisation not found")
        if u.role not in ("admin", "owner", "consultant"): raise HTTPException(403, "role not allowed")
        bad = [k for k in i.profile if k not in ORG_FIELDS]
        if bad: raise HTTPException(422, f"unknown profile fields {bad}")
        if any(not isinstance(v, str) or len(v) > 300 for v in i.profile.values()): raise HTTPException(422, "profile values must be text of at most 300 characters")
        for k in ("contact_email", "authorised_admin_email", "billing_email"):
            if i.profile.get(k) and "@" not in i.profile[k]: raise HTTPException(422, f"{k} is not an e-mail address")
        o.profile = {**(o.profile or {}), **{k: v.strip() for k, v in i.profile.items()}}
        if i.type is not None: o.type = i.type
        if o.verification_status in ("verified", "rejected"): o.verification_status, o.verified_by, o.verified_at = "pending", None, None
        log(s, u.email, "org.profile", f"org:{oid}", {"fields": sorted(i.profile)}); s.commit(); return org_profile_out(o)
    class OrgVerifyIn(BaseModel): status: str; note: str = ""
    @app.post("/orgs/{oid}/verify")
    def org_verify(oid: int, i: OrgVerifyIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); o = s.get(Org, oid)
        if not o: raise HTTPException(404, "organisation not found")
        if i.status not in ("pending", "verified", "rejected"): raise HTTPException(422, "status must be pending, verified or rejected")
        o_out = org_profile_out(o)
        if i.status == "verified" and o_out["missing"]: raise HTTPException(422, f"registration details are incomplete: {o_out['missing']}")
        o.verification_status = i.status; o.verified_by = u.email if i.status == "verified" else None; o.verified_at = now() if i.status == "verified" else None
        log(s, u.email, "org.verify", f"org:{oid}", {"status": i.status, "note": i.note[:200]}); s.commit(); return org_profile_out(o)
    class FeasIn(BaseModel):
        category: str; lat: float | None = None; lon: float | None = None; built_up_area: float | None = None; floors: int | None = None; stage: str | None = None
        expected_share: float | None = None   # share of the available points (0-100) the team expects to achieve; optional
    @app.post("/feasibility")
    def feasibility(i: FeasIn, u=Depends(user), s=Depends(db)):
        """Pre-design screening. INDICATIVE ONLY: it lists the frameworks a project of this category could register under and what each requires. It never produces a rating or certificate."""
        need(u, "owner", "consultant", "admin")
        if i.expected_share is not None and not 0 <= i.expected_share <= 100: raise HTTPException(422, "expected_share must be between 0 and 100")
        given = [x for x in (i.lat, i.lon, i.built_up_area, i.floors, i.stage, i.expected_share) if x is not None]; completeness = round(len(given) / 6, 2)
        out = []
        for v in s.query(FrameworkVersion).filter_by(published=True).order_by(FrameworkVersion.id):
            if i.category not in (v.building_types or []) or FW.state(v) != "in_force": continue
            fw = s.get(Framework, v.framework_id); pre = sum(1 for c in v.credits if c.mandatory); avail = sum(c.max_points for c in v.credits if not c.mandatory)
            pct = any(l.get("unit") == "percent" for l in v.levels or [])
            row = {"version_id": v.id, "code": fw.code, "name": fw.name, "version": v.version, "lifecycle": v.lifecycle, "applications_enabled": FW.enabled(v), "prerequisites": pre, "available_points": avail,
                   "levels": v.levels, "validity_years": v.validity_years, "requires_technical_review": v.requires_technical_review, "potential": None}
            if i.expected_share is not None and avail:
                share = i.expected_share; value = share if pct else round(avail * share / 100, 1)
                reached = [l["name"] for l in sorted(v.levels or [], key=lambda l: l["min_points"]) if value >= l["min_points"]]
                row["potential"] = {"indicative_points": value, "unit": "percent" if pct else "points", "level": reached[-1] if reached else None, "note": "Arithmetic on the share you entered; it is not an assessment. Prerequisites must also be met."}
            if not FW.enabled(v): row["caveat"] = "This framework version is not validated; it can be explored but not registered for certification yet."
            out.append(row)
        return {"indicative": True, "official_certification": False, "frameworks": out, "data_completeness": completeness,
                "confidence": "low" if completeness < 0.5 else "moderate" if completeness < 1 else "moderate (inputs complete; still unassessed below)",
                "not_assessed": {"climate_hazards": "no hazard data source is configured; use the building's climate profile after registration", "renewable_potential": "needs site irradiance data, which is not available in the platform",
                                 "site_constraints": "not assessed", "water_and_materials_opportunities": "not assessed"}}
    @app.post("/orgs")
    def mk_org(o: OrgIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if s.query(Org).filter_by(name=o.name).first(): raise HTTPException(409, "an organisation with this name already exists")
        org = Org(name=o.name, type=o.type); s.add(org); s.flush()
        log(s, u.email, "org.create", f"org:{org.id}"); s.commit(); return {"id": org.id}
    @app.post("/users")
    def mk_user(n: UserIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if n.role not in ROLES: raise HTTPException(422, "unknown role")
        from sqlalchemy import func
        if s.query(User).filter(func.lower(User.email) == n.email.lower()).first(): raise HTTPException(409, "email already in use")      # single sign-on matches addresses without regard to case
        d = n.model_dump(); pw = d.pop("password"); x = User(**d, password_hash=hash_pw(pw) if pw else None); s.add(x); s.flush()
        log(s, u.email, "user.create", f"user:{x.id}"); s.commit(); return {"id": x.id}

    # ---- frameworks (FWK) ----
    from .frameworks import state as FW_state, validate as FW_validate
    def ver_meta(v): return {"building_types": v.building_types, "levels": v.levels, "validity_years": v.validity_years}
    def v_content(v): return [{"code": c.code, "category": c.category, "name": c.name, "mandatory": c.mandatory, "max_points": c.max_points, "condition": c.condition, "paths": c.paths, "meta": c.meta} for c in v.credits]
    class FwIn(BaseModel):
        code: str; name: str; version: str; building_types: list[str]; levels: list[dict]; credits: list[dict]; validity_years: int | None = None; requires_technical_review: bool = False
        lifecycle: str = "validated"; provenance: dict | None = None; validation: dict | None = None; rules: dict | None = None
    @app.post("/frameworks")
    def mk_fw(f: FwIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if f.lifecycle not in ("imported", "under_validation", "validated"): raise HTTPException(422, "lifecycle must be imported, under_validation or validated")
        bad_rules = FW.check_scoring_rules(f.rules)
        if bad_rules: raise HTTPException(422, bad_rules[0])
        if f.lifecycle == "validated" and f.validation and f.validation.get("unresolved"): raise HTTPException(422, "a version with unresolved validation issues cannot be created as validated")
        fw = s.query(Framework).filter_by(code=f.code).first() or Framework(code=f.code, name=f.name)
        s.add(fw); s.flush()
        if s.query(FrameworkVersion).filter_by(framework_id=fw.id, version=f.version).first(): raise HTTPException(409, "that version label is already used for this framework")
        v = FrameworkVersion(framework_id=fw.id, version=f.version, building_types=f.building_types, levels=f.levels, validity_years=f.validity_years, requires_technical_review=f.requires_technical_review,
                             lifecycle=f.lifecycle, provenance=f.provenance, validation=f.validation, rules=f.rules)
        s.add(v); s.flush()
        for n, c in enumerate(f.credits, start=1):
            who = c.get("code") or f"number {n}"
            missing = [k for k in ("code", "category", "name", "mandatory", "max_points") if c.get(k) is None]
            if missing: raise HTTPException(422, f"credit {who}: missing {', '.join(missing)}")
            if not all(isinstance(c[k], str) and c[k].strip() for k in ("code", "category", "name")): raise HTTPException(422, f"credit {who}: code, category and name must be non-empty text")
            if c["mandatory"] not in (True, False): raise HTTPException(422, f"credit {who}: mandatory must be true or false")
            if isinstance(c["max_points"], bool) or not isinstance(c["max_points"], (int, float)) or c["max_points"] < 0: raise HTTPException(422, f"credit {who}: max_points must be a number of 0 or more")
            bad = FW.check_rules(c.get("condition"), c.get("paths"), c["max_points"])
            bad = bad + FW.check_meta(c.get("meta"))
            if bad: raise HTTPException(422, f"credit {c['code']}: {bad[0]}")
            s.add(Credit(version_id=v.id, code=c["code"], category=c["category"], name=c["name"], mandatory=c["mandatory"], max_points=c["max_points"], condition=c.get("condition"), paths=c.get("paths"), meta=c.get("meta")))
        log(s, u.email, "framework.draft", f"version:{v.id}"); s.commit(); return {"version_id": v.id}
    @app.post("/framework-versions/{vid}/publish")
    def publish(vid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = s.get(FrameworkVersion, vid)
        if not v or not v.credits: raise HTTPException(422, "version empty or missing")
        bad = [x["message"] for x in FW_validate(ver_meta(v), v_content(v)) [0] if x["level"] == "error"]
        if bad: raise HTTPException(422, "fix these before publishing: " + "; ".join(bad))
        v.published = True; log(s, u.email, "framework.publish", f"version:{vid}"); s.commit(); return {"published": True}
    class ImportIn(BaseModel):
        format: str; content: str; dry_run: bool = True
        code: str | None = None; name: str | None = None; version: str | None = None; building_types: list[str] | None = None; levels: list[dict] | None = None
        validity_years: int | None = None; requires_technical_review: bool = False
    @app.post("/frameworks/import")
    def fw_import(i: ImportIn, u=Depends(user), s=Depends(db)):
        """Import a framework from CSV, Excel (base64) or JSON. dry_run (default) only reports; a real import creates an 'imported' draft that must be validated before use."""
        need(u, "admin"); from . import fwimport as FI
        header = {"code": i.code, "name": i.name, "version": i.version, "building_types": i.building_types, "levels": i.levels, "validity_years": i.validity_years, "requires_technical_review": i.requires_technical_review}
        fw, rep = FI.parse(i.format, i.content, header)
        if fw is not None:
            for k in ("code", "name", "version", "building_types", "levels"):
                if not fw.get(k): rep["errors"].append({"row": None, "credit": None, "message": f"missing {k}"})
            if not rep["errors"]:
                for c in fw["credits"]:
                    for m in FW.check_rules(c.get("condition"), c.get("paths"), c["max_points"]) + FW.check_meta(c.get("meta")): rep["errors"].append({"row": None, "credit": c["code"], "message": m})
                prob, summ = FW_validate({"building_types": fw["building_types"], "levels": fw["levels"], "validity_years": fw.get("validity_years")}, fw["credits"])
                for p in prob: rep["errors" if p["level"] == "error" else "warnings"].append({"row": None, "credit": p.get("credit"), "message": p["message"]})
                rep["summary"] = FW.integrity({"building_types": fw["building_types"], "levels": fw["levels"], "validity_years": fw.get("validity_years")}, fw["credits"], fw.get("rules"), fw.get("validation"))
                ex = s.query(Framework).filter_by(code=fw["code"]).first()
                if ex and s.query(FrameworkVersion).filter_by(framework_id=ex.id, version=fw["version"]).count(): rep["errors"].append({"row": None, "credit": None, "message": f"version {fw['version']} of {fw['code']} already exists"})
        rep["ok"] = fw is not None and not rep["errors"]; rep["dry_run"] = i.dry_run
        if not rep["ok"]: 
            if not i.dry_run: raise HTTPException(422, {"message": "import refused", "report": rep})
            return rep
        if not i.dry_run:
            body = dict(fw); body["lifecycle"] = "imported"; body.setdefault("provenance", None)
            rep["version_id"] = mk_fw(FwIn(**{k: v for k, v in body.items() if k in FwIn.model_fields}), u, s)["version_id"]
            log(s, u.email, "framework.import", f"version:{rep['version_id']}", {"format": i.format, "credits": rep["rows"]}); s.commit()
        return rep
    @app.get("/framework-versions/{a}/compare/{b}")
    def fw_compare(a: int, b: int, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority", "reviewer", "assessor"); va = s.get(FrameworkVersion, a); vb = s.get(FrameworkVersion, b)
        if not va or not vb: raise HTTPException(404, "version not found")
        r = FW.compare(v_content(va), v_content(vb), va.levels, vb.levels); r["a"] = {"id": a, "version": va.version, "lifecycle": va.lifecycle}; r["b"] = {"id": b, "version": vb.version, "lifecycle": vb.lifecycle}; return r
    @app.get("/framework-versions/{vid}/integrity")
    def fw_integrity(vid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority", "reviewer"); v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404, "version not found")
        r = FW.integrity(ver_meta(v), v_content(v), v.rules, v.validation); r["lifecycle"] = v.lifecycle; r["unresolved"] = (v.validation or {}).get("unresolved", []); r["provenance_present"] = bool(v.provenance)
        return r
    class LifecycleIn(BaseModel): lifecycle: str; note: str = ""
    @app.put("/framework-versions/{vid}/lifecycle")
    def fw_lifecycle(vid: int, i: LifecycleIn, u=Depends(user), s=Depends(db)):
        """Validation state is metadata, so it can change on a published (immutable) version. Moving to validated needs provenance, a clean integrity report and no unresolved issues."""
        need(u, "admin"); v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404, "version not found")
        if i.lifecycle not in FW.LIFECYCLES: raise HTTPException(422, f"lifecycle must be one of {list(FW.LIFECYCLES)}")
        if i.lifecycle == "validated":
            r = FW.integrity(ver_meta(v), v_content(v), v.rules, v.validation); un = (v.validation or {}).get("unresolved", [])
            if not v.provenance: raise HTTPException(422, "record the source provenance first")
            if not r["ok"]: raise HTTPException(422, "integrity report is not clean: " + "; ".join(r["errors"] + r["rule_problems"] + ([f"calculated total {r['calculated_total']:g} differs from the source total {r['source_total']:g}"] if r["discrepancy"] else [])))
            if un: raise HTTPException(422, "unresolved issues remain: " + "; ".join(un))
            if not i.note.strip(): raise HTTPException(422, "a validation note is required")
            val = dict(v.validation or {}); val.update({"reviewer": u.email, "reviewed_at": now().isoformat(), "review_note": i.note.strip()}); v.validation = val
        old = v.lifecycle; v.lifecycle = i.lifecycle
        log(s, u.email, "framework.lifecycle", f"version:{vid}", {"from": old, "to": i.lifecycle, "note": i.note[:200]}); s.commit(); return {"lifecycle": v.lifecycle, "applications_enabled": FW.enabled(v)}
    class CreditEdit(BaseModel):
        name: str | None = None; mandatory: bool | None = None; max_points: float | None = None; code: str | None = None; category: str | None = None
        condition: dict | None = None; paths: list[dict] | None = None; clear_condition: bool = False; clear_paths: bool = False; meta: dict | None = None
    @app.put("/framework-versions/{vid}/credits/{cid}")
    def edit_credit(vid: int, cid: int, e: CreditEdit, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404)
        if v.published: raise HTTPException(409, "published versions are immutable")
        c = s.get(Credit, cid)
        if not c or c.version_id != vid: raise HTTPException(404)
        if e.code is not None and e.code.strip() != c.code and any(x.code == e.code.strip() for x in v.credits): raise HTTPException(409, "another credit already has that code")
        if e.max_points is not None and e.max_points < 0: raise HTTPException(422, "max points must be 0 or more")
        d = e.model_dump(exclude_none=True); clr = (d.pop("clear_condition", False), d.pop("clear_paths", False))
        cond = None if clr[0] else d.get("condition", c.condition); pth = None if clr[1] else d.get("paths", c.paths)
        mp = d.get("max_points", c.max_points); bad = FW.check_rules(cond or None, pth or None, mp) + FW.check_meta(d.get("meta"))
        if bad: raise HTTPException(422, bad[0])
        for k, val in d.items(): setattr(c, k, val.strip() if isinstance(val, str) else val)
        if clr[0]: c.condition = None
        if clr[1]: c.paths = None
        log(s, u.email, "framework.credit.edit", f"credit:{cid}", d); s.commit(); return {"ok": True}
    # ---- visual credit editor (drafts only) ----
    def draft_of(s, vid):
        v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404, "version not found")
        if v.published: raise HTTPException(409, "published versions are immutable; clone it to a new draft to change it")
        return v
    def editor_json(s, v):
        s.expire(v, ["credits"])
        probs, summ = FW_validate(ver_meta(v), v_content(v)); fw = s.get(Framework, v.framework_id)
        return {"id": v.id, "framework": {"id": fw.id, "code": fw.code, "name": fw.name}, "version": v.version, "published": v.published, "state": FW_state(v), "editable": not v.published, "building_types": v.building_types, "levels": v.levels,
                "validity_years": v.validity_years, "requires_technical_review": v.requires_technical_review, "credits": [{"id": c.id, "code": c.code, "category": c.category, "name": c.name, "mandatory": c.mandatory, "max_points": c.max_points, "condition": c.condition, "paths": c.paths} for c in v.credits],
                "problems": probs, "summary": summ, "can_publish": not any(p["level"] == "error" for p in probs) and not v.published}
    @app.get("/framework-versions/{vid}/editor")
    def fw_editor(vid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404, "version not found")
        return editor_json(s, v)
    class MetaIn(BaseModel):
        version: str | None = None; building_types: list[str] | None = None; levels: list[dict] | None = None; validity_years: int | None = None; clear_validity: bool = False; requires_technical_review: bool | None = None
    @app.put("/framework-versions/{vid}/meta")
    def fw_meta(vid: int, i: MetaIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = draft_of(s, vid)
        if i.version is not None:
            nv = i.version.strip()
            if not nv: raise HTTPException(422, "version label is required")
            if s.query(FrameworkVersion).filter(FrameworkVersion.framework_id == v.framework_id, FrameworkVersion.version == nv, FrameworkVersion.id != v.id).count(): raise HTTPException(409, "that version label is already used")
            v.version = nv
        if i.building_types is not None: v.building_types = [b.strip() for b in i.building_types if b.strip()]
        if i.levels is not None:
            if any(not isinstance(l, dict) for l in i.levels): raise HTTPException(422, "levels must be objects with name and min_points")
            v.levels = [{"name": str(l.get("name", "")).strip(), "min_points": l.get("min_points")} for l in i.levels]
        if i.clear_validity: v.validity_years = None
        elif i.validity_years is not None: v.validity_years = i.validity_years
        if i.requires_technical_review is not None: v.requires_technical_review = i.requires_technical_review
        log(s, u.email, "framework.meta.edit", f"version:{vid}"); s.commit(); return editor_json(s, v)
    class CreditNew(BaseModel): code: str; category: str; name: str; mandatory: bool = False; max_points: float = 0
    @app.post("/framework-versions/{vid}/credits")
    def fw_credit_add(vid: int, i: CreditNew, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = draft_of(s, vid); code = i.code.strip()
        if not code or not i.name.strip() or not i.category.strip(): raise HTTPException(422, "code, category and name are required")
        if i.max_points < 0: raise HTTPException(422, "max points must be 0 or more")
        if any(c.code == code for c in v.credits): raise HTTPException(409, "another credit already has that code")
        c = Credit(version_id=vid, code=code, category=i.category.strip(), name=i.name.strip(), mandatory=i.mandatory, max_points=0 if i.mandatory else i.max_points); s.add(c); s.flush()
        log(s, u.email, "framework.credit.add", f"credit:{c.id}", {"code": code}); s.commit(); return editor_json(s, v)
    @app.delete("/framework-versions/{vid}/credits/{cid}")
    def fw_credit_del(vid: int, cid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = draft_of(s, vid); c = s.get(Credit, cid)
        if not c or c.version_id != vid: raise HTTPException(404)
        s.delete(c); log(s, u.email, "framework.credit.remove", f"credit:{cid}", {"code": c.code}); s.commit(); s.expire(v); return editor_json(s, v)
    class CloneIn(BaseModel): version: str
    @app.post("/framework-versions/{vid}/clone")
    def fw_clone(vid: int, i: CloneIn, u=Depends(user), s=Depends(db)):
        """Copy any version (published or not) into a new draft of the same framework, to be edited and published separately."""
        need(u, "admin"); v = s.get(FrameworkVersion, vid); nv = i.version.strip()
        if not v: raise HTTPException(404, "version not found")
        if not nv: raise HTTPException(422, "version label is required")
        if s.query(FrameworkVersion).filter_by(framework_id=v.framework_id, version=nv).count(): raise HTTPException(409, "that version label is already used")
        # nobody has reviewed the copy, so it does not carry the original's review; where a source is recorded it must be validated again
        review = None if v.validation is None else {k: x for k, x in v.validation.items() if k not in ("reviewer", "reviewed_at", "review_note")}
        n = FrameworkVersion(framework_id=v.framework_id, version=nv, building_types=list(v.building_types or []), levels=[dict(l) for l in v.levels or []], validity_years=v.validity_years, requires_technical_review=v.requires_technical_review,
                             lifecycle="under_validation" if v.lifecycle == "validated" and v.provenance else v.lifecycle, provenance=v.provenance, validation=review, rules=v.rules)
        s.add(n); s.flush()
        for c in v.credits: s.add(Credit(version_id=n.id, code=c.code, category=c.category, name=c.name, mandatory=c.mandatory, max_points=c.max_points, condition=c.condition, paths=c.paths, meta=c.meta))
        log(s, u.email, "framework.clone", f"version:{n.id}", {"from": vid}); s.commit(); return {"version_id": n.id}
    @app.delete("/framework-versions/{vid}")
    def fw_discard(vid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = draft_of(s, vid)
        if s.query(Application).filter_by(version_id=vid).count() or s.query(FrameworkAddendum).filter((FrameworkAddendum.base_version_id == vid) | (FrameworkAddendum.result_version_id == vid)).count(): raise HTTPException(409, "this draft is referenced by applications or addenda")
        log(s, u.email, "framework.discard", f"version:{vid}", {"version": v.version}); s.delete(v); s.commit(); return {"ok": True}

    @app.get("/frameworks")
    def list_fw(u=Depends(user), s=Depends(db)):
        need(u, "admin")
        return [dict(id=f.id, code=f.code, name=f.name, versions=[dict(id=v.id, version=v.version, published=v.published, credits=len(v.credits), validity_years=v.validity_years,
                requires_technical_review=v.requires_technical_review, state=FW_state(v), lifecycle=v.lifecycle, applications_enabled=FW.enabled(v), effective_from=v.effective_from, effective_until=v.effective_until, parent_version_id=v.parent_version_id) for v in s.query(FrameworkVersion).filter_by(framework_id=f.id).order_by(FrameworkVersion.id)]) for f in s.query(Framework).order_by(Framework.id)]
    @app.get("/framework-versions/{vid}")
    def get_ver(vid: int, u=Depends(user), s=Depends(db)):
        v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404)
        return {"id": v.id, "version": v.version, "published": v.published, "state": FW_state(v), "lifecycle": v.lifecycle, "applications_enabled": FW.enabled(v), "provenance": v.provenance, "validation": v.validation, "rules": v.rules,
                "effective_from": v.effective_from, "effective_until": v.effective_until, "levels": v.levels,
                "credits": [{"id": c.id, "code": c.code, "mandatory": c.mandatory, "max_points": c.max_points} for c in v.credits]}

    # ---- framework addenda and effective dates ----
    from . import frameworks as FW
    def v_child(s, v): return s.query(FrameworkVersion).filter_by(parent_version_id=v.id, published=True).order_by(FrameworkVersion.id.desc()).first()
    def latest_in_chain(s, v):
        while True:
            ch = v_child(s, v)
            if not ch: return v
            v = ch
    class EffIn(BaseModel): effective_from: str | None = None; effective_until: str | None = None
    @app.put("/framework-versions/{vid}/effective")
    def set_effective(vid: int, i: EffIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); v = s.get(FrameworkVersion, vid)
        if not v: raise HTTPException(404)
        try:
            f = FW.check_date(i.effective_from, "effective_from") if i.effective_from else None; t_ = FW.check_date(i.effective_until, "effective_until") if i.effective_until else None
        except ValueError as e: raise HTTPException(422, str(e))
        if f and t_ and t_ < f: raise HTTPException(422, "effective_until is before effective_from")
        v.effective_from, v.effective_until = i.effective_from or None, i.effective_until or None
        log(s, u.email, "framework.effective", f"version:{vid}", i.model_dump()); s.commit(); return {"state": FW.state(v)}
    @app.get("/frameworks/available-versions")
    def available_versions(building_id: int | None = None, u=Depends(user), s=Depends(db)):
        """Versions an application can be started on today: published and in force, and applicable to the building's category."""
        cat = None
        if building_id: cat = get_b(s, u, building_id).category
        out = []
        for v in s.query(FrameworkVersion).filter_by(published=True).order_by(FrameworkVersion.id):
            if FW.state(v) != "in_force" or not FW.enabled(v) or (cat and cat not in (v.building_types or [])): continue
            fw = s.get(Framework, v.framework_id); out.append({"id": v.id, "framework": fw.name, "code": fw.code, "version": v.version, "effective_from": v.effective_from, "effective_until": v.effective_until})
        return out
    class AddIn(BaseModel): title: str; rationale: str = ""; effective_from: str; changes: list[dict]
    def addendum_check(s, base, i):
        if not base or not base.published: raise HTTPException(404, "base version not found or not published")
        if len(i.title.strip()) < 3: raise HTTPException(422, "give the addendum a title")
        try:
            d = FW.check_date(i.effective_from, "effective_from")
            res = FW.apply_changes(v_content(base), base.levels, base.validity_years, i.changes)
        except ValueError as e: raise HTTPException(422, str(e))
        return d, res
    def addendum_json(a, s):
        base = s.get(FrameworkVersion, a.base_version_id)
        return {"id": a.id, "base_version_id": a.base_version_id, "base_version": base.version, "number": a.number, "title": a.title, "rationale": a.rationale, "effective_from": a.effective_from,
                "status": a.status, "changes": a.changes, "result_version_id": a.result_version_id, "created_by": a.created_by, "published_by": a.published_by}
    @app.post("/framework-versions/{vid}/addenda")
    def new_addendum(vid: int, i: AddIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); base = s.get(FrameworkVersion, vid); addendum_check(s, base, i)
        if v_child(s, base): raise HTTPException(409, "this version has already been amended; start from the newest version")
        n = (s.query(FrameworkAddendum).filter_by(base_version_id=vid).count() or 0) + 1
        a = FrameworkAddendum(base_version_id=vid, number=n, title=i.title.strip(), rationale=i.rationale, effective_from=i.effective_from, changes=i.changes, created_by=u.email); s.add(a); s.flush()
        log(s, u.email, "addendum.create", f"addendum:{a.id}", {"base": vid}); s.commit(); return {"id": a.id, "number": n}
    @app.get("/framework-versions/{vid}/addenda")
    def list_addenda(vid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); return [addendum_json(a, s) for a in s.query(FrameworkAddendum).filter_by(base_version_id=vid).order_by(FrameworkAddendum.number)]
    def get_add(s, aid, draft=False):
        a = s.get(FrameworkAddendum, aid)
        if not a: raise HTTPException(404, "not found")
        if draft and a.status != "draft": raise HTTPException(409, "published addenda are immutable")
        return a
    @app.put("/addenda/{aid}")
    def edit_addendum(aid: int, i: AddIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); a = get_add(s, aid, True); addendum_check(s, s.get(FrameworkVersion, a.base_version_id), i)
        a.title, a.rationale, a.effective_from, a.changes = i.title.strip(), i.rationale, i.effective_from, i.changes; log(s, u.email, "addendum.edit", f"addendum:{aid}"); s.commit(); return {"ok": True}
    @app.delete("/addenda/{aid}")
    def del_addendum(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); a = get_add(s, aid, True); s.delete(a); log(s, u.email, "addendum.delete", f"addendum:{aid}"); s.commit(); return {"ok": True}
    @app.get("/addenda/{aid}/impact")
    def addendum_impact(aid: int, u=Depends(user), s=Depends(db)):
        """What publishing would change: credit differences and, for every application on the base version, its score before and after."""
        need(u, "admin"); a = get_add(s, aid); base = s.get(FrameworkVersion, a.base_version_id)
        credits, levels, validity = FW.apply_changes(v_content(base), base.levels, base.validity_years, a.changes)
        apps = []; summary = {"applications": 0, "rating_changes": 0, "prerequisites_newly_unmet": 0}
        for ap in s.query(Application).filter_by(version_id=base.id).order_by(Application.id):
            p = FW.preview_application(base.credits, base.levels, ap.assessments, credits, levels); b = s.get(Building, ap.building_id)
            apps.append({"application_id": ap.id, "building": b.name, "status": ap.status, "can_continue_on_old_version": True, "can_move": ap.status in ("Draft", "Clarification requested"), **p})
            summary["applications"] += 1; summary["rating_changes"] += int(p["rating_changes"]); summary["prerequisites_newly_unmet"] += int(p["old"]["prerequisites_met"] and not p["new"]["prerequisites_met"])
        certs = s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.version_id == base.id, Certificate.status == "Active").count()
        return {"addendum": addendum_json(a, s), "diff": FW.diff(v_content(base), credits, base.levels, levels, base.validity_years, validity), "summary": {**summary, "active_certificates_unaffected": certs}, "applications": apps,
                "note": "Applications already started stay on the base version unless moved; issued certificates are never changed."}
    @app.post("/addenda/{aid}/publish")
    def publish_addendum(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); a = get_add(s, aid, True); base = s.get(FrameworkVersion, a.base_version_id)
        if v_child(s, base): raise HTTPException(409, "this version has already been amended; start from the newest version")
        if a.effective_from < dt.date.today().isoformat(): raise HTTPException(409, "the effective date is in the past; set today or a later date before publishing")
        credits, levels, validity = FW.apply_changes(v_content(base), base.levels, base.validity_years, a.changes)
        nv = FrameworkVersion(framework_id=base.framework_id, version=f"{base.version}.{a.number}", building_types=base.building_types, levels=levels, validity_years=validity,
                              requires_technical_review=base.requires_technical_review, published=True, effective_from=a.effective_from, parent_version_id=base.id,
                              lifecycle=base.lifecycle, provenance=base.provenance, validation=base.validation, rules=base.rules); s.add(nv); s.flush()
        for c in credits: s.add(Credit(version_id=nv.id, **c))
        end = (dt.date.fromisoformat(a.effective_from) - dt.timedelta(days=1)).isoformat()
        if not base.effective_until or base.effective_until > end: base.effective_until = end
        a.status, a.result_version_id, a.published_by, a.published_at = "published", nv.id, u.email, now()
        log(s, u.email, "addendum.publish", f"addendum:{aid}", {"base": base.id, "new_version": nv.id, "effective_from": a.effective_from}); s.commit(); return {"version_id": nv.id, "version": nv.version, "effective_from": a.effective_from}

    # ---- moving a draft application to another framework version ----
    def move_targets(s, a, b):
        cur = s.get(FrameworkVersion, a.version_id)
        return [v for v in s.query(FrameworkVersion).filter_by(framework_id=cur.framework_id, published=True).order_by(FrameworkVersion.id)
                if v.id != cur.id and FW.state(v) == "in_force" and FW.enabled(v) and b.category in (v.building_types or [])]
    def move_check(s, u, aid, to):
        need(u, "owner", "consultant", "admin"); a = get_app(s, aid, u); b = s.get(Building, a.building_id)
        if a.status != "Draft": raise HTTPException(409, f"only draft applications can be moved (this one is {a.status}); applications under review stay on their version")
        tv = s.get(FrameworkVersion, to)
        if not tv or tv not in move_targets(s, a, b): raise HTTPException(422, "that version is not available for this application: it must be a published version of the same framework, in force, and applicable to the building category")
        return a, b, tv
    @app.get("/applications/{aid}/newer-versions")
    def newer_versions(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); b = s.get(Building, a.building_id)
        return [{"id": v.id, "version": v.version, "effective_from": v.effective_from, "effective_until": v.effective_until, "newer": v.id > a.version_id} for v in move_targets(s, a, b)]
    @app.get("/applications/{aid}/version-preview")
    def version_preview(aid: int, to: int, u=Depends(user), s=Depends(db)):
        a, b, tv = move_check(s, u, aid, to); cur = s.get(FrameworkVersion, a.version_id)
        p = FW.preview_application(cur.credits, cur.levels, a.assessments, v_content(tv), tv.levels)
        ev = [e for e in s.query(Evidence).filter_by(application_id=aid) if e.status != "Superseded"]; new_codes = {c.code for c in tv.credits}; old_code = {c.id: c.code for c in cur.credits}
        orphan = [e.title for e in ev if (e.credit_ids or []) and not any(old_code.get(i) in new_codes for i in e.credit_ids)]
        return {"from": {"id": cur.id, "version": cur.version}, "to": {"id": tv.id, "version": tv.version}, **p, "evidence_left_without_credit": orphan,
                "diff": FW.diff(v_content(cur), v_content(tv), cur.levels, tv.levels, cur.validity_years, tv.validity_years), "can_move": True}
    class MoveIn(BaseModel): version_id: int; confirm: bool = False
    @app.post("/applications/{aid}/move-version")
    def move_version(aid: int, i: MoveIn, u=Depends(user), s=Depends(db)):
        if not i.confirm: raise HTTPException(422, "review GET /applications/{id}/version-preview and send confirm=true")
        a, b, tv = move_check(s, u, aid, i.version_id); cur = s.get(FrameworkVersion, a.version_id)
        old_code = {c.id: c.code for c in cur.credits}; claims = {old_code[x.credit_id]: x.claimed_points or 0 for x in a.assessments if x.credit_id in old_code}
        for x in list(a.assessments): s.delete(x)
        s.flush(); s.expire(a, ["assessments"]); new_id = {}; capped = 0
        for c in tv.credits:
            cl = claims.get(c.code, 0); cp = min(cl, c.max_points); capped += int(cp < cl); new_id[c.code] = c.id
            s.add(new_assessment(aid, c, b, cp))
        dropped = 0
        for e in s.query(Evidence).filter_by(application_id=aid):
            ids = [new_id[old_code[i]] for i in (e.credit_ids or []) if old_code.get(i) in new_id]; dropped += int(bool(e.credit_ids) and not ids); e.credit_ids = ids
        for o in s.query(Observation).filter_by(application_id=aid):
            if o.credit_id: o.credit_id = new_id.get(old_code.get(o.credit_id))
        s.add(AppStatusHistory(application_id=aid, from_status=a.status, to_status=a.status, reason=f"moved from framework version {cur.version} to {tv.version}", by=u.email)); a.version_id = tv.id
        log(s, u.email, "application.move_version", f"app:{aid}", {"from": cur.id, "to": tv.id, "claims_capped": capped, "evidence_unmapped": dropped}); s.commit()
        return {"application_id": aid, "version_id": tv.id, "version": tv.version, "claims_capped": capped, "evidence_without_credit": dropped}

    # ---- buildings (REG) ----
    from . import profile as PR
    class BIn(BaseModel):
        name: str; category: str; lat: float; lon: float; built_up_area: float; floors: int; stage: str = "design"
        ownership_type: str | None = None; developer_name: str | None = None; use_type: str | None = None
        address: str | None = None; city: str | None = None; district: str | None = None; state: str | None = None; pin_code: str | None = None
        country: str = "IN"; climate_zone: str | None = None; elevation_m: float | None = None
        plot_area: float | None = None; carpet_area: float | None = None; basement_area: float | None = None; basement_levels: int | None = None
        height_m: float | None = None; construction_year: int | None = None; occupancy_capacity: int | None = None; systems: dict | None = None
    def b_dict(b): return {f: getattr(b, f) for f in list(PR.EDITABLE) + ["stage"]}
    def create_building(s, u, data, force=False):
        try: PR.validate(data)
        except PR.ProfileError as e: raise HTTPException(422, str(e))
        dup = s.query(Building).filter_by(org_id=u.org_id, name=data["name"]).first()
        if not dup:
            for o in s.query(Building).filter_by(org_id=u.org_id):
                if o.lat is not None and o.lon is not None and PR.metres(o.lat, o.lon, data["lat"], data["lon"]) < 25: dup = o; break
        if dup and not force: raise HTTPException(409, f"possible duplicate of {dup.code} (same name or within 25 m); resubmit with force=true")
        x = Building(**data, org_id=u.org_id, code="PENDING"); s.add(x); s.flush(); x.code = f"GB-{dt.datetime.now().year}-{x.id:05d}"
        s.add(BuildingOwnership(building_id=x.id, from_org_id=None, to_org_id=u.org_id, reason="registered", by=u.email))
        log(s, u.email, "building.register", x.code); return x
    @app.post("/buildings")
    def mk_b(b: BIn, force: bool = False, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); x = create_building(s, u, b.model_dump(), force); s.commit()
        pct, missing = PR.completeness(b_dict(x)); return {"id": x.id, "code": x.code, "profile_completeness": pct}
    def new_assessment(aid, c, b, claim=0):
        """Assessment for a credit; credits whose condition the building does not meet start as Not applicable."""
        ap, why = FW.applies(c.condition, b)
        return Assessment(application_id=aid, credit_id=c.id, claimed_points=0 if (not ap or c.paths) else claim, decision="Pending" if ap else "Not applicable", comment=None if ap else why)
    def refresh_applicability(s, a, b):
        """Bring an application that is not yet submitted into line with the building as it is now."""
        rows = {x.credit_id: x for x in a.assessments}
        for c in s.get(FrameworkVersion, a.version_id).credits:
            x = rows.get(c.id)
            if x is None: continue
            ap, why = FW.applies(c.condition, b)
            if not ap: x.decision, x.comment, x.claimed_points, x.awarded_points, x.path = "Not applicable", why, 0, None, None
            elif x.decision == "Not applicable": x.decision, x.comment = "Pending", None
    def refresh_drafts(s, b):
        for a in s.query(Application).filter_by(building_id=b.id, status="Draft"): refresh_applicability(s, a, b)
    def get_b(s, u, bid):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b); return b
    LOCKED_FIELDS = {"built_up_area", "category", "floors", "lat", "lon", "plot_area"}
    ACTIVE_APP = ("Submitted", "Under review", "Clarification requested", "Technical review", "Ready for approval", "Appealed")
    @app.patch("/buildings/{bid}")
    def edit_b(bid: int, changes: dict, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = get_b(s, u, bid); s.refresh(b, with_for_update=ROW_LOCK)      # a submission cannot slip in between the check below and the change
        bad = [k for k in changes if k not in PR.EDITABLE]
        if bad: raise HTTPException(422, f"cannot edit: {sorted(bad)} (stage, ownership and ids have dedicated endpoints)")
        try: PR.validate(changes, b_dict(b))
        except PR.ProfileError as e: raise HTTPException(422, str(e))
        diff = {k: v for k, v in changes.items() if getattr(b, k) != v}
        if not diff: return {"changed": []}
        if LOCKED_FIELDS & set(diff) and s.query(Application).filter(Application.building_id == bid, Application.status.in_(ACTIVE_APP)).count():
            raise HTTPException(409, f"core fields {sorted(LOCKED_FIELDS & set(diff))} are locked while an application is under assessment")
        for k, v in diff.items():
            s.add(BuildingChange(building_id=bid, field=k, old=json.dumps(getattr(b, k)), new=json.dumps(v), by=u.email)); setattr(b, k, v)
        refresh_drafts(s, b)
        log(s, u.email, "building.edit", b.code, {"fields": sorted(diff)}); s.commit(); return {"changed": sorted(diff)}
    @app.get("/buildings/{bid}/changes")
    def b_changes(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid)
        return [{"field": c.field, "old": json.loads(c.old), "new": json.loads(c.new), "by": c.by, "at": str(c.at)} for c in s.query(BuildingChange).filter_by(building_id=bid).order_by(BuildingChange.id)]
    class StageIn(BaseModel): stage: str; reason: str = ""
    @app.post("/buildings/{bid}/stage")
    def set_stage(bid: int, i: StageIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); b = get_b(s, u, bid)
        if i.stage not in PR.STAGES: raise HTTPException(422, f"stage must be one of {PR.STAGES}")
        cur = b.stage if b.stage in PR.STAGES else "design"
        if i.stage == cur: raise HTTPException(409, f"already in stage {cur}")
        if PR.STAGES.index(i.stage) < PR.STAGES.index(cur) and u.role != "admin": raise HTTPException(403, "moving a building back a lifecycle stage needs an administrator")
        if len(i.reason.strip()) < 5 and PR.STAGES.index(i.stage) < PR.STAGES.index(cur): raise HTTPException(422, "a reason is required to move backwards")
        s.add(BuildingChange(building_id=bid, field="stage", old=json.dumps(b.stage), new=json.dumps(i.stage), by=u.email)); b.stage = i.stage
        refresh_drafts(s, b)
        log(s, u.email, "building.stage", b.code, {"to": i.stage, "reason": i.reason})
        left = CN.checklist(cur, s.query(ChecklistItem).filter_by(building_id=bid, stage=cur).all())["outstanding"]; s.commit(); return {"stage": b.stage, "outstanding_in_previous_stage": left}
    # ---- construction monitoring: stage checklists, milestones, inspection schedule ----
    from . import construction as CN
    CONSTR = ("owner", "consultant", "admin", "facility_manager", "contractor")
    class MilestoneIn(BaseModel):
        name: str; phase: str; planned_date: str; actual_date: str | None = None; percent: float = 0; note: str | None = None
    def ms_check(d):
        try: CN.validate_milestone(d)
        except CN.ConstructionError as e: raise HTTPException(422, str(e))
    @app.post("/buildings/{bid}/milestones")
    def add_milestone(bid: int, i: MilestoneIn, u=Depends(user), s=Depends(db)):
        need(u, *CONSTR); get_b(s, u, bid); ms_check(i.model_dump())
        x = Milestone(building_id=bid, name=i.name.strip(), phase=i.phase, planned_date=i.planned_date, actual_date=i.actual_date, percent=i.percent, note=i.note, created_by=u.email)
        s.add(x); s.flush(); log(s, u.email, "milestone.add", f"building:{bid}", {"id": x.id, "name": x.name}); s.commit(); return {"id": x.id}
    @app.put("/milestones/{mid}")
    def upd_milestone(mid: int, i: MilestoneIn, u=Depends(user), s=Depends(db)):
        need(u, *CONSTR); x = s.get(Milestone, mid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id); ms_check(i.model_dump())
        old = x.percent; x.name, x.phase, x.planned_date, x.actual_date, x.percent, x.note = i.name.strip(), i.phase, i.planned_date, i.actual_date, i.percent, i.note; x.updated = dt.datetime.utcnow()
        log(s, u.email, "milestone.update", f"building:{x.building_id}", {"id": mid, "percent": [old, i.percent]}); s.commit(); return {"ok": True}
    @app.delete("/milestones/{mid}")
    def del_milestone(mid: int, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); x = s.get(Milestone, mid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id); log(s, u.email, "milestone.delete", f"building:{x.building_id}", {"id": mid, "name": x.name}); s.delete(x); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/construction")
    def construction_dash(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = CN.dashboard(s.query(Milestone).filter_by(building_id=bid).all())
        today = dt.date.today().isoformat()
        sch = s.query(InspectionSchedule).filter_by(building_id=bid).order_by(InspectionSchedule.due).all()
        d["inspections"] = [{"id": x.id, "title": x.title, "due": x.due, "assignee": x.assignee, "status": x.status, "inspection_id": x.inspection_id,
                             "overdue": x.status == "scheduled" and x.due < today} for x in sch]
        d["open_non_conformances"] = s.query(NonConformance).filter(NonConformance.building_id == bid, NonConformance.status != "Verified closed").count()
        d["stage"] = b.stage; d["checklist"] = CN.checklist(b.stage if b.stage in PR.STAGES else "design", s.query(ChecklistItem).filter_by(building_id=bid, stage=b.stage).all())
        d["building"] = {"id": b.id, "name": b.name}; return d
    def stage_arg(b, stage):
        st = stage or (b.stage if b.stage in PR.STAGES else "design")
        if st not in PR.STAGES: raise HTTPException(422, f"stage must be one of {PR.STAGES}")
        return st
    @app.get("/buildings/{bid}/checklist")
    def get_checklist(bid: int, stage: str | None = None, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); st = stage_arg(b, stage); return CN.checklist(st, s.query(ChecklistItem).filter_by(building_id=bid, stage=st).all())
    class CheckIn(BaseModel): done: bool; note: str | None = None
    @app.put("/buildings/{bid}/checklist/{stage}/{code}")
    def tick(bid: int, stage: str, code: str, i: CheckIn, u=Depends(user), s=Depends(db)):
        need(u, *CONSTR); b = get_b(s, u, bid); st = stage_arg(b, stage)
        tpl = {c: (tx, rq) for c, tx, rq in CN.TEMPLATES[st]}
        r = s.query(ChecklistItem).filter_by(building_id=bid, stage=st, code=code).first()
        if not r:
            if code not in tpl: raise HTTPException(404, "no such checklist item")
            r = ChecklistItem(building_id=bid, stage=st, code=code, text=tpl[code][0], required=tpl[code][1]); s.add(r)
        r.done = i.done; r.note = i.note; r.done_by = u.email if i.done else None; r.done_at = dt.datetime.utcnow() if i.done else None
        log(s, u.email, "checklist.tick" if i.done else "checklist.untick", f"building:{bid}", {"stage": st, "code": code}); s.commit()
        return CN.checklist(st, s.query(ChecklistItem).filter_by(building_id=bid, stage=st).all())
    class CustomCheckIn(BaseModel): text: str; required: bool = False
    @app.post("/buildings/{bid}/checklist/{stage}")
    def add_check(bid: int, stage: str, i: CustomCheckIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); b = get_b(s, u, bid); st = stage_arg(b, stage)
        if len(i.text.strip()) < 3: raise HTTPException(422, "describe the checklist item")
        n = s.query(ChecklistItem).filter_by(building_id=bid, stage=st, custom=True).count() + 1
        s.add(ChecklistItem(building_id=bid, stage=st, code=f"X-{n}", text=i.text.strip(), required=i.required, custom=True)); log(s, u.email, "checklist.add", f"building:{bid}", {"stage": st, "text": i.text}); s.commit()
        return CN.checklist(st, s.query(ChecklistItem).filter_by(building_id=bid, stage=st).all())
    class SchedIn(BaseModel): title: str; due: str; assignee: str | None = None
    @app.post("/buildings/{bid}/inspection-schedule")
    def sched(bid: int, i: SchedIn, u=Depends(user), s=Depends(db)):
        need(u, *CONSTR, "assessor"); get_b(s, u, bid)
        try: dt.date.fromisoformat(i.due)
        except ValueError: raise HTTPException(422, "due must be a date (YYYY-MM-DD)")
        if not i.title.strip(): raise HTTPException(422, "a title is required")
        x = InspectionSchedule(building_id=bid, title=i.title.strip(), due=i.due, assignee=i.assignee, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "inspection.schedule", f"building:{bid}", {"id": x.id, "due": i.due}); s.commit(); return {"id": x.id}
    class SchedDone(BaseModel): status: str; inspection_id: int | None = None
    @app.put("/inspection-schedule/{sid}")
    def sched_set(sid: int, i: SchedDone, u=Depends(user), s=Depends(db)):
        need(u, *CONSTR, "assessor"); x = s.get(InspectionSchedule, sid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id)
        if i.status not in ("done", "cancelled", "scheduled"): raise HTTPException(422, "status must be done, cancelled or scheduled")
        if i.inspection_id:
            ins = s.get(Inspection, i.inspection_id)
            if not ins or ins.building_id != x.building_id: raise HTTPException(422, "that inspection belongs to another building")
            x.inspection_id = ins.id
        x.status = i.status; log(s, u.email, "inspection.schedule.set", f"building:{x.building_id}", {"id": sid, "status": i.status}); s.commit(); return {"ok": True}
    # floors and campuses
    class FloorIn(BaseModel): label: str; level: int; area: float; use: str | None = None
    from . import ifc as IFC
    class BimIn(BaseModel): content_base64: str; first_level: int = 1; set_location: bool = False
    def read_ifc(i):
        import base64
        if len(i.content_base64) > 56_000_000: raise HTTPException(413, "file too large (40 MB limit)")
        try: raw = base64.b64decode(i.content_base64, validate=False)
        except Exception: raise HTTPException(422, "content_base64 is not valid base64")
        try: return IFC.read(raw)
        except IFC.IfcError as e: raise HTTPException(422, str(e))
    @app.post("/buildings/{bid}/bim/preview")
    def bim_preview(bid: int, i: BimIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = get_b(s, u, bid); r = read_ifc(i)
        have = {f.level for f in s.query(BuildingFloor).filter_by(building_id=bid)}; total = sum(f["area_m2"] or 0 for f in r["floors"])
        for n, f in enumerate(r["floors"]): f["proposed_level"] = i.first_level + n; f["clashes"] = f["proposed_level"] in have
        r["total_area_m2"] = round(total, 1); r["building_built_up_area_m2"] = b.built_up_area
        r["warnings"] = ([f"floor areas ({total:.0f} m²) exceed the registered built-up area ({b.built_up_area:.0f} m²)"] if b.built_up_area and total > b.built_up_area * 1.0001 else []) + (["some levels already exist and will be skipped"] if any(f["clashes"] for f in r["floors"]) else [])
        return r
    @app.post("/buildings/{bid}/bim/apply")
    def bim_apply(bid: int, i: BimIn, u=Depends(user), s=Depends(db)):
        """Create floors from the model's storeys (only those with an area; existing levels are skipped, never overwritten)."""
        need(u, "owner", "consultant"); b = get_b(s, u, bid); r = read_ifc(i)
        have = {f.level for f in s.query(BuildingFloor).filter_by(building_id=bid)}; cur = sum(f.area or 0 for f in s.query(BuildingFloor).filter_by(building_id=bid)); made = []; skipped = []
        for n, f in enumerate(r["floors"]):
            lv = i.first_level + n
            if not f["area_m2"]: skipped.append(dict(label=f["label"], reason="no area in the model")); continue
            if lv in have: skipped.append(dict(label=f["label"], reason=f"level {lv} already exists")); continue
            if b.built_up_area and cur + f["area_m2"] > b.built_up_area * 1.0001: skipped.append(dict(label=f["label"], reason="would exceed the built-up area")); continue
            s.add(BuildingFloor(building_id=bid, label=f["label"][:80], level=lv, area=f["area_m2"])); cur += f["area_m2"]; made.append(dict(label=f["label"], level=lv, area=f["area_m2"]))
        loc = False
        if i.set_location and r["site"] and r["site"]["lat"] is not None and (b.lat is None or b.lon is None): b.lat, b.lon = r["site"]["lat"], r["site"]["lon"]; loc = True
        log(s, u.email, "bim.apply", b.code, {"floors": len(made), "skipped": len(skipped)}); s.commit(); return {"created": made, "skipped": skipped, "location_set": loc}
    @app.post("/buildings/{bid}/floors")
    def add_floor(bid: int, f: FloorIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = get_b(s, u, bid)
        if f.area <= 0 or not f.label.strip(): raise HTTPException(422, "label and a positive area are required")
        if s.query(BuildingFloor).filter_by(building_id=bid, level=f.level).first(): raise HTTPException(409, f"level {f.level} already exists")
        total = sum(x.area or 0 for x in s.query(BuildingFloor).filter_by(building_id=bid)) + f.area
        if b.built_up_area and total > b.built_up_area * 1.0001: raise HTTPException(422, f"floor areas ({total:.0f}) would exceed the building's built-up area ({b.built_up_area:.0f})")
        x = BuildingFloor(building_id=bid, **f.model_dump()); s.add(x); s.flush(); log(s, u.email, "floor.add", b.code); s.commit(); return {"id": x.id}
    @app.get("/buildings/{bid}/floors")
    def list_floors(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid)
        return [{"id": f.id, "label": f.label, "level": f.level, "area": f.area, "use": f.use} for f in s.query(BuildingFloor).filter_by(building_id=bid).order_by(BuildingFloor.level)]
    class CampusIn(BaseModel): name: str
    @app.post("/campuses")
    def mk_campus(c: CampusIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); x = Campus(org_id=u.org_id, name=c.name.strip()); s.add(x); s.flush(); log(s, u.email, "campus.create", f"campus:{x.id}"); s.commit(); return {"id": x.id}
    @app.post("/buildings/{bid}/campus")
    def set_campus(bid: int, campus_id: int, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = get_b(s, u, bid); c = s.get(Campus, campus_id)
        if not c or c.org_id != b.org_id: raise HTTPException(404, "campus")
        b.campus_id = campus_id; s.add(BuildingChange(building_id=bid, field="campus_id", old="null", new=json.dumps(campus_id), by=u.email)); s.commit(); return {"ok": True}
    @app.get("/campuses/{cid}")
    def get_campus(cid: int, u=Depends(user), s=Depends(db)):
        c = s.get(Campus, cid)
        if not c or (u.role in APPLICANT_SIDE and c.org_id != u.org_id): raise HTTPException(404)
        bs = s.query(Building).filter_by(campus_id=cid).all()
        return {"id": c.id, "name": c.name, "buildings": [{"id": b.id, "code": b.code, "name": b.name} for b in bs], "total_built_up_area": sum(b.built_up_area or 0 for b in bs)}
    # ownership transfer (platform admin only, to prevent hijacking a building)
    class TransferIn(BaseModel): to_org_id: int; reason: str
    @app.post("/buildings/{bid}/transfer")
    def transfer(bid: int, t: TransferIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        if len(t.reason.strip()) < 5: raise HTTPException(422, "a reason is required")
        if not s.get(Org, t.to_org_id): raise HTTPException(404, "target organisation")
        if t.to_org_id == b.org_id: raise HTTPException(409, "building already belongs to that organisation")
        s.add(BuildingOwnership(building_id=bid, from_org_id=b.org_id, to_org_id=t.to_org_id, reason=t.reason.strip(), by=u.email))
        b.org_id, b.campus_id = t.to_org_id, None
        for usr in org_users(s, t.to_org_id): notify(s, usr.id, "building_transferred", f"Building {b.code} ({b.name}) was transferred to your organisation.", b.code, f"xfer:{b.id}:{t.to_org_id}:{usr.id}:{s.query(BuildingOwnership).filter_by(building_id=bid).count()}")
        log(s, u.email, "building.transfer", b.code, {"to": t.to_org_id}); s.commit(); return {"org_id": b.org_id}
    @app.get("/buildings/{bid}/ownership-history")
    def own_hist(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid)
        return [{"from_org_id": o.from_org_id, "to_org_id": o.to_org_id, "reason": o.reason, "by": o.by, "at": str(o.at)} for o in s.query(BuildingOwnership).filter_by(building_id=bid).order_by(BuildingOwnership.id)]
    # CSV bulk import: dry run by default
    class ImportIn(BaseModel): csv_text: str; commit: bool = False; force: bool = False
    @app.post("/buildings/import")
    def import_csv(i: ImportIn, u=Depends(user), s=Depends(db)):
        import csv, io
        need(u, "owner", "consultant")
        if len(i.csv_text) > 1_000_000: raise HTTPException(413, "file too large (1 MB max)")
        rows = list(csv.DictReader(io.StringIO(i.csv_text)))
        if not rows: raise HTTPException(422, "no rows found (a header row is required)")
        if len(rows) > 500: raise HTTPException(422, "at most 500 rows per import")
        need_cols = {"name", "category", "lat", "lon", "built_up_area", "floors"}
        missing = need_cols - set(rows[0].keys())
        if missing: raise HTTPException(422, f"missing columns: {sorted(missing)}")
        ints = {"floors", "basement_levels", "construction_year", "occupancy_capacity"}; floats = {"lat", "lon", "built_up_area", "plot_area", "carpet_area", "basement_area", "height_m", "elevation_m"}
        report, seen, created = [], set(), 0
        spots = [(o.lat, o.lon, o.code) for o in s.query(Building).filter_by(org_id=u.org_id) if o.lat is not None and o.lon is not None]
        for n, r in enumerate(rows, start=2):
            data, err = {}, None
            try:
                for k, v in r.items():
                    if k is None or v is None or v.strip() == "": continue
                    if k not in PR.EDITABLE | {"stage"}: raise ValueError(f"unknown column '{k}'")
                    data[k] = int(v) if k in ints else float(v) if k in floats else v.strip()
                for k in need_cols:
                    if k not in data: raise ValueError(f"{k} is required")
                PR.validate(data)
                if data["name"].lower() in seen: raise ValueError("duplicate name inside this file")
                if s.query(Building).filter_by(org_id=u.org_id, name=data["name"]).first() and not i.force: raise ValueError("a building with this name already exists")
                near = next((what for la, lo, what in spots if PR.metres(la, lo, data["lat"], data["lon"]) < 25), None)      # the rule registration applies
                if near and not i.force: raise ValueError(f"possible duplicate of {near} (within 25 m)")
            except (ValueError, PR.ProfileError) as e: err = str(e)
            if err: report.append({"row": n, "name": r.get("name"), "ok": False, "error": err}); continue
            seen.add(data["name"].lower()); spots.append((data["lat"], data["lon"], f"row {n}"))
            if i.commit:
                x = Building(**data, org_id=u.org_id, code="PENDING"); s.add(x); s.flush(); x.code = f"GB-{dt.datetime.now().year}-{x.id:05d}"
                s.add(BuildingOwnership(building_id=x.id, from_org_id=None, to_org_id=u.org_id, reason="bulk import", by=u.email)); created += 1
                report.append({"row": n, "name": data["name"], "ok": True, "code": x.code})
            else: report.append({"row": n, "name": data["name"], "ok": True})
        if i.commit: log(s, u.email, "building.import", "bulk", {"created": created}); s.commit()
        return {"dry_run": not i.commit, "valid": sum(1 for x in report if x["ok"]), "invalid": sum(1 for x in report if not x["ok"]), "created": created, "rows": report}
    @app.get("/buildings/{bid}")
    def get_building(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = b_dict(b); pct, missing = PR.completeness(d)
        return {"id": b.id, "code": b.code, "org_id": b.org_id, "campus_id": b.campus_id, **d, "profile_completeness": pct, "missing_fields": missing}
    def passport_land(s, bid):
        x = s.query(LandCover).filter(LandCover.building_id == bid, LandCover.status == "ok", LandCover.theme.in_(BH.AREA_THEMES)).order_by(LandCover.id.desc()).first()
        return None if not x else {"theme": x.theme, "radius_m": x.radius_m, "latest": x.summary["latest"], "change": x.summary["change"], "fetched": x.created.isoformat() if x.created else None}
    @app.get("/buildings/{bid}/passport")
    def passport(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = b_dict(b); pct, missing = PR.completeness(d)
        certs = (s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.building_id == bid).order_by(Certificate.id).all())
        latest = {}
        for r in s.query(CalcResult).filter_by(building_id=bid).order_by(CalcResult.id):
            if r.value is not None: latest[r.indicator] = r      # newest per indicator
        hazards = s.query(ClimateIndicator).filter_by(building_id=bid).all(); assessed = sorted({h.hazard for h in hazards})
        bnd = s.query(SiteBoundary).filter_by(building_id=bid).order_by(SiteBoundary.id.desc()).first()
        apps = s.query(Application).filter_by(building_id=bid).order_by(Application.id).all()
        return {"building_id": b.code, "name": b.name, "category": b.category, "area": b.built_up_area, "stage": b.stage,
                "location": {"city": b.city, "state": b.state, "country": b.country, "lat": b.lat, "lon": b.lon, "climate_zone": b.climate_zone},
                "profile_completeness": pct, "missing_fields": missing,
                "performance": {k: {"value": v.value, "unit": v.unit, "basis": v.basis, "period": v.period} for k, v in latest.items()} or "pending",
                "climate": {"hazards_assessed": assessed, "hazards_pending": sorted(set(["flood", "heat", "cyclone", "coastal", "landslide", "water_stress", "air_quality", "biodiversity"]) - set(assessed))},
                "site_area_m2": round(bnd.area_m2, 1) if bnd else None,
                "land_cover": passport_land(s, bid),
                "open_non_conformances": s.query(NonConformance).filter(NonConformance.building_id == bid, NonConformance.status != "Verified closed").count(),
                "applications": [{"id": a.id, "status": a.status, "version_id": a.version_id} for a in apps],
                "certification_history": [{"number": c.number, "rating": c.rating, "status": eff_status(c), "valid_until": c.valid_until} for c in certs]}

    @app.get("/buildings/{bid}/passport.pdf")
    def passport_pdf(bid: int, u=Depends(user), s=Depends(db)):
        from . import passportpdf as PP
        p = passport(bid, u, s); levels = {}                     # passport() applies the same visibility rules as the JSON answer
        for r in s.query(ClimateIndicator).filter_by(building_id=bid):
            if r.hazard not in levels or LEVELS.index(r.level) > LEVELS.index(levels[r.hazard]): levels[r.hazard] = r.level
        log(s, u.email, "report.passport.pdf", f"building:{bid}"); s.commit()
        return Response(PP.build(p, levels), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="passport-{p["building_id"]}.pdf"'})

    @app.get("/buildings/{bid}/whole-life")
    def whole_life(bid: int, years: int, operational_is_annual: bool = False, u=Depends(user), s=Depends(db)):
        from . import wholelife as WL
        b = get_b(s, u, bid)
        if not WL.MIN_YEARS <= years <= WL.MAX_YEARS: raise HTTPException(422, f"years must be {WL.MIN_YEARS}..{WL.MAX_YEARS}")
        def last(ind): return s.query(CalcResult).filter(CalcResult.building_id == bid, CalcResult.indicator == ind, CalcResult.value.isnot(None)).order_by(CalcResult.id.desc()).first()
        e, o = last("embodied_carbon"), last("operational_carbon")
        out = WL.build(e.value if e else None, (e.inputs or {}).get("by_stage_tco2e") if e else None, o.value if o and operational_is_annual else None, years, b.built_up_area)
        out["operational_record_tco2e"] = o.value if o else None
        return out

    # ---- applications (WFL) ----
    class AppIn(BaseModel): building_id: int; version_id: int
    ROW_LOCK = {"key_share": True}      # PostgreSQL FOR NO KEY UPDATE: writers take turns, while rows referring to the locked one can still be added
    def get_app(s, aid, u, lock=True):
        """Load an application the caller may see: own org for applicants; only the assigned assessor/reviewer for those roles.
        A request that writes holds the row until it commits (PostgreSQL), so two requests cannot both act on the status they read."""
        a = s.get(Application, aid, with_for_update=ROW_LOCK, populate_existing=True) if lock and getattr(u, "_write", False) else s.get(Application, aid)
        if not a: raise HTTPException(404)
        if u.role in APPLICANT_SIDE: own(s, u, s.get(Building, a.building_id))
        elif u.role == "assessor" and a.assessor_id != u.id: raise HTTPException(404)
        elif u.role == "reviewer" and a.reviewer_id != u.id: raise HTTPException(404)
        return a
    @app.post("/applications")
    def mk_app(i: AppIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = s.get(Building, i.building_id, with_for_update=ROW_LOCK); v = s.get(FrameworkVersion, i.version_id)      # the lock stops two identical applications starting at once
        if not b: raise HTTPException(404, "building")
        own(s, u, b)
        if not v or not v.published: raise HTTPException(422, "framework version must be published")
        if not FW.enabled(v): raise HTTPException(422, f"this framework version is {v.lifecycle.replace('_', ' ')} and is not enabled for certification applications")
        if FW_state(v) != "in_force": raise HTTPException(422, f"this framework version is {FW_state(v).replace('_', ' ')}" + (f" (effective {v.effective_from})" if v.effective_from and FW_state(v) == "scheduled" else "") + "; use a version that is in force (see /framework-versions/available)")
        if b.category not in v.building_types: raise HTTPException(422, "framework not applicable to building category")
        refuse_second_open(s, b.id, v.id)
        a = Application(building_id=b.id, version_id=v.id, applicant_id=u.id); s.add(a); s.flush()
        for c in v.credits: s.add(new_assessment(a.id, c, b))
        log(s, u.email, "application.create", f"app:{a.id}"); s.commit(); return {"id": a.id, "status": a.status}
    class ClaimIn(BaseModel): credit_id: int; points: float; path: str | None = None
    @app.post("/applications/{aid}/claims")
    def claim(aid: int, c: ClaimIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); a = get_app(s, aid, u)
        if a.status not in ("Draft", "Clarification requested"): raise HTTPException(409, f"cannot edit in {a.status}")
        x = next((x for x in a.assessments if x.credit_id == c.credit_id), None)
        cr = s.get(Credit, c.credit_id)
        if not x: raise HTTPException(404, "credit not in application")
        if x.decision == "Not applicable": raise HTTPException(409, f"credit {cr.code} does not apply to this building: {x.comment or ''}")
        cap = cr.max_points; before = (x.claimed_points or 0, x.path)
        if cr.paths:
            if c.path is None and x.path is None: raise HTTPException(422, "choose a compliance path: " + ", ".join(p["code"] for p in cr.paths))
            pc = c.path if c.path is not None else x.path; pp = next((p for p in cr.paths if p["code"] == pc), None)
            if not pp: raise HTTPException(422, "path must be one of " + ", ".join(p["code"] for p in cr.paths))
            cap = min(cap, pp.get("max_points", cap)); x.path = pc
        elif c.path: raise HTTPException(422, "this credit has no alternative paths")
        if c.points < 0 or c.points > cap: raise HTTPException(422, f"points outside 0..{cap:g}")
        x.claimed_points = c.points
        if (c.points, x.path) != before and x.decision != "Pending": x.decision, x.awarded_points, x.comment = "Pending", None, None      # a decision covers the claim it was made on
        elif x.decision in ("Rejected", "Ineligible"): x.decision = "Pending"
        log(s, u.email, "claim", f"app:{aid}", c.model_dump()); s.commit(); return {"ok": True}
    def stamp(v, r):
        """Every stored score records the methodology it was calculated under, so it can be reproduced."""
        r["methodology"] = {"framework_version_id": v.id, "framework_version": v.version, "lifecycle": v.lifecycle, "rules": v.rules, "levels": v.levels, "engine": "scoring-2", "calculated_at": now().isoformat()}; return r
    @app.get("/applications/{aid}/score")
    def indicative(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); v = s.get(FrameworkVersion, a.version_id)
        r = score(v.credits, a.assessments, v.levels, final=False, rules=v.rules)
        stamp(v, r); s.add(ScoreVersion(application_id=aid, result=r, indicative=True)); s.commit(); return r

    # ---- assessment report and evidence gaps ----
    from . import appreports as AR
    def report_data(s, u, aid):
        a = get_app(s, aid, u); return AR.build(s, a)
    @app.get("/applications/{aid}/evidence-gaps")
    def evidence_gaps(aid: int, u=Depends(user), s=Depends(db)): return AR.gaps_only(report_data(s, u, aid))
    @app.get("/applications/{aid}/assessment-report")
    def assessment_report(aid: int, u=Depends(user), s=Depends(db)): return report_data(s, u, aid)
    @app.get("/applications/{aid}/assessment-report.pdf")
    def assessment_report_pdf(aid: int, u=Depends(user), s=Depends(db)):
        d = report_data(s, u, aid); log(s, u.email, "report.assessment.pdf", f"app:{aid}"); s.commit()
        return Response(AR.to_pdf(d), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="assessment-report-{aid}.pdf"'})
    @app.get("/applications/{aid}/assessment-report.xlsx")
    def assessment_report_xlsx(aid: int, u=Depends(user), s=Depends(db)):
        d = report_data(s, u, aid); log(s, u.email, "report.assessment.xlsx", f"app:{aid}"); s.commit()
        return Response(AR.to_xlsx(d), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="assessment-report-{aid}.xlsx"'})
    # ---- evidence (EVD) ----
    FOLDERS = ("Registration", "Site", "Architecture", "Energy", "Water", "Materials", "Waste", "Indoor Environment", "Climate", "Construction", "Certification", "Other")
    class EvIn(BaseModel):
        title: str; filename: str; content_base64: str; credit_ids: list[int]; basis: str = "design_estimate"
        evidence_id: int | None = None; reason: str = "initial"; folder: str = "Other"; expires_on: str | None = None
    def ev_status_now(e, today=None):
        today = (today or dt.date.today()).isoformat()
        return "Expired" if e.expires_on and today > e.expires_on and e.status != "Superseded" else e.status
    @app.post("/applications/{aid}/evidence")
    def upload(aid: int, e: EvIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "contractor"); a = get_app(s, aid, u); own(s, u, s.get(Building, a.building_id))
        if a.status not in ("Draft", "Clarification requested"): raise HTTPException(409, f"cannot upload evidence while application is {a.status}")
        if e.folder not in FOLDERS: raise HTTPException(422, f"folder must be one of {FOLDERS}")
        if u.role == "contractor" and e.folder not in CONTRACTOR_FOLDERS: raise HTTPException(403, f"contractors may upload to: {', '.join(CONTRACTOR_FOLDERS)}")
        if e.expires_on:
            try: dt.date.fromisoformat(e.expires_on)
            except ValueError: raise HTTPException(422, "expires_on must be YYYY-MM-DD")
        valid_credits = {c.id for c in s.get(FrameworkVersion, a.version_id).credits}
        if not e.credit_ids or any(i not in valid_credits for i in e.credit_ids): raise HTTPException(422, "credit_ids must be credits of this application's framework version")
        from . import storage as ST
        try: data = ST.decode(e.content_base64); mime = ST.sniff(data); h = put_file(s, u, data)
        except ST.StorageError as ex: raise HTTPException(422, str(ex))
        dupe = s.query(EvidenceVersion).join(Evidence).filter(Evidence.application_id == aid, EvidenceVersion.sha256 == h).first()
        if dupe: raise HTTPException(409, "duplicate file (same content) already uploaded")
        if e.evidence_id:
            ev = s.get(Evidence, e.evidence_id)
            if not ev or ev.application_id != aid: raise HTTPException(404)
            if u.role == "contractor" and ev.folder not in CONTRACTOR_FOLDERS: raise HTTPException(403, f"contractors may replace files only in: {', '.join(CONTRACTOR_FOLDERS)}")
            ev.status = "Pending verification"; ev.credit_ids = e.credit_ids
            if e.expires_on is not None: ev.expires_on = e.expires_on
        else:
            ev = Evidence(application_id=aid, title=e.title, basis=e.basis, credit_ids=e.credit_ids, folder=e.folder, expires_on=e.expires_on); s.add(ev); s.flush()
        s.add(EvidenceVersion(evidence_id=ev.id, sha256=h, filename=e.filename[:200], reason=e.reason, uploaded_by=u.id, mime=mime, size=len(data)))
        log(s, u.email, "evidence.upload", f"evidence:{ev.id}", {"sha256": h, "mime": mime, "size": len(data)}); s.flush(); s.refresh(ev); s.commit()
        return {"evidence_id": ev.id, "versions": len(ev.versions), "sha256": h, "mime": mime, "size": len(data), "folder": ev.folder}
    CONTRACTOR_FOLDERS = ("Site", "Materials", "Waste", "Construction")
    @app.get("/evidence/{eid}/file")
    def ev_file(eid: int, version: int | None = None, u=Depends(user), s=Depends(db)):
        from . import storage as ST
        ev = s.get(Evidence, eid)
        if not ev: raise HTTPException(404)
        a = get_app(s, ev.application_id, u); own(s, u, s.get(Building, a.building_id))
        vv = next((x for x in ev.versions if x.id == version), None) if version else (ev.versions[-1] if ev.versions else None)
        if not vv or not vv.mime: raise HTTPException(404, "no stored file for this evidence version")
        try: data = get_file(s, vv.sha256)
        except ST.StorageError: raise HTTPException(404, "file missing")
        return Response(data, media_type=vv.mime, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})
    @app.post("/evidence/{eid}/extractions")
    def ev_extraction_run(eid: int, version: int | None = None, u=Depends(user), s=Depends(db)):
        """Read the stored file and keep the result as a record (engine, status, text, candidates). Suggested credits stay 'proposed' until a person decides; no points are ever awarded here."""
        from . import storage as ST, extract as EX
        need(u, "owner", "consultant", "assessor", "reviewer", "admin")
        ev = s.get(Evidence, eid)
        if not ev: raise HTTPException(404)
        a = get_app(s, ev.application_id, u, lock=False); own(s, u, s.get(Building, a.building_id))
        vv = next((x for x in ev.versions if x.id == version), None) if version else (ev.versions[-1] if ev.versions else None)
        if not vv or not vv.mime: raise HTTPException(404, "no stored file for this evidence version")
        x = Extraction(evidence_id=eid, version_id=vv.id, sha256=vv.sha256, engine="text-layer", created_by=u.email)
        try:
            r = EX.summarise(get_file(s, vv.sha256), vv.mime, vv.filename)
            x.words, x.text, x.figures, x.expiry_candidates = r["words"], r["text"][:200000], r["figures"], r["expiry_candidates"]
            x.status = "needs_ocr" if r["scanned_hint"] or r["words"] == 0 else "extracted"
            if x.status == "needs_ocr": x.error = "no text layer found; OCR is not available in this deployment"
            v = s.get(FrameworkVersion, a.version_id); na = {y.credit_id for y in a.assessments if y.decision == "Not applicable"}
            x.suggestions = [{"credit_id": next(c.id for c in v.credits if c.code == g["credit"]), "code": g["credit"], "name": g["name"], "score": g["score"], "matched": g["matched"], "status": "proposed", "decided_by": None}
                             for g in AI.suggest_credits(ev.title + " " + (x.text or "")[:4000], vv.filename or "", [c for c in v.credits if c.id not in na])] if x.status == "extracted" else []
        except (EX.ExtractError, ST.StorageError) as e:
            x.status, x.error, x.suggestions = "failed", str(e)[:500], []
        s.add(x); log(s, u.email, "evidence.extraction", f"evidence:{eid}", {"status": x.status}); s.commit(); return extraction_out(x)
    def extraction_out(x, full=False):
        d = {"id": x.id, "evidence_id": x.evidence_id, "version_id": x.version_id, "sha256": x.sha256, "engine": x.engine, "status": x.status, "words": x.words, "figures": x.figures, "expiry_candidates": x.expiry_candidates,
             "suggestions": x.suggestions, "error": x.error, "created_by": x.created_by, "created": x.created.isoformat() if x.created else None, "confidence": None, "page_references": None,
             "note": "Rule-based text-layer reading. Confidence and page references are not computed. Suggestions are candidates for a person to accept or reject."}
        if full: d["text"] = x.text
        return d
    @app.get("/evidence/{eid}/extractions")
    def ev_extraction_list(eid: int, u=Depends(user), s=Depends(db)):
        ev = s.get(Evidence, eid)
        if not ev: raise HTTPException(404)
        a = get_app(s, ev.application_id, u); own(s, u, s.get(Building, a.building_id))
        return [extraction_out(x) for x in s.query(Extraction).filter_by(evidence_id=eid).order_by(Extraction.id.desc())]
    class SugDecision(BaseModel): decision: str
    @app.post("/extractions/{xid}/suggestions/{cid}")
    def ev_extraction_decide(xid: int, cid: int, i: SugDecision, u=Depends(user), s=Depends(db)):
        """A person accepts (maps the evidence to the credit) or rejects a suggestion."""
        need(u, "owner", "consultant", "assessor", "admin")
        if i.decision not in ("accept", "reject"): raise HTTPException(422, "decision must be accept or reject")
        x = s.get(Extraction, xid)
        if not x: raise HTTPException(404)
        ev = s.get(Evidence, x.evidence_id); a = get_app(s, ev.application_id, u); own(s, u, s.get(Building, a.building_id)); s.refresh(ev); s.refresh(x)
        sug = [dict(g) for g in x.suggestions or []]; g = next((g for g in sug if g["credit_id"] == cid), None)
        if not g: raise HTTPException(404, "no such suggestion")
        if i.decision == "accept":      # changing what the file supports follows the same rules as uploading or verifying it
            if u.role == "assessor": mine(u, a); declared(s, a, u)
            editable = {"assessor": ("Under review",), "admin": ("Draft", "Clarification requested", "Under review")}.get(u.role, ("Draft", "Clarification requested"))
            if a.status not in editable: raise HTTPException(409, f"evidence cannot be re-mapped while the application is {a.status}")
            if cid not in {c.id for c in s.get(FrameworkVersion, a.version_id).credits}: raise HTTPException(409, "that credit is not part of this application's framework version")
            if cid not in (ev.credit_ids or []):
                ev.credit_ids = list(ev.credit_ids or []) + [cid]
                if u.role != "assessor" and ev.status != "Uploaded": ev.status = "Pending verification"
        g["status"] = "accepted" if i.decision == "accept" else "rejected"; g["decided_by"] = u.email; x.suggestions = sug
        log(s, u.email, "evidence.suggestion." + i.decision, f"evidence:{ev.id}", {"credit_id": cid}); s.commit(); return extraction_out(x)
    @app.post("/evidence/{eid}/extract")
    def ev_extract(eid: int, version: int | None = None, u=Depends(user), s=Depends(db)):
        """Read the stored file and offer candidate figures, expiry dates and matching credits. Nothing is recorded: a person confirms."""
        from . import storage as ST, extract as EX
        ev = s.get(Evidence, eid)
        if not ev: raise HTTPException(404)
        a = get_app(s, ev.application_id, u, lock=False); own(s, u, s.get(Building, a.building_id))
        vv = next((x for x in ev.versions if x.id == version), None) if version else (ev.versions[-1] if ev.versions else None)
        if not vv or not vv.mime: raise HTTPException(404, "no stored file for this evidence version")
        try: data = get_file(s, vv.sha256)
        except ST.StorageError: raise HTTPException(404, "file missing")
        try: r = EX.summarise(data, vv.mime, vv.filename)
        except EX.ExtractError as e: raise HTTPException(422, str(e))
        v = s.get(FrameworkVersion, a.version_id); na = {x.credit_id for x in a.assessments if x.decision == "Not applicable"}
        sug = AI.suggest_credits(ev.title + " " + r["text"][:4000], vv.filename or "", [c for c in v.credits if c.id not in na])
        return {"words": r["words"], "excerpt": r["text"][:600], "figures": r["figures"], "expiry_candidates": r["expiry_candidates"], "suggested_credits": sug,
                "scanned_hint": r["scanned_hint"], "note": "Rule-based reading of the file text. Scanned images need OCR, which is not available. Figures are candidates for you to confirm; nothing was recorded."}
    @app.get("/applications/{aid}/evidence-checks")
    def ev_checks(aid: int, u=Depends(user), s=Depends(db)):
        """Consistency checks over every evidence item: unreadable or corrupt files, another building's code in the text, expired or inconsistent dates, missing metadata, credits with no evidence. Findings are advisory; a person decides."""
        import re
        from . import storage as ST, extract as EX
        a = get_app(s, aid, u); b = s.get(Building, a.building_id); own(s, u, b); today = dt.date.today().isoformat()
        codes = {x.code for x in s.query(Building).filter(Building.id != b.id) if x.code}
        v = s.get(FrameworkVersion, a.version_id); cred_by_id = {c.id: c for c in v.credits}; items = []; covered = set()
        for ev in s.query(Evidence).filter_by(application_id=aid).order_by(Evidence.id):
            f = []; vv = ev.versions[-1] if ev.versions else None
            for cid in ev.credit_ids or []: covered.add(cid)
            if ev_status_now(ev) == "Expired": f.append({"check": "expired", "level": "error", "message": f"expired on {ev.expires_on}"})
            if not ev.credit_ids: f.append({"check": "no_credit", "level": "warning", "message": "not mapped to any credit"})
            if not vv: f.append({"check": "no_file", "level": "error", "message": "no file has been uploaded"})
            else:
                if not (vv.filename and vv.mime): f.append({"check": "metadata", "level": "warning", "message": "file name or type is missing"})
                try:
                    data = get_file(s, vv.sha256)
                    import hashlib
                    if hashlib.sha256(data).hexdigest() != vv.sha256: f.append({"check": "corrupt", "level": "error", "message": "stored file does not match its recorded hash"})
                    else:
                        try:
                            text = EX.text_of(data, vv.mime, vv.filename)
                            if not text.strip(): f.append({"check": "no_text", "level": "info", "message": "no readable text (a scan or image; OCR is not available)"})
                            else:
                                if b.code and b.code not in text and (found := [c for c in codes if c in text]): f.append({"check": "building_mismatch", "level": "error", "message": f"the text names another building ({found[0]}) and not {b.code}"})
                                ds = EX.dates(text)
                                if ev.expires_on and ds and max(str(x) for x in ds) > ev.expires_on: f.append({"check": "date_inconsistent", "level": "warning", "message": "the file mentions a date after the recorded expiry"})
                                sug = {x["credit"] for x in AI.suggest_credits(ev.title + " " + text[:4000], vv.filename or "", list(cred_by_id.values()))} if ev.credit_ids else set()
                                mapped = {cred_by_id[i].code for i in ev.credit_ids if i in cred_by_id}
                                if sug and mapped and not (sug & mapped): f.append({"check": "wrong_credit", "level": "warning", "message": f"the content looks more related to {sorted(sug)[:3]} than to {sorted(mapped)[:3]}"})
                        except EX.ExtractError as e: f.append({"check": "unreadable", "level": "error", "message": str(e)})
                except ST.StorageError: f.append({"check": "missing_file", "level": "error", "message": "the stored file is missing"})
            items.append({"evidence_id": ev.id, "title": ev.title, "status": ev_status_now(ev), "findings": f})
        scored = [c for c in v.credits if not c.mandatory or True]; na = {x.credit_id for x in a.assessments if x.decision == "Not applicable"}
        gaps = [c.code for c in scored if c.id not in covered and c.id not in na and any(x.credit_id == c.id and (x.claimed_points or 0) > 0 or (c.mandatory and x.credit_id == c.id) for x in a.assessments)]
        errs = sum(1 for i in items for x in i["findings"] if x["level"] == "error")
        return {"items": items, "credits_claimed_without_evidence": gaps, "summary": {"evidence": len(items), "with_errors": sum(1 for i in items if any(x["level"] == "error" for x in i["findings"])), "errors": errs,
                "credits_without_evidence": len(gaps)}, "note": "Advisory checks; OCR is not available, so scanned files cannot be compared."}
    @app.post("/evidence/{eid}/status")
    def ev_status(eid: int, status: str, u=Depends(user), s=Depends(db)):
        need(u, "assessor")
        if status not in ("Accepted", "Rejected", "Clarification required"): raise HTTPException(422)
        ev = s.get(Evidence, eid)
        if not ev: raise HTTPException(404)
        a = get_app(s, ev.application_id, u); mine(u, a); declared(s, a, u)          # the same checks a credit decision makes
        if a.status != "Under review": raise HTTPException(409, f"evidence can only be verified while the application is under review (now {a.status})")
        if status == "Accepted" and ev_status_now(ev) == "Expired": raise HTTPException(409, "evidence has expired; upload a current version first")
        ev.status = status; log(s, u.email, "evidence.status", f"evidence:{eid}", {"status": status}); s.commit()
        return {"status": status}

    # ---- submit / review ----
    def gaps(s, a):
        v = s.get(FrameworkVersion, a.version_id); out = []
        for c in v.credits:
            x = next(x for x in a.assessments if x.credit_id == c.id)
            if x.decision == "Not applicable": continue
            if x.claimed_points > 0 or c.mandatory:
                evs = s.query(Evidence).filter_by(application_id=a.id).all()
                if not any(c.id in (e.credit_ids or []) for e in evs): out.append(f"{c.code}: no evidence mapped")
        return out
    TERMINAL_APP = ("Certificate issued", "Rejected", "Withdrawn")
    def same_scheme(s, building_id, version_id):
        """Every application for this building under the framework (any version of it) that version_id belongs to."""
        fw = s.get(FrameworkVersion, version_id).framework_id
        return s.query(Application).join(FrameworkVersion, FrameworkVersion.id == Application.version_id).filter(Application.building_id == building_id, FrameworkVersion.framework_id == fw).order_by(Application.id).all()
    def refuse_second_open(s, building_id, version_id):
        o = next((o for o in same_scheme(s, building_id, version_id) if o.status not in TERMINAL_APP), None)
        if o: raise HTTPException(409, f"application #{o.id} for this building and framework is still open ({o.status}); finish or withdraw it first")
    def successor(s, a):
        """Another application that took this one's place: one still open, or one started later and certified."""
        return next((o for o in same_scheme(s, a.building_id, a.version_id) if o.id != a.id and (o.status not in TERMINAL_APP or (o.status == "Certificate issued" and o.id > a.id))), None)
    def move_app(s, a, to, reason, u):
        s.add(AppStatusHistory(application_id=a.id, from_status=a.status, to_status=to, reason=reason, by=u.email)); a.status = to
    def audience(s, b):
        """Who hears about a building: the owning organisation's owners/consultants plus its project-team members from any organisation."""
        users = list(org_users(s, b.org_id)); have = {x.id for x in users}
        def team(): return [x.user_id for x in s.query(ProjectMember).filter_by(building_id=b.id)]
        for uid in as_system(s, team):
            if uid not in have:
                m = as_system(s, lambda: s.get(User, uid))
                if m and m.is_active: users.append(m); have.add(uid)
        return users
    def org_users(s, org_id, roles=("owner", "consultant")): return s.query(User).filter(User.org_id == org_id, User.role.in_(roles)).all()
    class ReasonIn(BaseModel): reason: str
    def need_reason(r):
        if not r.reason or len(r.reason.strip()) < 5: raise HTTPException(422, "a reason of at least 5 characters is required")
        return r.reason.strip()
    @app.post("/applications/{aid}/reject")
    def reject(aid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "authority"); a = get_app(s, aid, u); no_stake(s, u, a); reason = need_reason(r)
        if a.status != "Ready for approval": raise HTTPException(409, f"only applications ready for approval can be rejected (now {a.status})")
        b = s.get(Building, a.building_id); move_app(s, a, "Rejected", reason, u)
        for usr in audience(s, b): notify(s, usr.id, "application_rejected", f"Application #{aid} for {b.name} was rejected: {reason}", f"app:{aid}", f"reject:{aid}:{usr.id}")
        log(s, u.email, "application.reject", f"app:{aid}", {"reason": reason}); s.commit(); return {"status": a.status}
    @app.post("/applications/{aid}/return")
    def return_to_assessment(aid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        """The authority sends an application back to the assessor, for example when evidence lapsed while it waited for approval."""
        need(u, "authority"); a = get_app(s, aid, u); no_stake(s, u, a); reason = need_reason(r)
        if a.status != "Ready for approval": raise HTTPException(409, f"only applications ready for approval can be returned (now {a.status})")
        move_app(s, a, "Under review", f"returned by the authority: {reason}", u)
        if a.assessor_id: notify(s, a.assessor_id, "approval_returned", f"The authority returned application #{aid} to you: {reason}", f"app:{aid}", f"apret:{aid}:{s.query(AppStatusHistory).filter_by(application_id=aid).count()}")
        log(s, u.email, "application.return", f"app:{aid}", {"reason": reason}); s.commit(); return {"status": a.status}
    @app.post("/applications/{aid}/withdraw")
    def withdraw(aid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); a = get_app(s, aid, u); b = s.get(Building, a.building_id); own(s, u, b); reason = need_reason(r)
        if a.status in TERMINAL_APP: raise HTTPException(409, f"application is already {a.status}")
        for x in s.query(Appeal).filter_by(application_id=aid, status="Open"):
            x.status, x.decided_by, x.decided_at, x.decision_note = "Withdrawn", u.email, now(), f"application withdrawn: {reason}"
        move_app(s, a, "Withdrawn", reason, u)
        if a.assessor_id: notify(s, a.assessor_id, "application_withdrawn", f"Application #{aid} was withdrawn by the applicant: {reason}", f"app:{aid}", f"withdraw:{aid}")
        log(s, u.email, "application.withdraw", f"app:{aid}", {"reason": reason}); s.commit(); return {"status": a.status}
    @app.get("/applications/{aid}/history")
    def app_history(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); own(s, u, s.get(Building, a.building_id))
        return [{"from": h.from_status, "to": h.to_status, "reason": h.reason, "by": h.by, "at": str(h.at)} for h in s.query(AppStatusHistory).filter_by(application_id=aid).order_by(AppStatusHistory.id)]
    @app.post("/applications/{aid}/submit")
    def submit(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); a = get_app(s, aid, u)
        if a.status == "Clarification requested": raise HTTPException(409, "answer the open observations and use resubmit, not submit (POST /applications/{id}/resubmit)")
        if a.status != "Draft": raise HTTPException(409, a.status)
        v = s.get(FrameworkVersion, a.version_id); b = s.get(Building, a.building_id, with_for_update=ROW_LOCK, populate_existing=True)
        if not usable(v): raise HTTPException(422, f"this framework version is {v.lifecycle.replace('_', ' ')}; applications cannot be submitted under it")
        if b.category not in v.building_types: raise HTTPException(422, "framework not applicable to building category")
        refresh_applicability(s, a, b)
        g = gaps(s, a)
        if g: s.commit(); raise HTTPException(422, {"gaps": g})      # keep the refreshed applicability so the draft shows what is now asked for
        move_app(s, a, "Submitted", "submitted", u); log(s, u.email, "application.submit", f"app:{aid}")
        inv = raise_invoice(s, a, b); s.commit(); return {"status": a.status, "invoice": inv.number if inv else None}
    def usable(v):
        """Work started under a version may finish after a newer edition supersedes it, but not once it is suspended or no longer validated."""
        return v.lifecycle in ("validated", "superseded")
    @app.post("/applications/{aid}/assign")
    def assign(aid: int, assessor_email: str, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority"); a = get_app(s, aid, u)
        if a.status not in ("Submitted", "Under review", "Clarification requested"): raise HTTPException(409, f"cannot assign an assessor while application is {a.status}")
        fee_gate(s, a)
        asr = s.query(User).filter_by(email=assessor_email, role="assessor").first()
        if not asr: raise HTTPException(404, "assessor")
        if asr.org_id in interested_orgs(s, a): raise HTTPException(409, "conflict of interest: the assessor belongs to the applicant's, the building owner's or a project team member's organisation")
        if s.query(CoiDeclaration).filter_by(application_id=aid, user_id=asr.id, conflict=True).first(): raise HTTPException(409, "this assessor declared a conflict of interest on this application")
        if s.query(Appeal).filter_by(application_id=aid, original_assessor_id=asr.id, status="Reassessment granted").first(): raise HTTPException(409, "the original assessor cannot reassess after a successful appeal")
        a.assessor_id = asr.id
        if a.status == "Submitted": move_app(s, a, "Under review", "assigned", u)
        log(s, u.email, "application.assign", f"app:{aid}"); notify(s, asr.id, "assigned", f"Application #{aid} has been assigned to you.", f"app:{aid}", f"assign:{aid}:{asr.id}"); s.commit(); return {"ok": True}
    def interested_orgs(s, a):
        """Organisations with a stake in an application: the applicant's, the building owner's and those of the project team."""
        def look():
            b = s.get(Building, a.building_id); applicant = s.get(User, a.applicant_id)
            team = s.query(User.org_id).join(ProjectMember, ProjectMember.user_id == User.id).filter(ProjectMember.building_id == a.building_id)
            return ({b.org_id, applicant.org_id if applicant else None} | {o for (o,) in team}) - {None}
        return as_system(s, look)
    def no_stake(s, u, a):
        """Nobody decides an application or its certificate when their own organisation has a stake in it."""
        if u.org_id in interested_orgs(s, a): raise HTTPException(409, "conflict of interest: your organisation is the applicant, the building owner or on the project team")
    def reset_assessment(s, a):
        """Set aside the credit decisions and evidence verdicts of an assessment that no longer stands. Not-applicable credits stay so."""
        for x in a.assessments:
            if x.decision != "Not applicable": x.decision, x.awarded_points, x.comment = "Pending", None, None
        for e in s.query(Evidence).filter_by(application_id=a.id):
            if e.status in ("Accepted", "Rejected", "Clarification required"): e.status = "Pending verification"
    def mine(u, a):
        if a.assessor_id != u.id: raise HTTPException(403, "not the assigned assessor")
    def as_system(s, fn):
        """Run a lookup as the system: applicants cannot see other organisations' users under row-level security. The caller's context is restored."""
        prev = dict(s.info.get("ctx") or {}); set_ctx(s, "system")
        try: return fn()
        finally: set_ctx(s, prev.get("role") or "", prev.get("org_id"), prev.get("uid"))
    def authorities(s): return as_system(s, lambda: [x.id for x in s.query(User).filter_by(role="authority")])
    def declared(s, a, u):
        """Assessment work needs a recorded 'no conflict of interest' declaration (switch off with REQUIRE_COI_DECLARATION=0)."""
        if env("REQUIRE_COI_DECLARATION", "1") == "0": return
        d = s.query(CoiDeclaration).filter_by(application_id=a.id, user_id=u.id).first()
        if not d or d.conflict: raise HTTPException(409, "declare that you have no conflict of interest first: POST /applications/{id}/conflict-declaration")
    class CoiIn(BaseModel): conflict: bool; note: str = ""
    @app.post("/applications/{aid}/conflict-declaration")
    def coi(aid: int, i: CoiIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); a = get_app(s, aid, u); mine(u, a)
        if a.status not in ("Under review", "Clarification requested"): raise HTTPException(409, f"cannot declare while application is {a.status}")
        if i.conflict and len(i.note.strip()) < 10: raise HTTPException(422, "describe the conflict (at least 10 characters)")
        d = s.query(CoiDeclaration).filter_by(application_id=aid, user_id=u.id).first()
        if d and not d.conflict and not i.conflict: return {"declared": "no conflict", "already": True}
        d = d or CoiDeclaration(application_id=aid, user_id=u.id); d.conflict, d.note, d.at = i.conflict, i.note.strip() or None, now(); s.add(d)
        if i.conflict:      # step aside: back to the authority for reassignment, and nothing this assessor decided stands
            a.assessor_id = None; reset_assessment(s, a)
            if a.status != "Submitted": move_app(s, a, "Submitted", f"assessor declared a conflict of interest: {i.note.strip()}", u)
            for x in authorities(s): notify(s, x, "assessor_conflict", f"Assessor {u.email} declared a conflict of interest on application #{aid}; it needs a new assessor.", f"app:{aid}", f"coi:{aid}:{u.id}:{x}")
        log(s, u.email, "coi.declare", f"app:{aid}", {"conflict": i.conflict, "note": i.note}); s.commit()
        return {"declared": "conflict, application returned to the authority" if i.conflict else "no conflict"}
    class DecIn(BaseModel): credit_id: int; decision: str; awarded_points: float = 0; comment: str = ""
    @app.post("/applications/{aid}/decisions")
    def decide(aid: int, d: DecIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); a = get_app(s, aid, u); mine(u, a); declared(s, a, u)
        if a.status != "Under review": raise HTTPException(409, a.status)
        if d.decision not in ("Accepted", "Rejected", "Ineligible"): raise HTTPException(422)
        x = next((x for x in a.assessments if x.credit_id == d.credit_id), None); cr = s.get(Credit, d.credit_id)
        if not x: raise HTTPException(404)
        if x.decision == "Not applicable": raise HTTPException(409, "this credit does not apply to the building; it cannot be decided or awarded points")
        if d.awarded_points < 0 or d.awarded_points > cap_for(cr, x): raise HTTPException(422, f"awarded points outside 0..{cap_for(cr, x):g}")
        adjusted = d.decision == "Accepted" and not cr.mandatory and d.awarded_points < (x.claimed_points or 0)
        if (d.decision != "Accepted" or adjusted) and not (d.comment or "").strip(): raise HTTPException(422, "a reason is required when rejecting a credit or awarding fewer points than claimed")
        x.decision, x.awarded_points, x.comment = d.decision, d.awarded_points, d.comment
        log(s, u.email, "decision", f"app:{aid}", d.model_dump()); s.commit(); return {"ok": True}
    class ObsIn(BaseModel): issue: str; credit_id: int | None = None; due: str | None = None
    def obs_ctx(s, u, oid):
        o = s.get(Observation, oid)
        if not o: raise HTTPException(404)
        a = get_app(s, o.application_id, u)
        s.refresh(o)      # read again under the application lock: another request may have moved it on
        return o, a
    def obs_parties(s, a):
        b = s.get(Building, a.building_id)
        return [x.id for x in org_users(s, b.org_id)], [i for i in (a.assessor_id, a.reviewer_id) if i]
    def obs_add(s, o, u, body, kind="message"):
        s.add(ObservationMessage(observation_id=o.id, author=u.email, author_role=u.role, body=body, kind=kind))
    @app.post("/applications/{aid}/observations")
    def obs(aid: int, o: ObsIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); a = get_app(s, aid, u); mine(u, a); declared(s, a, u)
        if a.status != "Under review": raise HTTPException(409, f"observations can only be raised while under review (now {a.status})")
        if not o.issue.strip(): raise HTTPException(422, "issue text is required")
        if o.due:
            try: dt.date.fromisoformat(o.due)
            except ValueError: raise HTTPException(422, "due must be YYYY-MM-DD")
        if o.credit_id is not None and o.credit_id not in {x.credit_id for x in a.assessments}: raise HTTPException(422, "credit_id is not a credit of this application")
        x = Observation(application_id=aid, issue=o.issue, credit_id=o.credit_id, due=o.due, opened_by=u.email); s.add(x); s.flush()
        obs_add(s, x, u, o.issue, "opened")
        move_app(s, a, "Clarification requested", "observation raised", u)
        applicants, _ = obs_parties(s, a)
        for uid in applicants: notify(s, uid, "observation_opened", f"OBS-{x.id:05d} on application #{aid}: {o.issue}", f"obs:{x.id}", f"obsopen:{x.id}:{uid}")
        log(s, u.email, "observation.open", f"obs:{x.id}"); s.commit(); return {"id": x.id, "code": f"OBS-{x.id:05d}"}
    class MsgIn(BaseModel): body: str
    @app.post("/observations/{oid}/messages")
    def obs_msg(oid: int, m: MsgIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "assessor", "reviewer"); o, a = obs_ctx(s, u, oid)
        if a.status in TERMINAL_APP: raise HTTPException(409, f"application is {a.status}")
        if o.status == "Closed": raise HTTPException(409, "observation is closed; the assessor must reopen it")
        if not m.body.strip(): raise HTTPException(422, "message is empty")
        obs_add(s, o, u, m.body.strip()); applicants, staff = obs_parties(s, a)
        if u.role in APPLICANT_SIDE:
            if o.status in ("Open", "Reopened"): o.status, o.response = "Responded", m.body.strip()
            for uid in staff: notify(s, uid, "observation_reply", f"New reply on OBS-{o.id:05d} (application #{a.id}).", f"obs:{o.id}", f"obsmsg:{o.id}:{uid}:{len(o_msgs(s, o))}")
        else:
            for uid in applicants: notify(s, uid, "observation_message", f"New message from the assessor on OBS-{o.id:05d}.", f"obs:{o.id}", f"obsmsg:{o.id}:{uid}:{len(o_msgs(s, o))}")
        log(s, u.email, "observation.message", f"obs:{oid}"); s.commit(); return {"status": o.status}
    def o_msgs(s, o): return s.query(ObservationMessage).filter_by(observation_id=o.id).order_by(ObservationMessage.id).all()
    @app.post("/observations/{oid}/respond")   # kept for compatibility: same as posting a message
    def respond(oid: int, response: str, u=Depends(user), s=Depends(db)): return obs_msg(oid, MsgIn(body=response), u, s)
    @app.get("/observations/{oid}")
    def obs_get(oid: int, u=Depends(user), s=Depends(db)):
        o, a = obs_ctx(s, u, oid)
        return {"id": o.id, "code": f"OBS-{o.id:05d}", "application_id": a.id, "credit_id": o.credit_id, "status": o.status, "due": o.due, "opened_by": o.opened_by,
                "thread": [{"author": m.author, "role": m.author_role, "kind": m.kind, "body": m.body, "at": str(m.at)} for m in o_msgs(s, o)]}
    @app.get("/applications/{aid}/observations")
    def obs_list(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u)
        return [{"id": o.id, "code": f"OBS-{o.id:05d}", "issue": o.issue, "status": o.status, "due": o.due, "credit_id": o.credit_id,
                 "overdue": bool(o.due and o.status in ("Open", "Reopened") and dt.date.today().isoformat() > o.due)} for o in s.query(Observation).filter_by(application_id=aid).order_by(Observation.id)]
    @app.post("/observations/{oid}/close")
    def close(oid: int, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); o, a = obs_ctx(s, u, oid); mine(u, a)
        if o.status != "Responded": raise HTTPException(409, "needs a response first")
        o.status = "Closed"; obs_add(s, o, u, "Observation closed", "closed")
        applicants, _ = obs_parties(s, a)
        for uid in applicants: notify(s, uid, "observation_closed", f"OBS-{o.id:05d} was closed.", f"obs:{o.id}", f"obsclose:{o.id}:{uid}:{len(o_msgs(s, o))}")
        log(s, u.email, "observation.close", f"obs:{oid}"); s.commit(); return {"status": "Closed"}
    @app.post("/observations/{oid}/reopen")
    def reopen(oid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); o, a = obs_ctx(s, u, oid); mine(u, a); reason = need_reason(r)
        if o.status not in ("Closed", "Responded"): raise HTTPException(409, f"cannot reopen an observation that is {o.status}")
        if a.status not in ("Under review", "Clarification requested", "Technical review"): raise HTTPException(409, f"application is {a.status}")
        o.status = "Reopened"; obs_add(s, o, u, reason, "reopened")
        if a.status != "Clarification requested": move_app(s, a, "Clarification requested", "observation reopened", u)      # also pulls it back out of technical review
        applicants, _ = obs_parties(s, a)
        for uid in applicants: notify(s, uid, "observation_reopened", f"OBS-{o.id:05d} was reopened: {reason}", f"obs:{o.id}", f"obsreopen:{o.id}:{uid}:{len(o_msgs(s, o))}")
        log(s, u.email, "observation.reopen", f"obs:{oid}"); s.commit(); return {"status": o.status}

    # ---- technical reviewer ----
    @app.post("/applications/{aid}/assign-reviewer")
    def assign_reviewer(aid: int, reviewer_email: str, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority"); a = get_app(s, aid, u)
        if a.status in TERMINAL_APP + ("Ready for approval", "Appealed"): raise HTTPException(409, f"application is {a.status}")      # the review is over: keep the record of who did it
        rv = s.query(User).filter_by(email=reviewer_email, role="reviewer").first()
        if not rv: raise HTTPException(404, "reviewer")
        if rv.org_id in interested_orgs(s, a): raise HTTPException(409, "conflict of interest: the reviewer belongs to the applicant's, the building owner's or a project team member's organisation")
        if rv.id == a.assessor_id: raise HTTPException(409, "separation of duties: reviewer must differ from the assessor")
        a.reviewer_id = rv.id; log(s, u.email, "application.assign_reviewer", f"app:{aid}", {"reviewer": rv.email}); s.commit(); return {"ok": True}
    def my_review(u, a):
        if a.reviewer_id != u.id: raise HTTPException(403, "not the assigned reviewer")
        if a.status != "Technical review": raise HTTPException(409, f"application is {a.status}, not in technical review")
    @app.post("/applications/{aid}/review/recommend")
    def review_ok(aid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "reviewer"); a = get_app(s, aid, u); my_review(u, a); note = need_reason(r)
        if s.query(Observation).filter(Observation.application_id == aid, Observation.status != "Closed").count(): raise HTTPException(409, "there are unresolved observations; return the application to the assessor")
        move_app(s, a, "Ready for approval", f"technical review passed: {note}", u)
        for au_ in s.query(User).filter_by(role="authority"): notify(s, au_.id, "ready_for_approval", f"Application #{aid} passed technical review and awaits approval.", f"app:{aid}", f"ready:{aid}:{au_.id}")
        log(s, u.email, "review.recommend", f"app:{aid}", {"note": note}); s.commit(); return {"status": a.status}
    @app.post("/applications/{aid}/review/return")
    def review_return(aid: int, r: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "reviewer"); a = get_app(s, aid, u); my_review(u, a); note = need_reason(r)
        move_app(s, a, "Under review", f"returned by technical reviewer: {note}", u)
        notify(s, a.assessor_id, "review_returned", f"Technical reviewer returned application #{aid}: {note}", f"app:{aid}", f"retn:{aid}:{s.query(AppStatusHistory).filter_by(application_id=aid).count()}")
        log(s, u.email, "review.return", f"app:{aid}", {"note": note}); s.commit(); return {"status": a.status}

    @app.post("/applications/{aid}/resubmit")
    def resubmit(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); a = get_app(s, aid, u)
        if a.status != "Clarification requested": raise HTTPException(409, a.status)
        if s.query(Observation).filter(Observation.application_id == aid, Observation.status.in_(("Open", "Reopened"))).count():
            raise HTTPException(409, "respond to all open observations before resubmitting")
        g = gaps(s, a)                      # credits first claimed during clarification need evidence too
        if g: raise HTTPException(422, {"gaps": g})
        move_app(s, a, "Under review", "resubmitted", u); log(s, u.email, "application.resubmit", f"app:{aid}"); s.commit(); return {"status": a.status}
    @app.post("/applications/{aid}/recommend")
    def recommend(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); a = get_app(s, aid, u); mine(u, a); declared(s, a, u)
        if a.status != "Under review": raise HTTPException(409, f"can only recommend while under review (now {a.status})")
        if s.query(Observation).filter(Observation.application_id == aid, Observation.status.in_(("Open", "Reopened", "Responded"))).count():
            raise HTTPException(409, "close all observations before recommending")
        required = {c.id for c in s.get(FrameworkVersion, a.version_id).credits if c.mandatory}
        undecided = [x for x in a.assessments if x.decision == "Pending" and ((x.claimed_points or 0) > 0 or x.credit_id in required)]
        if undecided: raise HTTPException(409, f"{len(undecided)} claimed or mandatory credit(s) still have no decision")
        bad = evidence_issues(s, a)      # checked now: once recommended, the assessor can no longer verify anything
        if bad: raise HTTPException(409, "; ".join(bad))
        if s.get(FrameworkVersion, a.version_id).requires_technical_review:
            if not a.reviewer_id: raise HTTPException(409, "this framework requires technical review: assign a reviewer first")
            move_app(s, a, "Technical review", "recommended to technical review", u)
            notify(s, a.reviewer_id, "review_requested", f"Application #{aid} is ready for your technical review.", f"app:{aid}", f"review:{aid}:{a.reviewer_id}:{s.query(AppStatusHistory).filter_by(application_id=aid).count()}")
        else: move_app(s, a, "Ready for approval", "recommended", u)
        log(s, u.email, "application.recommend", f"app:{aid}"); s.commit(); return {"status": a.status}

    # ---- approval + certificate (CRT) ----
    def evidence_issues(s, a):
        """Why the evidence does not yet support the decisions. A rejected or superseded item supports nothing and blocks nothing."""
        codes = {c.id: c for c in s.get(FrameworkVersion, a.version_id).credits}; out = []
        evs = s.query(Evidence).filter_by(application_id=a.id).order_by(Evidence.id).all()
        unchecked = [e for e in evs if e.status not in ("Rejected", "Superseded") and ev_status_now(e) != "Accepted"]
        if unchecked: out.append("evidence not all accepted (or expired): " + ", ".join(f"#{e.id} is {ev_status_now(e)}" for e in unchecked[:10]))
        proven = {i for e in evs if ev_status_now(e) == "Accepted" for i in (e.credit_ids or [])}
        bare = [codes[x.credit_id].code for x in a.assessments if x.decision == "Accepted" and (codes[x.credit_id].mandatory or (x.awarded_points or 0) > 0) and x.credit_id not in proven]
        if bare: out.append("no accepted evidence for: " + ", ".join(bare))
        return out
    def approval_checks(s, a):
        v = s.get(FrameworkVersion, a.version_id); r = score(v.credits, a.assessments, v.levels, final=True, rules=v.rules); issues = []
        if not r["prerequisites_met"]: issues.append("mandatory prerequisites not all accepted")
        if not r["rating"]: issues.append("minimum certification threshold not reached")
        if not usable(v): issues.append(f"the framework version is {v.lifecycle.replace('_', ' ')}; certificates cannot be issued under it")
        if s.query(Observation).filter(Observation.application_id == a.id, Observation.status != "Closed").count(): issues.append("unresolved observations")
        if a.previous_cert_number and s.query(Certificate).filter_by(number=a.previous_cert_number, status="Revoked").first(): issues.append("the certificate being renewed has been revoked")
        return r, issues + evidence_issues(s, a)
    @app.get("/applications/{aid}/approval-check")
    def check(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "authority"); r, i = approval_checks(s, get_app(s, aid, u)); return {"issues": i, "score": r}
    @app.post("/applications/{aid}/approve")
    def approve(aid: int, u=Depends(user), s=Depends(db)):
        need(u, "authority"); a = get_app(s, aid, u); no_stake(s, u, a)
        if a.status != "Ready for approval": raise HTTPException(409, a.status)
        if u.id in (a.applicant_id, a.assessor_id, a.reviewer_id): raise HTTPException(409, "separation of duties: the approver must not have prepared, assessed or reviewed this application")
        r, issues = approval_checks(s, a)
        if issues: raise HTTPException(422, {"issues": issues})
        stamp(s.get(FrameworkVersion, a.version_id), r); s.add(ScoreVersion(application_id=aid, result=r, indicative=False))
        v = s.get(FrameworkVersion, a.version_id); today = dt.date.today()
        until = None
        if v.validity_years:
            try: until = today.replace(year=today.year + v.validity_years).isoformat()
            except ValueError: until = today.replace(year=today.year + v.validity_years, day=28).isoformat()
        c = Certificate(valid_until=until, application_id=aid, rating=r["rating"], number=f"CERT-{dt.datetime.now().year}-{aid:05d}"); s.add(c)
        if a.previous_cert_number:
            old = s.query(Certificate).filter_by(number=a.previous_cert_number).with_for_update(**ROW_LOCK).first()
            if old and old.status in ("Active", "Suspended"):      # a suspended certificate is replaced too, so it cannot be reinstated beside the new one
                s.add(CertStatusHistory(certificate_number=old.number, from_status=old.status, to_status="Superseded", reason=f"replaced by {c.number}", by=u.email))
                old.status, old.reason = "Superseded", f"replaced by {c.number}"
        move_app(s, a, "Certificate issued", "approved", u); log(s, u.email, "certificate.issue", f"app:{aid}", {"rating": r["rating"]}); s.commit()
        return {"certificate": c.number, "rating": c.rating, "verify_url": f"/verify/{c.number}"}
    from . import certpdf as P, pki as PKI
    def eff_status(c, today=None): return c.status_on(today)
    def cert_ctx(s, c):
        a = s.get(Application, c.application_id); b = s.get(Building, a.building_id); v = s.get(FrameworkVersion, a.version_id)
        fw = s.get(Framework, v.framework_id); org = s.get(Org, b.org_id)
        return b, dict(number=c.number, building=b.name, building_code=b.code, owner=org.name, framework=fw.name, version=v.version,
                       category=b.category, rating=c.rating, issued=c.issued.date().isoformat(), status=eff_status(c), reason=c.reason, valid_until=c.valid_until)
    @app.get("/certificates")
    def list_certs(u=Depends(user), s=Depends(db)):
        out = []
        for c in s.query(Certificate).order_by(Certificate.id):
            b, ctx = cert_ctx(s, c)
            if u.role in APPLICANT_SIDE and not sees(s, u, b): continue
            out.append({"number": c.number, "building": b.name, "rating": c.rating, "status": eff_status(c), "valid_until": c.valid_until})
        return out
    @app.get("/certificates/{num}/pdf")
    def cert_pdf(num: str, u=Depends(user), s=Depends(db)):
        c = s.query(Certificate).filter_by(number=num).first()
        if not c: raise HTTPException(404)
        b, ctx = cert_ctx(s, c); own(s, u, b)
        pdf, sig = P.build_pdf(ctx); hd = {"Content-Disposition": f'inline; filename="{num}.pdf"', "X-Content-Type-Options": "nosniff", "X-PDF-Signed": "no"}
        if PKI.configured():
            try: pdf = PKI.sign_pdf(pdf, reason=f"Certificate {num} issued by the certification platform"); hd["X-PDF-Signed"] = "yes"
            except PKI.PkiError as e:
                if PKI.required(): raise HTTPException(503, "the certificate cannot be signed right now; contact the administrator")
                log(s, "system", "pki.sign_failed", f"certificate:{num}", {"error": str(e)[:200]}); s.commit()
        elif PKI.required(): raise HTTPException(503, "digital signing is required but not configured")
        return Response(pdf, media_type="application/pdf", headers=hd)
    @app.get("/pki/certificate")
    def pki_cert():
        """The public certificate the platform signs PDFs with, for checking a signature independently."""
        if not PKI.configured(): raise HTTPException(404, "digital signing is not configured")
        try: return Response(PKI.certificate_pem(), media_type="application/x-pem-file", headers={"Content-Disposition": 'attachment; filename="platform-signing-certificate.pem"'})
        except PKI.PkiError: raise HTTPException(503, "signing certificate unavailable")
    @app.get("/admin/signing")
    def signing_status(u=Depends(user), s=Depends(db)):
        need(u, "admin"); st = PKI.status()
        if st.get("ok"):
            try: v = PKI.verify_pdf(PKI.sign_pdf(P.build_pdf(dict(number="CERT-0000-00000", building="self-test", building_code="-", owner="-", framework="-", version="-", category="-", rating="-", issued="2000-01-01", status="Test", reason=None, valid_until=None))[0], reason="self-test")); st["self_test"] = "passed" if v.get("ok") else "FAILED"
            except PKI.PkiError as e: st["self_test"] = "FAILED: " + str(e)[:150]
        return st
    class PdfIn(BaseModel): content_base64: str
    @app.post("/verify-pdf")
    def verify_pdf_ep(i: PdfIn, s=Depends(db)):
        """Public: upload a certificate PDF to check its digital signature and see the certificate's current status in the register."""
        import base64, binascii
        try: data = base64.b64decode(i.content_base64, validate=True)
        except (binascii.Error, ValueError): raise HTTPException(422, "content is not valid base64")
        if not data.startswith(b"%PDF-") or len(data) > ST2.MAX_BYTES: raise HTTPException(422, "not a PDF, or too large")
        try: r = PKI.verify_pdf(data)
        except PKI.PkiError as e: raise HTTPException(422, str(e))
        set_ctx(s, "verify"); regs = []
        for n in PKI.certificate_numbers(data)[:5]:
            c = s.query(Certificate).filter_by(number=n).first()
            if c: regs.append({"number": n, "status": eff_status(c), "rating": c.rating, "valid_until": c.valid_until})
            else: regs.append({"number": n, "status": "not in this register"})
        r["certificates_named"] = regs; r["sha256"] = hashlib.sha256(data).hexdigest()
        r["advice"] = "The signature is intact and the file is unchanged since signing. The register status above is the current one." if r.get("ok") else "Do not rely on this file: it is unsigned, altered, or signed by an unknown party."
        return r
    @app.get("/verify/{num}/qr.png")
    def cert_qr(num: str, s=Depends(db)):
        set_ctx(s, "verify")
        c = s.query(Certificate).filter_by(number=num).first()
        if not c: raise HTTPException(404)
        b, ctx = cert_ctx(s, c)
        return Response(P.qr_png(P.verify_url(num, P.sign(num, b.code, c.rating, ctx["issued"]))), media_type="image/png")
    @app.get("/applications/{aid}/evidence")
    def list_ev(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); own(s, u, s.get(Building, a.building_id))
        return [{"id": e.id, "title": e.title, "status": ev_status_now(e), "basis": e.basis, "credit_ids": e.credit_ids, "versions": len(e.versions),
                 "folder": e.folder, "expires_on": e.expires_on, "has_file": bool(e.versions and e.versions[-1].mime),
                 "carried_from_id": e.carried_from_id} for e in s.query(Evidence).filter_by(application_id=aid).order_by(Evidence.id)]
    class RecertIn(BaseModel): version_id: int | None = None
    @app.post("/certificates/{num}/recertify")
    def recertify(num: str, r: RecertIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); c = s.query(Certificate).filter_by(number=num).first()
        if not c: raise HTTPException(404)
        old_app = s.get(Application, c.application_id); b = s.get(Building, old_app.building_id, with_for_update=ROW_LOCK); own(s, u, b)
        st = eff_status(c)
        if st not in ("Active", "Expired"): raise HTTPException(409, f"certificate is {st}; recertification not available")
        if st == "Active":
            if not c.valid_until: raise HTTPException(409, "certificate has no expiry; recertification not needed")
            left = (dt.date.fromisoformat(c.valid_until) - dt.date.today()).days
            if left > 180: raise HTTPException(409, f"recertification opens 180 days before expiry ({left} days left)")
        if s.query(Application).filter(Application.previous_cert_number == num, Application.status.notin_(("Rejected", "Withdrawn"))).first():
            raise HTTPException(409, "a recertification application already exists for this certificate")
        old_v = s.get(FrameworkVersion, old_app.version_id); new_v = old_v
        if not r.version_id:
            nxt = latest_in_chain(s, old_v)      # an amended version supersedes the one the certificate was issued under
            if nxt.id != old_v.id and FW_state(nxt) == "in_force" and b.category in (nxt.building_types or []): new_v = nxt
        if r.version_id and r.version_id != old_v.id:
            new_v = s.get(FrameworkVersion, r.version_id)
            if not new_v or not new_v.published or new_v.framework_id != old_v.framework_id: raise HTTPException(422, "version must be a published version of the same framework")
            if FW_state(new_v) != "in_force": raise HTTPException(422, f"that version is {FW_state(new_v).replace('_', ' ')}")
            if b.category not in new_v.building_types: raise HTTPException(422, "version not applicable to building category")
        refuse_second_open(s, b.id, new_v.id)
        a = Application(building_id=b.id, version_id=new_v.id, applicant_id=u.id, previous_cert_number=num); s.add(a); s.flush()
        old_codes = {cr.id: cr.code for cr in old_v.credits}; new_by_code = {cr.code: cr for cr in new_v.credits}
        old_claims = {x.credit_id: x.claimed_points for x in old_app.assessments}
        for cr in new_v.credits:
            prev = next((oid for oid, code in old_codes.items() if code == cr.code), None)
            claim = min(old_claims.get(prev, 0) or 0, cr.max_points) if prev else 0   # carried claims are capped by the new max
            s.add(new_assessment(a.id, cr, b, claim))
        carried, dropped = 0, []
        for ev in s.query(Evidence).filter_by(application_id=old_app.id):
            if ev.status in ("Rejected", "Superseded"): continue
            ids = []
            for cid in ev.credit_ids or []:
                code = old_codes.get(cid)
                if code in new_by_code: ids.append(new_by_code[code].id)
                elif code: dropped.append(code)
            ne = Evidence(application_id=a.id, title=ev.title, basis=ev.basis, status="Pending verification", credit_ids=ids, carried_from_id=ev.id, folder=ev.folder, expires_on=ev.expires_on)
            s.add(ne); s.flush()
            for vv in ev.versions:
                s.add(EvidenceVersion(evidence_id=ne.id, sha256=vv.sha256, filename=vv.filename, reason=f"carried over from {num}", uploaded_by=u.id, mime=vv.mime, size=vv.size))
            carried += 1
        log(s, u.email, "application.recertify", f"app:{a.id}", {"from": num, "carried_evidence": carried}); s.commit()
        return {"application_id": a.id, "version_id": new_v.id, "carried_evidence": carried, "dropped_credit_codes": sorted(set(dropped)),
                "note": "carried evidence is Pending verification and must be re-verified; claims are carried but not accepted"}

    REMIND_DAYS = (180, 90, 30)
    def notify(s, user_id, kind, message, ref, dedupe):
        # The unique key decides, not a lookup: under row-level security a user cannot see other people's notifications.
        from sqlalchemy.exc import IntegrityError
        try:
            with s.begin_nested():
                s.add(Notification(user_id=user_id, kind=kind, message=message, ref=ref, dedupe=dedupe)); s.flush()
        except IntegrityError: return False
        queue_mail(s, user_id, kind, message, dedupe)
        return True
    # ---- appeals and reassessment (WFL-008) ----
    APPEAL_DAYS = int(env("APPEAL_WINDOW_DAYS", "30"))
    class AppealIn(BaseModel): reason: str
    class AppealDecisionIn(BaseModel): outcome: str; note: str
    def appeal_dict(x): return dict(id=x.id, application_id=x.application_id, status=x.status, reason=x.reason, filed_by=x.filed_by, filed_at=str(x.filed_at), decided_by=x.decided_by, decision_note=x.decision_note, decided_at=str(x.decided_at) if x.decided_at else None)
    @app.post("/applications/{aid}/appeal")
    def file_appeal(aid: int, i: AppealIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); a = get_app(s, aid, u)
        if a.status != "Rejected": raise HTTPException(409, f"only rejected applications can be appealed (now {a.status})")
        if len(i.reason.strip()) < 20: raise HTTPException(422, "explain the grounds for appeal (at least 20 characters)")
        if s.query(Appeal).filter_by(application_id=aid).count(): raise HTTPException(409, "this application has already been appealed once")
        other = successor(s, a)
        if other: raise HTTPException(409, f"application #{other.id} for this building and framework has taken its place, so this one can no longer be appealed")
        rej = s.query(AppStatusHistory).filter_by(application_id=aid, to_status="Rejected").order_by(AppStatusHistory.id.desc()).first()
        if rej and (now() - (rej.at if rej.at.tzinfo else rej.at.replace(tzinfo=dt.timezone.utc))).days > APPEAL_DAYS: raise HTTPException(409, f"the {APPEAL_DAYS}-day appeal window has closed")
        x = Appeal(application_id=aid, filed_by=u.email, reason=i.reason.strip(), original_assessor_id=a.assessor_id); s.add(x); s.flush()
        move_app(s, a, "Appealed", "appeal filed: " + i.reason.strip()[:200], u)
        for t_ in authorities(s): notify(s, t_, "appeal_filed", f"Appeal filed on rejected application #{aid}.", f"app:{aid}", f"appeal:{x.id}:{t_}")
        log(s, u.email, "appeal.file", f"app:{aid}", {"appeal": x.id}); s.commit(); return {"id": x.id, "status": a.status}
    @app.get("/applications/{aid}/appeals")
    def list_appeals(aid: int, u=Depends(user), s=Depends(db)):
        get_app(s, aid, u); return [appeal_dict(x) for x in s.query(Appeal).filter_by(application_id=aid).order_by(Appeal.id)]
    @app.get("/appeals")
    def open_appeals(u=Depends(user), s=Depends(db)):
        need(u, "authority", "admin"); return [appeal_dict(x) for x in s.query(Appeal).filter_by(status="Open").order_by(Appeal.id)]
    @app.post("/appeals/{xid}/decide")
    def decide_appeal(xid: int, i: AppealDecisionIn, u=Depends(user), s=Depends(db)):
        need(u, "authority"); x = s.get(Appeal, xid)
        if not x: raise HTTPException(404, "not found")
        a = get_app(s, x.application_id, u); no_stake(s, u, a); s.refresh(x)
        if x.status != "Open" or a.status != "Appealed": raise HTTPException(409, "this appeal has already been decided")
        if i.outcome not in ("uphold", "reassess"): raise HTTPException(422, "outcome must be uphold or reassess")
        if len(i.note.strip()) < 10: raise HTTPException(422, "give the reasons for the decision (at least 10 characters)")
        rej = s.query(AppStatusHistory).filter_by(application_id=a.id, to_status="Rejected").order_by(AppStatusHistory.id.desc()).first()
        if rej and rej.by == u.email: raise HTTPException(409, "an appeal must be decided by a different authority user than the one who rejected the application")
        b = s.get(Building, a.building_id); x.decided_by, x.decision_note, x.decided_at = u.email, i.note.strip(), now()
        if i.outcome == "uphold":
            x.status = "Upheld"; move_app(s, a, "Rejected", "appeal upheld: " + i.note.strip(), u); kind, text = "appeal_upheld", f"The appeal on application #{a.id} was not successful: {i.note.strip()}"
        else:
            if successor(s, a): raise HTTPException(409, "another application for this building and framework has taken its place; uphold the rejection")
            x.status = "Reassessment granted"; a.assessor_id = None; a.reviewer_id = None
            reset_assessment(s, a)      # a fresh assessment; the earlier decisions and evidence verdicts stay in the audit log
            move_app(s, a, "Submitted", "appeal granted, reassessment by a different assessor: " + i.note.strip(), u); kind, text = "appeal_granted", f"The appeal on application #{a.id} was granted. It will be reassessed by a different assessor."
        for usr in audience(s, b): notify(s, usr.id, kind, text, f"app:{a.id}", f"{kind}:{x.id}:{usr.id}")
        log(s, u.email, "appeal.decide", f"app:{a.id}", {"appeal": x.id, "outcome": i.outcome}); s.commit(); return appeal_dict(x)
    # ---- SLA timers ----
    SLA_DEFAULT = {"Submitted": 3, "Under review": 30, "Clarification requested": 14, "Technical review": 7, "Ready for approval": 7, "Appealed": 14}
    def sla_days():
        d = dict(SLA_DEFAULT)
        try: d.update({k: int(v) for k, v in json.loads(env("SLA_DAYS_JSON", "{}")).items()})
        except Exception: pass
        return d
    SLA_OWNER = {"Submitted": "authority", "Under review": "assessor", "Clarification requested": "applicant", "Technical review": "reviewer", "Ready for approval": "authority", "Appealed": "authority"}
    def sla_rows(s, u, today=None):
        today = today or dt.datetime.now(dt.timezone.utc); sd = sla_days(); out = []
        for a in s.query(Application).filter(Application.status.in_(list(sd))).order_by(Application.id):
            try: get_app(s, a.id, u, lock=False)
            except HTTPException: continue
            h = s.query(AppStatusHistory).filter_by(application_id=a.id, to_status=a.status).order_by(AppStatusHistory.id.desc()).first()
            since = (h.at if h and h.at.tzinfo else (h.at.replace(tzinfo=dt.timezone.utc) if h else (a.created if a.created.tzinfo else a.created.replace(tzinfo=dt.timezone.utc))))
            days = (today - since).days; due = (since + dt.timedelta(days=sd[a.status])).date().isoformat()
            out.append(dict(application_id=a.id, status=a.status, waiting_on=SLA_OWNER[a.status], since=since.date().isoformat(), days_in_status=days, sla_days=sd[a.status], due=due, overdue=days > sd[a.status], days_overdue=max(0, days - sd[a.status])))
        return out
    @app.get("/sla")
    def sla(overdue_only: bool = False, u=Depends(user), s=Depends(db)):
        rows = sla_rows(s, u); return [r for r in rows if r["overdue"]] if overdue_only else rows
    def job_sla(s, u):
        """Nudges whoever an overdue application is waiting on, once per status entry."""
        n = 0
        for r in sla_rows(s, u):
            if not r["overdue"]: continue
            a = s.get(Application, r["application_id"]); b = s.get(Building, a.building_id); who = r["waiting_on"]
            targets = authorities(s) if who == "authority" else [a.assessor_id] if who == "assessor" else [a.reviewer_id] if who == "reviewer" else [x.id for x in org_users(s, b.org_id)]
            for t_ in [x for x in targets if x]:
                if notify(s, t_, "sla_overdue", f"Application #{a.id} ({b.name}) has been '{a.status}' for {r['days_in_status']} days (target {r['sla_days']}).", f"app:{a.id}", f"sla:{a.id}:{a.status}:{r['since']}:{t_}"): n += 1
        log(s, u.email, "sla.run", "system", {"notified": n}); s.commit(); return {"notified": n}
    @app.post("/admin/run-sla")
    def run_sla(u=Depends(user), s=Depends(db)):
        need(u, "admin"); return job_sla(s, u)
    def job_reminders(s, u, day):
        created = 0
        for c in s.query(Certificate).filter(Certificate.status == "Active", Certificate.valid_until.isnot(None)):
            left = (dt.date.fromisoformat(c.valid_until) - day).days
            a = s.get(Application, c.application_id); b = s.get(Building, a.building_id)
            if left < 0: stage, kind, text = "expired", "certificate_expired", f"Certificate {c.number} for {b.name} expired on {c.valid_until}. Recertification is required."
            else:
                due = [d for d in REMIND_DAYS if left <= d]
                if not due: continue
                stage = f"d{min(due)}"; kind = "recertification_due"
                text = f"Certificate {c.number} for {b.name} expires on {c.valid_until} ({left} days left). Start recertification."
            for usr in s.query(User).filter(User.org_id == b.org_id, User.role.in_(("owner", "consultant"))):
                if notify(s, usr.id, kind, text, c.number, f"{c.number}:{stage}:{usr.id}"): created += 1
        log(s, u.email, "reminders.run", "system", {"day": day.isoformat(), "created": created}); s.commit(); return {"created": created}
    @app.post("/admin/run-reminders")
    def run_reminders(today: str | None = None, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        try: day = dt.date.fromisoformat(today) if today else dt.date.today()
        except ValueError: raise HTTPException(422, "today must be YYYY-MM-DD")
        return job_reminders(s, u, day)
    @app.get("/notifications")
    def my_notes(u=Depends(user), s=Depends(db)):
        return [{"id": n.id, "kind": n.kind, "message": n.message, "ref": n.ref, "read": n.read, "created": str(n.created)}
                for n in s.query(Notification).filter_by(user_id=u.id).order_by(Notification.id.desc())]
    @app.get("/notifications/team")
    def team_feed(u=Depends(user), s=Depends(db)):
        """Organisation-wide feed: events sent to colleagues about this organisation's buildings and applications (read-only; de-duplicated)."""
        need(u, *APPLICANT_SIDE)
        def q():
            mates = [x.id for x in s.query(User).filter(User.org_id == u.org_id, User.id != u.id)]
            if not mates: return []
            bids = {b.id for b in s.query(Building).filter_by(org_id=u.org_id)}
            aids = {a.id for a in s.query(Application).filter(Application.building_id.in_(bids))} if bids else set()
            out, seen = [], set()
            for n in s.query(Notification).filter(Notification.user_id.in_(mates)).order_by(Notification.id.desc()).limit(500):
                r = n.ref or ""; k, _, v = r.partition(":")
                ok = (k == "app" and v.isdigit() and int(v) in aids) or (k == "building" and v.isdigit() and int(v) in bids)
                key = (n.kind, r, n.message)
                if ok and key not in seen:
                    seen.add(key); out.append({"kind": n.kind, "message": n.message, "ref": r, "created": str(n.created)})
            return out[:100]
        return as_system(s, q)
    @app.post("/notifications/{nid}/read")
    def read_note(nid: int, u=Depends(user), s=Depends(db)):
        n = s.get(Notification, nid)
        if not n or n.user_id != u.id: raise HTTPException(404)
        n.read = True; s.commit(); return {"read": True}
    CERT_MOVES = {"suspend": ({"Active"}, "Suspended"), "revoke": ({"Active", "Suspended"}, "Revoked"), "reinstate": ({"Suspended"}, "Active")}
    def cert_action(s, u, num, action, reason):
        need(u, "authority"); c = s.query(Certificate).filter_by(number=num).with_for_update(**ROW_LOCK).first()
        if not c: raise HTTPException(404)
        if action == "reinstate": no_stake(s, u, s.get(Application, c.application_id))
        reason = need_reason(ReasonIn(reason=reason or "")); allowed, to = CERT_MOVES[action]
        if c.status not in allowed: raise HTTPException(409, f"cannot {action} a certificate that is {c.status}")
        if action == "reinstate" and c.valid_until and dt.date.today().isoformat() > c.valid_until:
            raise HTTPException(409, "certificate validity has ended; start recertification instead of reinstating")
        if action == "reinstate":      # covers certificates replaced while suspended, before replacement marked them Superseded
            newer = s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.previous_cert_number == num).first()
            if newer: raise HTTPException(409, f"certificate {newer.number} has replaced this one; it cannot be reinstated")
        s.add(CertStatusHistory(certificate_number=num, from_status=c.status, to_status=to, reason=reason, by=u.email)); s.flush()
        c.status, c.reason = to, reason
        a = s.get(Application, c.application_id); b = s.get(Building, a.building_id)
        hid = s.query(CertStatusHistory).filter_by(certificate_number=num).count()
        for usr in audience(s, b): notify(s, usr.id, f"certificate_{to.lower()}", f"Certificate {num} for {b.name} is now {to}: {reason}", num, f"cert:{num}:{hid}:{usr.id}")
        log(s, u.email, f"certificate.{action}", num, {"reason": reason}); s.commit(); return {"status": c.status}
    @app.post("/certificates/{num}/suspend")
    def suspend(num: str, reason: str = "", u=Depends(user), s=Depends(db)): return cert_action(s, u, num, "suspend", reason)
    @app.post("/certificates/{num}/revoke")
    def revoke(num: str, reason: str = "", u=Depends(user), s=Depends(db)): return cert_action(s, u, num, "revoke", reason)
    @app.post("/certificates/{num}/reinstate")
    def reinstate(num: str, reason: str = "", u=Depends(user), s=Depends(db)): return cert_action(s, u, num, "reinstate", reason)
    @app.get("/certificates/{num}/history")
    def cert_history(num: str, u=Depends(user), s=Depends(db)):
        c = s.query(Certificate).filter_by(number=num).first()
        if not c: raise HTTPException(404)
        b, _ = cert_ctx(s, c); own(s, u, b)
        return [{"from": h.from_status, "to": h.to_status, "reason": h.reason, "by": h.by, "at": str(h.at)} for h in s.query(CertStatusHistory).filter_by(certificate_number=num).order_by(CertStatusHistory.id)]

    @app.get("/verify/{num}")  # public, no auth, no documents exposed
    def verify(num: str, request: Request, sig: str | None = None, s=Depends(db)):
        out = verify_result(num, sig, s)
        if "text/html" not in request.headers.get("accept", ""): return out
        from .verifypage import render
        return HTMLResponse(render(num, out), headers={"Cache-Control": "no-store", "Vary": "Accept"})
    def verify_result(num, sig, s):
        set_ctx(s, "verify")
        c = s.query(Certificate).filter_by(number=num).first()
        if not c: return {"valid": False}
        b, ctx = cert_ctx(s, c)
        st = eff_status(c)
        out = {"valid": st == "Active", "status": st, "building": b.name, "building_id": b.code,
               "rating": c.rating, "issued": ctx["issued"], "valid_until": c.valid_until}
        if PKI.configured():
            ps = PKI.status()
            if ps.get("ok"): out["pdf_signing_certificate_sha256"] = ps["sha256"]
        if c.status == "Superseded":      # several renewal attempts may exist; name the one that was actually issued
            nc = s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.previous_cert_number == num).order_by(Certificate.id.desc()).first()
            if nc: out["superseded_by"] = nc.number
        if sig is not None:
            import hmac as _h
            out["integrity_token_matches"] = _h.compare_digest(sig, P.sign(num, b.code, c.rating, ctx["issued"]))
        return out

    # ---- reports / audit ----
    from . import portfolio as PF
    def portfolio_scope(u, org_id, s=None):
        """Returns (org_id filter, explicit building ids). Applicant-side users see their organisation's buildings plus projects they were added to."""
        if u.role in APPLICANT_SIDE:
            ids = [m.building_id for m in s.query(ProjectMember).filter_by(user_id=u.id)]
            return u.org_id, ids
        if u.role in ("admin", "authority", "regulator", "assessor", "reviewer"): return org_id, None             # None = all organisations
        raise HTTPException(403, f"role {u.role} not allowed")
    @app.get("/dashboard/portfolio")
    def dash_portfolio(org_id: int | None = None, u=Depends(user), s=Depends(db)):
        sc = portfolio_scope(u, org_id, s); return PF.build(s, sc[0], extra_building_ids=sc[1])
    @app.get("/map/config")
    def map_config(u=Depends(user)): return {"tile_url": os.environ.get("MAP_TILE_URL", ""), "attribution": os.environ.get("MAP_ATTRIBUTION", "")}
    @app.get("/portfolio/map")
    def portfolio_map(org_id: int | None = None, u=Depends(user), s=Depends(db)):
        sc = portfolio_scope(u, org_id, s); d = PF.build(s, sc[0], extra_building_ids=sc[1]); ids = [r["id"] for r in d["buildings"]]
        coords = {b.id: (b.lat, b.lon) for b in s.query(Building).filter(Building.id.in_(ids or [-1]))}
        haz = {}
        for r in s.query(ClimateIndicator).filter(ClimateIndicator.building_id.in_(ids or [-1])):
            cur = haz.get(r.building_id)
            if cur is None or LEVELS.index(r.level) > LEVELS.index(cur[0]): haz[r.building_id] = (r.level, r.hazard)
        pts = []; missing = []
        for r in d["buildings"]:
            la, lo = coords.get(r["id"], (None, None))
            if la is None or lo is None: missing.append(r["name"]); continue
            h = haz.get(r["id"])
            pts.append({"id": r["id"], "code": r["code"], "name": r["name"], "lat": la, "lon": lo, "category": r["category"], "stage": r["stage"], "city": r["city"],
                        "certificate": r["certificate"], "application_status": r["application"]["status"] if r["application"] else None,
                        "eui": r["indicators"].get("eui", [None])[0], "highest_hazard": ({"level": h[0], "hazard": h[1]} if h else None),
                        "open_non_conformances": r["open_non_conformances"]})
        return {"scope": d["scope"], "points": pts, "unplaced": missing,
                "bounds": ({"south": min(p["lat"] for p in pts), "north": max(p["lat"] for p in pts), "west": min(p["lon"] for p in pts), "east": max(p["lon"] for p in pts)} if pts else None)}
    @app.get("/buildings/{bid}/map")
    def building_map(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); bnd = s.query(SiteBoundary).filter_by(building_id=bid).order_by(SiteBoundary.id.desc()).first()
        haz = {}
        for r in s.query(ClimateIndicator).filter_by(building_id=bid):
            if r.hazard not in haz or LEVELS.index(r.level) > LEVELS.index(haz[r.hazard]): haz[r.hazard] = r.level
        sib = [{"id": x.id, "name": x.name, "lat": x.lat, "lon": x.lon} for x in s.query(Building).filter(Building.org_id == b.org_id, Building.id != bid) if x.lat is not None and x.lon is not None] if b.org_id == u.org_id or u.role in OVERSIGHT else []
        return {"building": {"id": b.id, "name": b.name, "code": b.code, "lat": b.lat, "lon": b.lon}, "boundary": (bnd.ring if bnd else None), "site_area_m2": (round(bnd.area_m2, 1) if bnd else None),
                "hazards": haz, "neighbours": sib}
    @app.get("/dashboard/environment")
    def dash_environment(org_id: int | None = None, u=Depends(user), s=Depends(db)):
        """Per-building environmental picture for the dashboard, same visibility as the portfolio. A value that was never recorded is null: it is never estimated."""
        sc = portfolio_scope(u, org_id, s); d = PF.build(s, sc[0], extra_building_ids=sc[1]); ids = [r["id"] for r in d["buildings"]] or [-1]
        objs = {b.id: b for b in s.query(Building).filter(Building.id.in_(ids))}
        areas = {x.building_id: x.area_m2 for x in s.query(SiteBoundary).filter(SiteBoundary.building_id.in_(ids)).order_by(SiteBoundary.id)}   # newest wins
        haz = {}
        for r in s.query(ClimateIndicator).filter(ClimateIndicator.building_id.in_(ids)):
            h = haz.setdefault(r.building_id, {})
            if r.hazard not in h or LEVELS.index(r.level) > LEVELS.index(h[r.hazard]): h[r.hazard] = r.level
        land = {x.building_id: x for x in s.query(LandCover).filter(LandCover.building_id.in_(ids), LandCover.status == "ok", LandCover.theme.in_(BH.AREA_THEMES)).order_by(LandCover.id)}   # newest wins
        def land_of(x): return None if not x else {"year": x.summary["latest"]["year"], "shares": x.summary["latest"]["shares"], "radius_m": x.radius_m, "scale": BH.THEMES[x.theme]["scale"]}
        rows = []
        for r in d["buildings"]:
            b = objs[r["id"]]; h = haz.get(b.id, {}); ind = r["indicators"]
            top = max(h.items(), key=lambda kv: (LEVELS.index(kv[1]), kv[0])) if h else None
            val = lambda k: ({"value": ind[k][0], "unit": ind[k][1], "basis": ind[k][2]} if k in ind else None)
            row = {"id": b.id, "code": b.code, "name": b.name, "city": b.city, "located": b.lat is not None and b.lon is not None,
                   "site_area_m2": round(areas[b.id], 1) if b.id in areas else None, "profile_completeness": PR.completeness(b_dict(b))[0],
                   "climate": {"assessed": len(h), "of": len(HAZARDS), "highest": ({"hazard": top[0], "level": top[1]} if top else None)},
                   "energy": val("eui"), "water": val("water_intensity"), "operational_carbon": val("operational_carbon"), "embodied_carbon": val("embodied_carbon"),
                   "certificate": r["certificate"], "land_cover": land_of(land.get(b.id))}
            row["next_step"] = ("location" if not row["located"] else "boundary" if row["site_area_m2"] is None else "climate" if not h
                                else "energy" if not row["energy"] else "carbon" if not (row["operational_carbon"] or row["embodied_carbon"])
                                else "certification" if not r["certificate"] or r["certificate"]["status"] != "Active" else None)
            rows.append(row)
        have = {"located": sum(x["located"] for x in rows), "boundary": sum(x["site_area_m2"] is not None for x in rows),
                "climate": sum(x["climate"]["assessed"] > 0 for x in rows), "energy": sum(bool(x["energy"]) for x in rows),
                "water": sum(bool(x["water"]) for x in rows), "land_cover": sum(bool(x["land_cover"]) for x in rows), "carbon": sum(bool(x["operational_carbon"] or x["embodied_carbon"]) for x in rows)}
        return {"scope": d["scope"], "buildings": len(rows), "coverage": have, "rows": rows}
    @app.get("/reports/portfolio.pdf")
    def rep_pf_pdf(org_id: int | None = None, u=Depends(user), s=Depends(db)):
        sc = portfolio_scope(u, org_id, s); d = PF.build(s, sc[0], extra_building_ids=sc[1]); log(s, u.email, "report.portfolio.pdf", f"org:{org_id or u.org_id or 'all'}"); s.commit()
        return Response(PF.to_pdf(d), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="portfolio-report.pdf"'})
    @app.get("/reports/portfolio.xlsx")
    def rep_pf_xlsx(org_id: int | None = None, u=Depends(user), s=Depends(db)):
        sc = portfolio_scope(u, org_id, s); d = PF.build(s, sc[0], extra_building_ids=sc[1]); log(s, u.email, "report.portfolio.xlsx", f"org:{org_id or u.org_id or 'all'}"); s.commit()
        return Response(PF.to_xlsx(d), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": 'attachment; filename="portfolio-report.xlsx"'})
    @app.get("/reports/authority")
    def rep(u=Depends(user), s=Depends(db)):
        need(u, "authority", "admin"); from . import analytics as AN
        return AN.build(s.query(Application).all(), s.query(AppStatusHistory).all(), s.query(Certificate).all(), as_system(s, lambda: s.query(User).filter(User.role.in_(["assessor", "reviewer"])).all()))
    @app.get("/audit")
    def audit(limit: int = 0, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority")
        if limit > 0: return [{"at": str(x.at), "actor": x.actor, "action": x.action, "entity": x.entity} for x in reversed(s.query(Audit).order_by(Audit.id.desc()).limit(min(limit, 1000)).all())]
        return [{"at": str(x.at), "actor": x.actor, "action": x.action, "entity": x.entity} for x in s.query(Audit).order_by(Audit.id)]
    # ---- meters and utility data (operations monitoring) ----
    from . import metering as MT
    class MeterIn(BaseModel): name: Name; kind: str; serial: str | None = None; source: str = "manual"; interval_minutes: int | None = None
    class ReadIn(BaseModel): period_start: str; period_end: str; value: float; quality: str = "actual"; note: str | None = None
    class ReadsIn(BaseModel): readings: list[ReadIn]
    class CsvIn(BaseModel): csv: str
    def get_meter(s, u, mid, write=False):
        m = s.get(Meter, mid)
        if not m: raise HTTPException(404, "not found")
        get_b(s, u, m.building_id)
        if write: need(u, *OPS)
        return m
    @app.post("/buildings/{bid}/meters")
    def add_meter(bid: int, i: MeterIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); b = get_b(s, u, bid)
        if i.kind not in MT.KINDS: raise HTTPException(422, f"kind must be one of {sorted(MT.KINDS)}")
        if i.source not in ("manual", "csv", "bms", "utility_bill"): raise HTTPException(422, "unknown source")
        if i.interval_minutes is not None and i.interval_minutes not in (1, 5, 10, 15, 30, 60): raise HTTPException(422, "interval_minutes must be 1, 5, 10, 15, 30 or 60")
        if s.query(Meter).filter_by(building_id=bid, name=i.name).first(): raise HTTPException(409, "a meter with this name already exists")
        m = Meter(building_id=bid, name=i.name, kind=i.kind, unit=MT.KINDS[i.kind], serial=i.serial, source=i.source, interval_minutes=i.interval_minutes); s.add(m); s.flush()
        log(s, u.email, "meter.create", f"meter:{m.id}", {"building": bid, "kind": i.kind}); s.commit(); return {"id": m.id, "unit": m.unit}
    @app.get("/buildings/{bid}/meters")
    def list_meters(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); out = []
        for m in s.query(Meter).filter_by(building_id=bid).order_by(Meter.id):
            rs = s.query(MeterReading).filter_by(meter_id=m.id).all()
            out.append(dict(id=m.id, name=m.name, kind=m.kind, unit=m.unit, serial=m.serial, source=m.source, active=m.active, readings=len(rs), last_period_end=max((r.period_end for r in rs), default=None)))
        return out
    class IntervalIn(BaseModel): minutes: int
    @app.post("/meters/{mid}/interval")
    def set_interval(mid: int, i: IntervalIn, u=Depends(user), s=Depends(db)):
        m = get_meter(s, u, mid, True)
        if i.minutes not in (1, 5, 10, 15, 30, 60): raise HTTPException(422, "interval must be 1, 5, 10, 15, 30 or 60 minutes")
        m.interval_minutes = i.minutes; log(s, u.email, "meter.interval", f"meter:{mid}", {"minutes": i.minutes}); s.commit(); return {"ok": True}
    @app.post("/meters/{mid}/retire")
    def retire_meter(mid: int, u=Depends(user), s=Depends(db)):
        m = get_meter(s, u, mid, True); m.active = False; log(s, u.email, "meter.retire", f"meter:{mid}"); s.commit(); return {"ok": True}
    def store_readings(s, u, m, rows):
        if not m.active: raise HTTPException(409, "meter is retired")
        try: rows = [MT.check_reading(r) for r in rows]
        except MT.MeterError as e: raise HTTPException(422, str(e))
        if not rows: raise HTTPException(422, "no readings")
        msg = MT.overlaps(rows, [(r.period_start, r.period_end) for r in s.query(MeterReading).filter_by(meter_id=m.id)])
        if msg: raise HTTPException(409, msg)
        for r in rows: s.add(MeterReading(meter_id=m.id, entered_by=u.email, **r))
        log(s, u.email, "meter.readings", f"meter:{m.id}", {"count": len(rows)}); s.commit(); return {"added": len(rows)}
    @app.post("/meters/{mid}/readings")
    def add_readings(mid: int, i: ReadsIn, u=Depends(user), s=Depends(db)):
        return store_readings(s, u, get_meter(s, u, mid, True), [r.model_dump() for r in i.readings])
    @app.post("/meters/{mid}/readings/csv")
    def add_readings_csv(mid: int, i: CsvIn, u=Depends(user), s=Depends(db)):
        m = get_meter(s, u, mid, True)
        try: rows = MT.parse_csv(i.csv)
        except MT.MeterError as e: raise HTTPException(422, str(e))
        return store_readings(s, u, m, rows)
    @app.get("/meters/{mid}/readings")
    def get_readings(mid: int, u=Depends(user), s=Depends(db)):
        get_meter(s, u, mid)
        return [dict(id=r.id, period_start=r.period_start, period_end=r.period_end, value=r.value, quality=r.quality, note=r.note, entered_by=r.entered_by)
                for r in s.query(MeterReading).filter_by(meter_id=mid).order_by(MeterReading.period_start)]
    @app.delete("/readings/{rid}")
    def del_reading(rid: int, u=Depends(user), s=Depends(db)):
        r = s.get(MeterReading, rid)
        if not r: raise HTTPException(404, "not found")
        get_meter(s, u, r.meter_id, True); log(s, u.email, "meter.reading.delete", f"meter:{r.meter_id}", dict(period_start=r.period_start, period_end=r.period_end, value=r.value))
        s.delete(r); s.commit(); return {"ok": True}
    def consumption(s, b, months):
        ms = s.query(Meter).filter_by(building_id=b.id).all()
        rb = {m.id: s.query(MeterReading).filter_by(meter_id=m.id).all() for m in ms}
        return MT.summarise(ms, rb, months), MT
    @app.get("/buildings/{bid}/consumption")
    def get_consumption(bid: int, months: int = 12, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        if not 1 <= months <= 36: raise HTTPException(422, "months must be 1..36")
        sm, _ = consumption(s, b, months); sm["indicators_ready"] = MT.indicators(sm, b.built_up_area) if months == 12 else {}; return sm
    from . import forecast as FC
    @app.get("/buildings/{bid}/forecast")
    def consumption_forecast(bid: int, kind: str = "electricity", horizon: int = 6, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        if not 1 <= horizon <= 12: raise HTTPException(422, "horizon must be 1..12 months")
        sm, _ = consumption(s, b, 36); k = sm.get("kinds", {}).get(kind)
        if not k: raise HTTPException(404, f"no {kind} readings yet")
        series = k["series"][1:-1]; f = FC.forecast(series, horizon)
        f.update(kind=kind, unit=k["unit"], history=series[-24:])
        if f.get("ok") and b.built_up_area and len(series) >= 12:
            last12 = sum(x["value"] for x in series[-12:]); f["last_12_months"] = round(last12, 1)
            if horizon == 12 and f["next_total"]: f["change_vs_last_12_months_pct"] = round((f["next_total"] - last12) / last12 * 100, 1)
        f["note"] = "A projection from your own history, not a promise: it assumes similar use and weather. Treat 'low' confidence as a rough guide."
        return f
    from . import weather as WX
    _wx_cache = {}
    def wx_daily(lat, lon, start, end):
        key = (round(lat, 2), round(lon, 2), start, end, dt.date.today())
        if key not in _wx_cache:
            if len(_wx_cache) > 200: _wx_cache.clear()
            _wx_cache[key] = WX.fetch_daily(lat, lon, start, end)
        return _wx_cache[key]
    @app.get("/buildings/{bid}/weather-normalised")
    def weather_normalised(bid: int, kind: str = "electricity", months: int = 12, u=Depends(user), s=Depends(db)):
        """Monthly use against heating/cooling degree days (Open-Meteo history). Says what a typical year would have used."""
        b = get_b(s, u, bid)
        if os.environ.get("WEATHER_ENABLED") != "1": raise HTTPException(404, "weather normalisation is switched off (the administrator can set WEATHER_ENABLED=1; it sends the building's rounded coordinates to the Open-Meteo service)")
        if b.lat is None or b.lon is None: raise HTTPException(422, "the building needs a latitude and longitude")
        if not 9 <= months <= 36: raise HTTPException(422, "months must be 9..36")
        sm, _ = consumption(s, b, months); k = sm.get("kinds", {}).get(kind)
        if not k or not sm.get("window"): raise HTTPException(404, f"no {kind} readings yet")
        end = dt.date.fromisoformat(sm["window"]["end"]); start = dt.date.fromisoformat(sm["window"]["start"])
        series = k["series"][1:-1]            # first and last months are usually partial
        try: daily = wx_daily(b.lat, b.lon, dt.date(end.year - 5, end.month, 1), end)
        except WX.WeatherError as e: raise HTTPException(503, str(e))
        mdd = WX.monthly_degree_days(daily)
        keys = sorted(mdd)
        win = [x["month"] for x in series]
        # typical year = average of the 12-month blocks that precede the window's last month
        blocks = []; ks = [x for x in keys if x <= (series[-1]["month"] if series else keys[-1])]
        while len(ks) >= 12: blocks.append(ks[-12:]); ks = ks[:-12]
        if len(blocks) < 3: raise HTTPException(503, "not enough weather history for a typical year")
        typ = {t: sum(sum(mdd[m][t] for m in bl) for bl in blocks) / len(blocks) for t in ("hdd", "cdd")}
        res = WX.normalise(series, mdd, typ)
        if res.get("ok"):
            res["actual_annual"] = round(sum(x["value"] for x in series) / max(1, len(series)) * 12, 1)
            if b.built_up_area:
                res["actual_per_m2"] = round(res["actual_annual"] / b.built_up_area, 2); res["typical_per_m2"] = round(res["typical_year"] / b.built_up_area, 2)
        return dict(kind=kind, unit=k["unit"], base_temperatures_c=dict(heating=WX.HDD_BASE, cooling=WX.CDD_BASE), typical_year_degree_days={a: round(v) for a, v in typ.items()},
                    monthly=[dict(month=x["month"], value=x["value"], **{c: mdd.get(x["month"], {}).get(c) for c in ("hdd", "cdd")}) for x in series], result=res,
                    note="Weather from the Open-Meteo archive (open data). The model is indicative: it needs at least 8 complete months and a clear temperature response.")
    @app.post("/buildings/{bid}/consumption/record-indicators")
    def record_measured(bid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); b = get_b(s, u, bid); sm, _ = consumption(s, b, 12)
        ind = MT.indicators(sm, b.built_up_area)
        if not ind: raise HTTPException(409, "not enough meter coverage (need 90% of the last 12 months for electricity, and any other energy meters)" + "; " + "; ".join(sm.get("notes", [])))
        out = {}; period = f"{sm['window']['start']}..{sm['window']['end']}"
        for k, inp in ind.items():
            v, unit, method = SIMPLE[k](**inp)
            s.add(CalcResult(building_id=b.id, indicator=k, value=v, unit=unit, basis="measured", inputs=inp, method=method + " (from meter readings)", period=period)); out[k] = round(v, 2)
        log(s, u.email, "calc.measured", f"building:{b.id}", {"period": period, **out}); s.commit(); return {"period": period, "recorded": out}
    # ---- BMS / IoT feeds and alerts ----
    ALERT_KINDS = {"no_data": "hours without data", "daily_max": "units per day", "daily_spike": "multiple of the 14-day median"}
    class KeyIn(BaseModel): name: Name
    @app.post("/buildings/{bid}/ingest-keys")
    def mk_ingest_key(bid: int, i: KeyIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid); k, prefix, h = MT.new_key()
        x = IngestKey(building_id=bid, name=i.name, prefix=prefix, key_hash=h, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "ingest_key.create", f"building:{bid}", {"key_id": x.id, "name": i.name}); s.commit()
        return {"id": x.id, "key": k, "note": "store this key now; it cannot be shown again"}
    @app.get("/buildings/{bid}/ingest-keys")
    def list_ingest_keys(bid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        return [dict(id=k.id, name=k.name, prefix=k.prefix, revoked=k.revoked, last_used=str(k.last_used) if k.last_used else None) for k in s.query(IngestKey).filter_by(building_id=bid).order_by(IngestKey.id)]
    @app.delete("/ingest-keys/{kid}")
    def revoke_ingest_key(kid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); k = s.get(IngestKey, kid)
        if not k: raise HTTPException(404, "not found")
        get_b(s, u, k.building_id); k.revoked = True; log(s, u.email, "ingest_key.revoke", f"building:{k.building_id}", {"key_id": kid}); s.commit(); return {"ok": True}

    def day_values(s, mid):
        out = {}
        for r in s.query(MeterReading).filter_by(meter_id=mid):
            if r.period_start == r.period_end: out[dt.date.fromisoformat(r.period_start)] = r.value
        return out
    def raise_alert(s, rule, m, day_key, text):
        from sqlalchemy.exc import IntegrityError
        b = s.get(Building, rule.building_id); key = f"{rule.id}:{m.id}:{day_key}"
        try:
            with s.begin_nested(): s.add(Alert(rule_id=rule.id, building_id=rule.building_id, meter_id=m.id, message=text, dedupe=key)); s.flush()
        except IntegrityError: return 0
        for x in audience(s, b): notify(s, x.id, "meter_alert", f"{b.name}: {text}", f"building:{b.id}", f"alert:{key}:{x.id}")
        return 1
    def evaluate_alerts(s, building_id, now_utc=None, kinds=("daily_max", "daily_spike", "no_data")):
        now_utc = now_utc or MT.utcnow(); raised = 0
        for rule in s.query(AlertRule).filter_by(building_id=building_id, active=True):
            if rule.kind not in kinds: continue
            ms = [s.get(Meter, rule.meter_id)] if rule.meter_id else s.query(Meter).filter_by(building_id=building_id, active=True).all()
            for m in [x for x in ms if x and x.active]:
                if rule.kind == "no_data":
                    last = s.query(MeterSample.ts).filter_by(meter_id=m.id).order_by(MeterSample.ts.desc()).first()
                    if not last: continue
                    age = (now_utc - dt.datetime.fromisoformat(last[0])).total_seconds() / 3600
                    if age > rule.threshold: raised += raise_alert(s, rule, m, last[0], f"no data from meter {m.name} for {int(age)} hours (last sample {last[0]}Z)")
                    continue
                days = day_values(s, m.id)
                for day in sorted(days)[-2:]:
                    v = days[day]
                    if rule.kind == "daily_max" and v > rule.threshold: raised += raise_alert(s, rule, m, day.isoformat(), f"meter {m.name} used {round(v,1)} {m.unit} on {day}, above the limit of {rule.threshold}")
                    if rule.kind == "daily_spike":
                        med, n = MT.median_prev(days, day)
                        if med and n >= 5 and v > rule.threshold * med: raised += raise_alert(s, rule, m, day.isoformat(), f"meter {m.name} used {round(v,1)} {m.unit} on {day}, {round(v/med,1)}x its usual {round(med,1)}")
        return raised
    def resolve_no_data(s, m):
        for a in s.query(Alert).join(AlertRule, Alert.rule_id == AlertRule.id).filter(Alert.meter_id == m.id, Alert.status == "open", AlertRule.kind == "no_data"): a.status = "resolved"
    class SampleIn(BaseModel): meter: str | int; ts: str; value: float
    class SamplesIn(BaseModel): samples: list[SampleIn]
    @app.post("/ingest/samples")
    def ingest(i: SamplesIn, x_ingest_key: str | None = Header(None), s=Depends(db)):
        """Machine endpoint for a BMS / IoT gateway. Authenticated by a per-building key, not a user. Idempotent: the same (meter, timestamp) replaces its value."""
        set_ctx(s, "system")
        k = s.query(IngestKey).filter_by(key_hash=MT.hash_key(x_ingest_key)).first() if x_ingest_key else None
        if not k or k.revoked: raise HTTPException(401, "invalid ingest key")
        if not i.samples: raise HTTPException(422, "no samples")
        if len(i.samples) > MT.MAX_BATCH: raise HTTPException(413, f"at most {MT.MAX_BATCH} samples per request")
        meters = s.query(Meter).filter_by(building_id=k.building_id, active=True).all()
        by_name = {m.name: m for m in meters}; by_id = {m.id: m for m in meters}; rows = []; errors = []
        for n, x in enumerate(i.samples):
            m = by_id.get(x.meter) if isinstance(x.meter, int) else (by_name.get(x.meter) or (by_id.get(int(x.meter)) if str(x.meter).isdigit() else None))
            try:
                if not m: raise MT.MeterError(f"unknown or retired meter {x.meter!r} for this building")
                if x.value < 0 or x.value != x.value or x.value == float("inf"): raise MT.MeterError("value must be zero or more")
                rows.append((m, MT.parse_ts(x.ts), x.value))
            except MT.MeterError as e: errors.append(dict(index=n, error=str(e)))
        if errors: raise HTTPException(422, dict(message="no samples stored; fix and resend", errors=errors[:50], error_count=len(errors)))
        touched = {}
        for m, ts, v in rows:
            ex = s.query(MeterSample).filter_by(meter_id=m.id, ts=ts).first()
            if ex: ex.value = v
            else: s.add(MeterSample(meter_id=m.id, ts=ts, value=v))
            touched.setdefault(m.id, set()).add(ts[:10])
        s.flush(); skipped = []
        for mid, days in touched.items():
            for day in sorted(days):
                clash = [r for r in s.query(MeterReading).filter_by(meter_id=mid) if r.origin != "feed" and r.period_start <= day <= r.period_end]
                if clash: skipped.append(dict(meter_id=mid, day=day, reason="a manual reading already covers this day")); continue
                total = sum(v for (v,) in s.query(MeterSample.value).filter(MeterSample.meter_id == mid, MeterSample.ts >= day + "T00:00:00", MeterSample.ts <= day + "T23:59:59"))
                s.query(MeterReading).filter_by(meter_id=mid, origin="feed", period_start=day).delete()
                s.add(MeterReading(meter_id=mid, period_start=day, period_end=day, value=total, quality="actual", origin="feed", entered_by=f"ingest:{k.id}", note="rolled up from interval samples"))
            resolve_no_data(s, by_id[mid])
        k.last_used = now(); alerts = evaluate_alerts(s, k.building_id, kinds=("daily_max", "daily_spike")); s.commit()
        return {"accepted": len(rows), "days_updated": sum(len(d) for d in touched.values()) - len(skipped), "skipped": skipped, "alerts_raised": alerts}
    @app.get("/meters/{mid}/samples")
    def get_samples(mid: int, limit: int = 100, u=Depends(user), s=Depends(db)):
        get_meter(s, u, mid)
        return [dict(ts=x.ts, value=x.value) for x in s.query(MeterSample).filter_by(meter_id=mid).order_by(MeterSample.ts.desc()).limit(min(max(limit, 1), 1000))]
    class RuleIn(BaseModel): kind: str; threshold: float; meter_id: int | None = None
    @app.post("/buildings/{bid}/alert-rules")
    def add_rule(bid: int, i: RuleIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        if i.kind not in ALERT_KINDS: raise HTTPException(422, f"kind must be one of {sorted(ALERT_KINDS)}")
        if i.threshold <= 0: raise HTTPException(422, "threshold must be positive")
        if i.meter_id is not None:
            m = s.get(Meter, i.meter_id)
            if not m or m.building_id != bid: raise HTTPException(422, "meter does not belong to this building")
        r = AlertRule(building_id=bid, meter_id=i.meter_id, kind=i.kind, threshold=i.threshold); s.add(r); s.flush()
        log(s, u.email, "alert_rule.create", f"building:{bid}", {"kind": i.kind, "threshold": i.threshold}); s.commit(); return {"id": r.id}
    @app.get("/buildings/{bid}/alert-rules")
    def list_rules(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [dict(id=r.id, kind=r.kind, threshold=r.threshold, meter_id=r.meter_id, active=r.active, unit=ALERT_KINDS[r.kind]) for r in s.query(AlertRule).filter_by(building_id=bid).order_by(AlertRule.id)]
    @app.delete("/alert-rules/{rid}")
    def del_rule(rid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); r = s.get(AlertRule, rid)
        if not r: raise HTTPException(404, "not found")
        get_b(s, u, r.building_id); r.active = False; log(s, u.email, "alert_rule.disable", f"building:{r.building_id}", {"rule": rid}); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/alerts")
    def list_alerts(bid: int, status: str | None = None, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); q = s.query(Alert).filter_by(building_id=bid)
        if status: q = q.filter_by(status=status)
        return [dict(id=a.id, rule_id=a.rule_id, meter_id=a.meter_id, message=a.message, raised=str(a.raised), status=a.status) for a in q.order_by(Alert.id.desc()).limit(200)]
    @app.post("/alerts/{aid}/resolve")
    def resolve_alert(aid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); a = s.get(Alert, aid)
        if not a: raise HTTPException(404, "not found")
        get_b(s, u, a.building_id); a.status = "resolved"; log(s, u.email, "alert.resolve", f"building:{a.building_id}", {"alert": aid}); s.commit(); return {"ok": True}
    def job_alerts(s, nw=None):
        n = sum(evaluate_alerts(s, bid, nw) for (bid,) in s.query(AlertRule.building_id).filter_by(active=True).distinct().all()); s.commit(); return {"alerts_raised": n}
    @app.post("/admin/run-alerts")
    def run_alerts(now_utc: str | None = None, u=Depends(user), s=Depends(db)):
        """Cron-style sweep (e.g. every 15 minutes): catches silent meters, which no incoming request would reveal."""
        need(u, "admin")
        try: nw = dt.datetime.fromisoformat(now_utc) if now_utc else None
        except ValueError: raise HTTPException(422, "now_utc must be ISO 8601")
        return job_alerts(s, nw)
    # ---- IEQ sensors ----
    from . import ieq as IQ
    class SensorIn(BaseModel): name: Name; kind: str; zone: str | None = None; floor: int | None = None
    def get_sensor(s, u, sid, write=False):
        x = s.get(Sensor, sid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id)
        if write: need(u, *OPS)
        return x
    @app.post("/buildings/{bid}/sensors")
    def add_sensor(bid: int, i: SensorIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        if i.kind not in IQ.KINDS: raise HTTPException(422, f"kind must be one of {sorted(IQ.KINDS)}")
        if s.query(Sensor).filter_by(building_id=bid, name=i.name).first(): raise HTTPException(409, "a sensor with this name already exists")
        x = Sensor(building_id=bid, name=i.name, kind=i.kind, zone=i.zone, floor=i.floor); s.add(x); s.flush()
        log(s, u.email, "sensor.create", f"sensor:{x.id}", {"building": bid, "kind": i.kind}); s.commit(); return {"id": x.id, "unit": IQ.KINDS[i.kind][0]}
    @app.get("/buildings/{bid}/sensors")
    def list_sensors(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); out = []
        for x in s.query(Sensor).filter_by(building_id=bid).order_by(Sensor.id):
            n = s.query(SensorSample).filter_by(sensor_id=x.id).count(); last = s.query(SensorSample.ts).filter_by(sensor_id=x.id).order_by(SensorSample.ts.desc()).first()
            out.append(dict(id=x.id, name=x.name, kind=x.kind, unit=IQ.KINDS[x.kind][0], zone=x.zone, floor=x.floor, active=x.active, samples=n, last_ts=last[0] if last else None))
        return out
    @app.post("/sensors/{sid}/retire")
    def retire_sensor(sid: int, u=Depends(user), s=Depends(db)):
        x = get_sensor(s, u, sid, True); x.active = False; log(s, u.email, "sensor.retire", f"sensor:{sid}"); s.commit(); return {"ok": True}
    def store_sensor_samples(s, x, rows):
        """rows: list of (ts, value) already validated. Same (sensor, ts) replaces the earlier value."""
        have = {r.ts: r for r in s.query(SensorSample).filter(SensorSample.sensor_id == x.id, SensorSample.ts.in_([t for t, _ in rows]))} if rows else {}
        for ts, v in rows:
            if ts in have: have[ts].value = v      # also the same instant twice inside one batch: the later value wins
            else: have[ts] = SensorSample(sensor_id=x.id, ts=ts, value=v); s.add(have[ts])
    class SSample(BaseModel): ts: str; value: float
    class SSamples(BaseModel): samples: list[SSample]
    @app.post("/sensors/{sid}/samples")
    def add_sensor_samples(sid: int, i: SSamples, u=Depends(user), s=Depends(db)):
        x = get_sensor(s, u, sid, True)
        if not x.active: raise HTTPException(409, "sensor is retired")
        if not i.samples or len(i.samples) > MT.MAX_BATCH: raise HTTPException(422, f"send 1..{MT.MAX_BATCH} samples")
        try: rows = [(MT.parse_ts(a.ts), a.value) for a in i.samples]; [IQ.check_value(x.kind, v) for _, v in rows]
        except MT.MeterError as e: raise HTTPException(422, str(e))
        store_sensor_samples(s, x, rows); log(s, u.email, "sensor.samples", f"sensor:{sid}", {"count": len(rows)}); s.commit(); return {"accepted": len(rows)}
    @app.post("/sensors/{sid}/samples/csv")
    def add_sensor_csv(sid: int, i: CsvIn, u=Depends(user), s=Depends(db)):
        x = get_sensor(s, u, sid, True)
        import csv as _csv, io as _io
        rd = _csv.DictReader(_io.StringIO(i.csv.strip())); rows = []
        if not rd.fieldnames or not {"ts", "value"} <= {f.strip() for f in rd.fieldnames}: raise HTTPException(422, "CSV needs columns ts,value")
        try:
            for n, r in enumerate(rd, start=2):
                try: v = float(r["value"]); IQ.check_value(x.kind, v); rows.append((MT.parse_ts(r["ts"].strip()), v))
                except MT.MeterError as e: raise MT.MeterError(f"line {n}: {e}")
                except (ValueError, TypeError, KeyError): raise MT.MeterError(f"line {n}: value is not a number")
        except MT.MeterError as e: raise HTTPException(422, str(e))
        if not rows or len(rows) > 50000: raise HTTPException(422, "send 1..50000 rows")
        store_sensor_samples(s, x, rows); log(s, u.email, "sensor.samples", f"sensor:{sid}", {"count": len(rows), "csv": True}); s.commit(); return {"accepted": len(rows)}
    @app.get("/sensors/{sid}/samples")
    def get_sensor_samples(sid: int, limit: int = 100, u=Depends(user), s=Depends(db)):
        get_sensor(s, u, sid)
        return [dict(ts=r.ts, value=r.value) for r in s.query(SensorSample).filter_by(sensor_id=sid).order_by(SensorSample.ts.desc()).limit(min(max(limit, 1), 5000))]
    class ISample(BaseModel): sensor: str | int; ts: str; value: float
    class ISamples(BaseModel): samples: list[ISample]
    @app.post("/ingest/ieq")
    def ingest_ieq(i: ISamples, x_ingest_key: str | None = Header(None), s=Depends(db)):
        """Same per-building key as /ingest/samples. Unlike meter data, a bad reading is rejected on its own (sensors glitch) and the rest are stored."""
        set_ctx(s, "system")
        k = s.query(IngestKey).filter_by(key_hash=MT.hash_key(x_ingest_key)).first() if x_ingest_key else None
        if not k or k.revoked: raise HTTPException(401, "invalid ingest key")
        if not i.samples: raise HTTPException(422, "no samples")
        if len(i.samples) > MT.MAX_BATCH: raise HTTPException(413, f"at most {MT.MAX_BATCH} samples per request")
        sens = s.query(Sensor).filter_by(building_id=k.building_id, active=True).all(); by_name = {x.name: x for x in sens}; by_id = {x.id: x for x in sens}
        good = {}; rejected = []
        for n, a in enumerate(i.samples):
            x = by_id.get(a.sensor) if isinstance(a.sensor, int) else (by_name.get(a.sensor) or (by_id.get(int(a.sensor)) if str(a.sensor).isdigit() else None))
            try:
                if not x: raise MT.MeterError(f"unknown or retired sensor {a.sensor!r} for this building")
                IQ.check_value(x.kind, a.value); good.setdefault(x.id, []).append((MT.parse_ts(a.ts), a.value))
            except MT.MeterError as e: rejected.append(dict(index=n, error=str(e)))
        for sid_, rows in good.items(): store_sensor_samples(s, by_id[sid_], rows)
        k.last_used = now(); s.commit(); return {"accepted": sum(len(r) for r in good.values()), "rejected": rejected[:50], "rejected_count": len(rejected)}
    class PointIn(BaseModel):
        name: str; protocol: str = "bacnet"; device_id: int | None = None; object_type: str | None = None; object_instance: int | None = None; address: str | None = None
        target_kind: str; target: str | int; source_unit: str; poll_seconds: int = 300; min_valid: float | None = None; max_valid: float | None = None
    def point_target(s, bid, kind, ref):
        M = Meter if kind == "meter" else Sensor
        rows = s.query(M).filter_by(building_id=bid, active=True).all()
        return next((r for r in rows if r.id == ref or r.name == ref or str(r.id) == str(ref)), None)
    def point_json(s, x):
        t = s.get(Meter if x.target_kind == "meter" else Sensor, x.target_id)
        return {"id": x.id, "name": x.name, "protocol": x.protocol, "device_id": x.device_id, "object_type": x.object_type, "object_instance": x.object_instance, "address": x.address,
                "target_kind": x.target_kind, "target_id": x.target_id, "target_name": t.name if t else None, "source_unit": x.source_unit, "platform_unit": BMS.UNITS[BMS.unit_key(x.source_unit)][0],
                "poll_seconds": x.poll_seconds, "min_valid": x.min_valid, "max_valid": x.max_valid, "active": x.active}
    @app.post("/buildings/{bid}/bms-points")
    def add_point(bid: int, i: PointIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid); d = i.model_dump()
        try: BMS.validate_point(d)
        except BMS.BmsError as e: raise HTTPException(422, str(e))
        t = point_target(s, bid, i.target_kind, i.target)
        if not t: raise HTTPException(422, f"no active {i.target_kind} {i.target!r} in this building")
        if i.protocol == "bacnet" and s.query(BmsPoint).filter_by(building_id=bid, protocol="bacnet", device_id=i.device_id, object_type=i.object_type, object_instance=i.object_instance, active=True).first():
            raise HTTPException(409, "that BACnet object is already mapped; retire the existing point first")
        x = BmsPoint(building_id=bid, name=i.name.strip(), protocol=i.protocol, device_id=i.device_id, object_type=i.object_type, object_instance=i.object_instance, address=i.address, target_kind=i.target_kind,
                     target_id=t.id, source_unit=i.source_unit, poll_seconds=i.poll_seconds, min_valid=i.min_valid, max_valid=i.max_valid, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "bms_point.add", f"building:{bid}", {"id": x.id, "name": x.name}); s.commit(); return point_json(s, x)
    @app.delete("/bms-points/{pid}")
    def retire_point(pid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); x = s.get(BmsPoint, pid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id); x.active = False; log(s, u.email, "bms_point.retire", f"building:{x.building_id}", {"id": pid}); s.commit(); return {"ok": True}
    @app.get("/ingest/config")
    def gateway_config(x_ingest_key: str | None = Header(None), s=Depends(db)):
        """What a gateway polls: the active points of the key's building. Same per-building key as the ingest endpoints."""
        set_ctx(s, "system")
        k = s.query(IngestKey).filter_by(key_hash=MT.hash_key(x_ingest_key)).first() if x_ingest_key else None
        if not k or k.revoked: raise HTTPException(401, "invalid ingest key")
        k.last_used = now(); s.commit()
        return {"building_id": k.building_id, "points": [point_json(s, x) for x in s.query(BmsPoint).filter_by(building_id=k.building_id, active=True).order_by(BmsPoint.id)]}
    @app.get("/buildings/{bid}/connectivity")
    def connectivity(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); now_ = MT.utcnow(); out = []
        for x in s.query(BmsPoint).filter_by(building_id=bid).order_by(BmsPoint.id):
            S = MeterSample if x.target_kind == "meter" else SensorSample; col = S.meter_id if x.target_kind == "meter" else S.sensor_id
            last = s.query(S.ts, S.value).filter(col == x.target_id).order_by(S.ts.desc()).first()
            st = BMS.point_state(x.active, x.poll_seconds, last[0] if last else None, now_, last[1] if last else None, x.min_valid, x.max_valid)
            j = point_json(s, x); j.update(state=st, last_ts=last[0] if last else None, last_value=last[1] if last else None); out.append(j)
        r = BMS.summarise([p["state"] for p in out]); r["building"] = {"id": b.id, "name": b.name}; r["points_detail"] = out
        r["note"] = "Staleness is measured against the last stored sample; a point is stale after 3 missed poll intervals. A gateway that has not been tested against your devices proves nothing about them."
        return r
    class LimitIn(BaseModel): kind: str; min_value: float | None = None; max_value: float | None = None; basis: str | None = None
    @app.put("/buildings/{bid}/ieq-limits")
    def set_limit(bid: int, i: LimitIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        if i.kind not in IQ.KINDS: raise HTTPException(422, f"kind must be one of {sorted(IQ.KINDS)}")
        if i.min_value is None and i.max_value is None: raise HTTPException(422, "give min_value, max_value or both")
        if None not in (i.min_value, i.max_value) and i.min_value >= i.max_value: raise HTTPException(422, "min_value must be below max_value")
        x = s.query(IeqLimit).filter_by(building_id=bid, kind=i.kind).first() or IeqLimit(building_id=bid, kind=i.kind)
        x.min_value, x.max_value, x.basis = i.min_value, i.max_value, i.basis; s.add(x)
        log(s, u.email, "ieq_limit.set", f"building:{bid}", {"kind": i.kind, "min": i.min_value, "max": i.max_value}); s.commit(); return {"ok": True}
    def limits_for(s, bid):
        ov = {x.kind: x for x in s.query(IeqLimit).filter_by(building_id=bid)}
        return {k: dict(unit=v[0], min=IQ.band(k, ov.get(k))[0], max=IQ.band(k, ov.get(k))[1], basis=(ov[k].basis if k in ov else v[3]), custom=k in ov) for k, v in IQ.KINDS.items()}, ov
    @app.get("/buildings/{bid}/ieq-limits")
    def get_limits(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return limits_for(s, bid)[0]
    def ieq_summary(s, b, days, hours):
        lim, ov = limits_for(s, b.id)
        since = (MT.utcnow() - dt.timedelta(days=days)).isoformat(timespec="seconds"); sensors = []; by_kind = {}
        for x in s.query(Sensor).filter_by(building_id=b.id, active=True).order_by(Sensor.id):
            rows = [(r.ts, r.value) for r in s.query(SensorSample).filter(SensorSample.sensor_id == x.id, SensorSample.ts >= since).order_by(SensorSample.ts)]
            sm = IQ.summarise(x, rows, IQ.band(x.kind, ov.get(x.kind)), hours); sensors.append(sm)
            if sm["samples"]: by_kind.setdefault(x.kind, []).append(sm)
        kinds = {k: dict(unit=IQ.KINDS[k][0], sensors=len(v), samples=sum(x["samples"] for x in v),
                         within_limits_pct=round(sum(x["within_limits_pct"] * x["samples"] for x in v) / sum(x["samples"] for x in v), 1),
                         worst_sensor=min(v, key=lambda x: x["within_limits_pct"])["name"], limit=lim[k]) for k, v in by_kind.items()}
        return dict(window=dict(days=days, since=since, hours_utc=list(hours)), kinds=kinds, sensors=sensors)
    from . import twin as TW
    @app.get("/buildings/{bid}/twin")
    def building_twin(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); lim, ov = limits_for(s, bid); now_ = MT.utcnow()
        floors = [dict(level=f.level, label=f.label, area=f.area, use=f.use) for f in s.query(BuildingFloor).filter_by(building_id=bid)]
        sens = [dict(id=x.id, name=x.name, kind=x.kind, zone=x.zone, floor=x.floor, unit=IQ.KINDS[x.kind][0]) for x in s.query(Sensor).filter_by(building_id=bid, active=True).order_by(Sensor.id)]
        latest = {}
        for x in sens:
            r = s.query(SensorSample).filter_by(sensor_id=x["id"]).order_by(SensorSample.ts.desc()).first()
            if r: latest[x["id"]] = (r.ts, r.value)
        bands = {k: IQ.band(k, ov.get(k)) for k in IQ.KINDS}
        alerts = [dict(id=a.id, message=a.message, raised=str(a.raised)) for a in s.query(Alert).filter_by(building_id=bid, status="open").order_by(Alert.id.desc()).limit(10)]
        en = []
        for m in s.query(Meter).filter_by(building_id=bid, active=True, kind="electricity"):
            days = {}
            for r in s.query(MeterReading).filter_by(meter_id=m.id):
                if r.period_start == r.period_end: days[dt.date.fromisoformat(r.period_start)] = days.get(dt.date.fromisoformat(r.period_start), 0) + r.value
            if days:
                d = max(days); typ, n = MT.median_prev(days, d)
                en.append(dict(meter=m.name, kind=m.kind, unit=m.unit or "kWh", latest_day=d.isoformat(), value=round(days[d], 2), typical=round(typ, 2) if typ and n >= 5 else None))
        ncs = s.query(NonConformance).filter(NonConformance.building_id == bid, NonConformance.status != "Verified closed").count()
        return dict(building=b.name, **TW.build(floors, sens, latest, bands, now_, alerts, en, ncs))
    def parse_hours(f, t):
        if not (0 <= f < t <= 24): raise HTTPException(422, "need 0 <= from_hour < to_hour <= 24 (UTC)")
        return (f, t)
    @app.get("/buildings/{bid}/ieq")
    def ieq(bid: int, days: int = 30, from_hour: int = 0, to_hour: int = 24, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        if not 1 <= days <= 90: raise HTTPException(422, "days must be 1..90")
        return ieq_summary(s, b, days, parse_hours(from_hour, to_hour))
    @app.post("/buildings/{bid}/ieq/record")
    def ieq_record(bid: int, days: int = 30, from_hour: int = 0, to_hour: int = 24, u=Depends(user), s=Depends(db)):
        """Save the share of time within limits per sensor kind as measured results, so assessors can cite them."""
        need(u, *OPS); b = get_b(s, u, bid)
        if not 1 <= days <= 90: raise HTTPException(422, "days must be 1..90")
        r = ieq_summary(s, b, days, parse_hours(from_hour, to_hour))
        if not r["kinds"]: raise HTTPException(409, "no sensor data in this window")
        period = f"last {days} days to {MT.utcnow().date().isoformat()}"; out = {}
        for k, v in r["kinds"].items():
            s.add(CalcResult(building_id=b.id, indicator=f"ieq_{k}_within_limits", value=v["within_limits_pct"], unit="%", basis="measured", period=period,
                             inputs=dict(limit=v["limit"], samples=v["samples"], sensors=v["sensors"], hours_utc=r["window"]["hours_utc"]), method="share of valid samples inside the configured band")); out[k] = v["within_limits_pct"]
        log(s, u.email, "calc.ieq", f"building:{b.id}", {"period": period, **out}); s.commit(); return {"period": period, "recorded": out}
    # ---- occupant comfort surveys ----
    from . import comfort as CF
    class SurveyIn(BaseModel): title: str; zones: list[str] | None = None; min_responses: int = 10
    def survey_of(s, u, sid, write=False):
        x = s.get(Survey, sid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id); return x
    def survey_json(x, n=None): return {"id": x.id, "title": x.title, "status": x.status, "zones": x.zones, "min_responses": x.min_responses, "responses": n, "link": f"/s/{x.token}", "created": str(x.created)}
    @app.post("/buildings/{bid}/surveys")
    def add_survey(bid: int, i: SurveyIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        if not i.title.strip(): raise HTTPException(422, "a title is required")
        if not 3 <= i.min_responses <= 1000: raise HTTPException(422, "minimum responses must be between 3 and 1000")
        zones = [z.strip() for z in (i.zones or []) if z.strip()] or None
        if zones and (len(zones) > 50 or len(set(zones)) != len(zones)): raise HTTPException(422, "zones must be unique, at most 50")
        x = Survey(building_id=bid, title=i.title.strip(), token=secrets.token_urlsafe(12), zones=zones, min_responses=i.min_responses, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "survey.create", f"building:{bid}", {"id": x.id}); s.commit(); return survey_json(x, 0)
    @app.get("/buildings/{bid}/surveys")
    def list_surveys(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [survey_json(x, s.query(SurveyResponse).filter_by(survey_id=x.id).count()) for x in s.query(Survey).filter_by(building_id=bid).order_by(Survey.id.desc())]
    class SurveyState(BaseModel): status: str
    @app.put("/surveys/{sid}")
    def set_survey(sid: int, i: SurveyState, u=Depends(user), s=Depends(db)):
        need(u, *OPS); x = survey_of(s, u, sid)
        if i.status not in ("open", "closed"): raise HTTPException(422, "status must be open or closed")
        x.status = i.status; log(s, u.email, "survey.status", f"building:{x.building_id}", {"id": sid, "status": i.status}); s.commit(); return survey_json(x)
    def survey_rows(s, sid): return s.query(SurveyResponse).filter_by(survey_id=sid).order_by(SurveyResponse.id).all()
    @app.get("/surveys/{sid}/results")
    def survey_results(sid: int, u=Depends(user), s=Depends(db)):
        x = survey_of(s, u, sid); rows = survey_rows(s, sid); r = CF.results(rows, x.min_responses); r["survey"] = survey_json(x, len(rows))
        r["comments"] = [{"zone": y.zone, "comment": y.comment, "at": str(y.created)} for y in rows if y.comment] if u.role in OPS + ("assessor", "authority", "reviewer") else []
        return r
    @app.post("/surveys/{sid}/record")
    def record_survey(sid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); x = survey_of(s, u, sid); r = CF.results(survey_rows(s, sid), x.min_responses)
        if not r["valid"]: raise HTTPException(409, f"only {r['responses']} of the {x.min_responses} responses needed so far")
        b = s.get(Building, x.building_id); per = f"survey {x.id}: {x.title}"
        s.add(CalcResult(building_id=b.id, indicator="occupant_satisfaction", value=r["satisfaction_pct"], unit="%", basis="measured", period=per,
                         inputs={"responses": r["responses"], "question": "overall", "satisfied_from": CF.SATISFIED_FROM}, method="share of occupants scoring overall satisfaction 5-7 on a 7-point scale"))
        log(s, u.email, "calc.survey", f"building:{b.id}", {"survey": sid, "pct": r["satisfaction_pct"]}); s.commit(); return {"recorded": {"occupant_satisfaction": r["satisfaction_pct"]}, "period": per}
    # public, no sign-in: occupants answer through the survey link
    def public_survey(s, token):
        set_ctx(s, "system"); x = s.query(Survey).filter_by(token=token).first()
        if not x: raise HTTPException(404, "survey not found")
        return x
    @app.get("/s/{token}/info")
    def survey_info(token: str, s=Depends(db)):
        x = public_survey(s, token); b = s.get(Building, x.building_id)
        return {"title": x.title, "building": b.name, "open": x.status == "open", "zones": x.zones, "questions": CF.QUESTIONS, "scale": {"min": CF.SCALE[0], "max": CF.SCALE[1], "low": "very dissatisfied", "high": "very satisfied"}}
    class RespIn(BaseModel): scores: dict[str, int]; zone: str | None = None; comment: str | None = None
    @app.post("/s/{token}/responses")
    def survey_answer(token: str, i: RespIn, request: Request, s=Depends(db)):
        x = public_survey(s, token)
        if x.status != "open": raise HTTPException(409, "this survey is closed")
        try: CF.validate_response(i.scores, i.comment, i.zone, x.zones)
        except ValueError as e: raise HTTPException(422, str(e))
        ch = hashlib.sha256(f"{x.id}|{client_ip(request)}".encode()).hexdigest()[:24]
        recent = s.query(SurveyResponse).filter(SurveyResponse.survey_id == x.id, SurveyResponse.client == ch, SurveyResponse.created > dt.datetime.utcnow() - dt.timedelta(hours=1)).count()
        if recent >= int(env("SURVEY_MAX_PER_HOUR", "10")): raise HTTPException(429, "too many responses from this connection; try again later")
        s.add(SurveyResponse(survey_id=x.id, zone=i.zone, scores=i.scores, comment=(i.comment or "").strip() or None, client=ch)); s.commit(); return {"ok": True, "thanks": "Your answers were recorded anonymously."}
    @app.get("/s/{token}", response_class=HTMLResponse)
    def survey_page(token: str):
        return (pathlib.Path(__file__).parent / "survey.html").read_text().replace("__TOKEN__", re.sub(r"[^A-Za-z0-9_-]", "", token))
    # ---- tenant portal ----
    TENANT_CATEGORIES = {"comfort": "Too hot, cold, stuffy or noisy", "lighting": "Lighting or glare", "water": "Leak or water waste", "energy": "Energy waste (lights or cooling left on)",
                         "waste": "Waste and recycling", "air_quality": "Air quality or odour", "idea": "A suggestion", "other": "Something else"}
    GREEN_TIPS = ["Switch off lights, screens and fans when you leave a room.", "Report dripping taps and leaks straight away: a drip can waste thousands of litres a year.",
                  "Use the recycling points and keep wet and dry waste apart.", "Open blinds for daylight before switching lights on.", "Choose stairs for one or two floors."]
    class PortalIn(BaseModel): enabled: bool = True; welcome: str | None = None; show_performance: bool = False
    def portal_json(x, b): return {"enabled": x.enabled, "welcome": x.welcome, "show_performance": x.show_performance, "link": f"/t/{x.token}", "building": b.name}
    @app.put("/buildings/{bid}/tenant-portal")
    def tenant_portal_put(bid: int, i: PortalIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); b = get_b(s, u, bid)
        if i.welcome and len(i.welcome) > 600: raise HTTPException(422, "welcome text up to 600 characters")
        x = s.query(TenantPortal).filter_by(building_id=bid).first()
        if not x: x = TenantPortal(building_id=bid, token=secrets.token_urlsafe(12), created_by=u.email); s.add(x)
        x.enabled = i.enabled; x.welcome = (i.welcome or "").strip() or None; x.show_performance = i.show_performance; s.flush()
        log(s, u.email, "tenantportal.put", f"building:{bid}", {"enabled": i.enabled}); s.commit(); return portal_json(x, b)
    @app.get("/buildings/{bid}/tenant-portal")
    def tenant_portal_get(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); x = s.query(TenantPortal).filter_by(building_id=bid).first()
        return {"configured": False, "categories": TENANT_CATEGORIES} if not x else {**portal_json(x, b), "configured": True, "categories": TENANT_CATEGORIES}
    def public_portal(s, token):
        set_ctx(s, "system"); x = s.query(TenantPortal).filter_by(token=token).first()
        if not x or not x.enabled: raise HTTPException(404, "this page is not available")
        return x
    @app.get("/t/{token}/info")
    def tenant_info(token: str, s=Depends(db)):
        x = public_portal(s, token); b = s.get(Building, x.building_id)
        cert = (s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.building_id == b.id, Certificate.status == "Active",
                Certificate.valid_until.is_(None) | (Certificate.valid_until >= dt.date.today().isoformat())).order_by(Certificate.id.desc()).first())      # never advertise a lapsed certificate
        out = {"building": b.name, "city": b.city, "welcome": x.welcome, "categories": TENANT_CATEGORIES, "tips": GREEN_TIPS,
               "certificate": {"rating": cert.rating, "valid_until": cert.valid_until} if cert else None, "performance": None, "survey": None}
        if x.show_performance:
            latest = {}
            for r in s.query(CalcResult).filter_by(building_id=b.id).order_by(CalcResult.id):
                if r.value is not None: latest[r.indicator] = r
            keep = {k: {"value": v.value, "unit": v.unit, "basis": v.basis} for k, v in latest.items() if k in ("eui", "water_intensity", "waste_diversion", "renewable_share", "occupant_satisfaction")}
            out["performance"] = keep or None
        sv = s.query(Survey).filter_by(building_id=b.id, status="open").order_by(Survey.id.desc()).first()
        if sv: out["survey"] = {"title": sv.title, "link": f"/s/{sv.token}"}
        return out
    class TenantReqIn(BaseModel): category: str; message: str; zone: str | None = None; contact: str | None = None
    @app.post("/t/{token}/requests")
    def tenant_request(token: str, i: TenantReqIn, request: Request, s=Depends(db)):
        x = public_portal(s, token)
        if i.category not in TENANT_CATEGORIES: raise HTTPException(422, f"category must be one of {list(TENANT_CATEGORIES)}")
        msg = i.message.strip()
        if not 10 <= len(msg) <= 1000: raise HTTPException(422, "please describe it in 10 to 1000 characters")
        zone = (i.zone or "").strip() or None; contact = (i.contact or "").strip() or None
        if zone and len(zone) > 60: raise HTTPException(422, "location up to 60 characters")
        if contact and len(contact) > 120: raise HTTPException(422, "contact up to 120 characters")
        ch = hashlib.sha256(f"t{x.id}|{client_ip(request)}".encode()).hexdigest()[:24]
        if s.query(TenantRequest).filter(TenantRequest.building_id == x.building_id, TenantRequest.client == ch, TenantRequest.created > dt.datetime.utcnow() - dt.timedelta(hours=1)).count() >= int(env("TENANT_MAX_PER_HOUR", "5")):
            raise HTTPException(429, "too many reports from this connection; try again later")
        r = TenantRequest(building_id=x.building_id, category=i.category, zone=zone, message=msg, contact=contact, client=ch); s.add(r); s.flush()
        b = s.get(Building, x.building_id)
        for usr in audience(s, b):
            if usr.role in OPS: notify(s, usr.id, "tenant_request", f"{b.name}: new occupant report ({TENANT_CATEGORIES[i.category]}){' in ' + zone if zone else ''}.", f"building:{b.id}", f"tenantreq:{r.id}:{usr.id}")
        s.commit(); return {"ok": True, "thanks": "Thank you. The building team has been told."}
    @app.get("/t/{token}", response_class=HTMLResponse)
    def tenant_page(token: str):
        return (pathlib.Path(__file__).parent / "tenant.html").read_text().replace("__TOKEN__", re.sub(r"[^A-Za-z0-9_-]", "", token))
    def treq_json(r): return {"id": r.id, "category": r.category, "zone": r.zone, "message": r.message, "contact": r.contact, "status": r.status, "note": r.note, "handled_by": r.handled_by, "created": str(r.created), "updated": str(r.updated) if r.updated else None}
    @app.get("/buildings/{bid}/tenant-requests")
    def tenant_requests(bid: int, status: str | None = None, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); q = s.query(TenantRequest).filter_by(building_id=bid)
        if status: q = q.filter_by(status=status)
        rows = q.order_by(TenantRequest.id.desc()).limit(200).all()
        return {"requests": [treq_json(r) for r in rows], "counts": {st: s.query(TenantRequest).filter_by(building_id=bid, status=st).count() for st in ("new", "acknowledged", "resolved")}}
    class TenantUpd(BaseModel): status: str; note: str | None = None
    @app.put("/tenant-requests/{rid}")
    def tenant_request_update(rid: int, i: TenantUpd, u=Depends(user), s=Depends(db)):
        need(u, *OPS); r = s.get(TenantRequest, rid)
        if not r: raise HTTPException(404)
        get_b(s, u, r.building_id)
        if i.status not in ("new", "acknowledged", "resolved"): raise HTTPException(422, "status must be new, acknowledged or resolved")
        if i.status == "resolved" and not (i.note or r.note or "").strip(): raise HTTPException(422, "say what was done before resolving")
        r.status = i.status; r.note = (i.note.strip() if i.note else r.note); r.handled_by = u.email; r.updated = now()
        log(s, u.email, "tenantreq.update", f"building:{r.building_id}", {"id": rid, "status": i.status}); s.commit(); return treq_json(r)
    # ---- recommendations ----
    from . import recommend as RC
    class MeasureIn(BaseModel):
        name: str; indicator: str; saving_pct: float; capex_per_m2: float | None = None; applies_categories: list[str] | None = None; source: str
    def measure_json(m): return {"id": m.id, "name": m.name, "indicator": m.indicator, "saving_pct": m.saving_pct, "capex_per_m2": m.capex_per_m2, "applies_categories": m.applies_categories, "source": m.source, "active": m.active}
    @app.post("/measures")
    def add_measure(i: MeasureIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        try: RC.validate_measure(i.model_dump())
        except RC.MeasureError as e: raise HTTPException(422, str(e))
        m = Measure(name=i.name.strip(), indicator=i.indicator, saving_pct=i.saving_pct, capex_per_m2=i.capex_per_m2, applies_categories=i.applies_categories or None, source=i.source.strip(), created_by=u.email)
        s.add(m); s.flush(); log(s, u.email, "measure.add", f"measure:{m.id}", {"name": m.name}); s.commit(); return {"id": m.id}
    @app.get("/measures")
    def list_measures(u=Depends(user), s=Depends(db)): return [measure_json(m) for m in s.query(Measure).order_by(Measure.id)]
    @app.put("/measures/{mid}/active")
    def measure_active(mid: int, active: bool, u=Depends(user), s=Depends(db)):
        need(u, "admin"); m = s.get(Measure, mid)
        if not m: raise HTTPException(404, "not found")
        m.active = active; log(s, u.email, "measure.active", f"measure:{mid}", {"active": active}); s.commit(); return measure_json(m)
    @app.get("/buildings/{bid}/recommendations")
    def recommendations(bid: int, rate: float | None = Query(None, allow_inf_nan=False, le=finite.MAX_ABS), u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        if rate is not None and rate <= 0: raise HTTPException(422, "rate must be above zero")
        latest = {}
        for r in s.query(CalcResult).filter_by(building_id=bid).order_by(CalcResult.id):
            if r.value is not None: latest[r.indicator] = (r.value, r.unit, r.basis)
        rate_src = "supplied" if rate is not None else None
        if rate is None:
            for tf in s.query(Tariff).filter_by(building_id=bid, kind="electricity").order_by(Tariff.effective_from.desc()).limit(1):
                if tf.slabs and not tf.tou_periods: rate = tf.slabs[-1].get("rate"); rate_src = f"tariff {tf.name} (top slab)"
        app_ = s.query(Application).filter_by(building_id=bid).order_by(Application.id.desc()).first(); gaps = None; nxt = None
        if app_:
            rep = AR.build(s, app_); gaps = RC.credit_gaps(rep["credits"]); sc = rep["score"]; nxt = sc["next_level_awarded"] if app_.status != "Draft" else sc["next_level_indicative"]
        return {"building": {"id": b.id, "name": b.name}, "application_id": app_.id if app_ else None, "next_level": nxt, "credit_opportunities": gaps or [],
                "measures": RC.measures_for(s.query(Measure).filter_by(active=True).all(), b, latest, rate), "energy_rate": rate, "energy_rate_source": rate_src,
                "notes": ["Measures come from the catalogue maintained by your administrator; each cites its source.", "Payback is simple (no discounting, maintenance or degradation)."] + ([] if rate else ["No energy price known: supply ?rate= or add an electricity tariff to see payback."])}
    # ---- fees and invoices (ADM-006) ----
    from . import fees as FE
    class FeeIn(BaseModel):
        name: str; framework_id: int | None = None; building_category: str | None = None; currency: str = "INR"; base_amount: float = 0; per_m2: float = 0; tax_pct: float = 0
    def fee_json(f): return {"id": f.id, "name": f.name, "framework_id": f.framework_id, "building_category": f.building_category, "currency": f.currency, "base_amount": f.base_amount, "per_m2": f.per_m2, "tax_pct": f.tax_pct, "active": f.active}
    @app.post("/fee-schedules")
    def add_fee(i: FeeIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        try: FE.validate_schedule(i.model_dump())
        except FE.FeeError as e: raise HTTPException(422, str(e))
        if i.framework_id and not s.get(Framework, i.framework_id): raise HTTPException(422, "unknown framework")
        f = FeeSchedule(name=i.name.strip(), framework_id=i.framework_id, building_category=i.building_category, currency=i.currency.strip().upper(), base_amount=i.base_amount, per_m2=i.per_m2, tax_pct=i.tax_pct, created_by=u.email)
        s.add(f); s.flush(); log(s, u.email, "fee.schedule.add", f"fee:{f.id}", {"name": f.name}); s.commit(); return {"id": f.id}
    @app.get("/fee-schedules")
    def list_fees(u=Depends(user), s=Depends(db)): return [fee_json(f) for f in s.query(FeeSchedule).order_by(FeeSchedule.id)]
    @app.put("/fee-schedules/{fid}/active")
    def fee_active(fid: int, active: bool, u=Depends(user), s=Depends(db)):
        need(u, "admin"); f = s.get(FeeSchedule, fid)
        if not f: raise HTTPException(404, "not found")
        f.active = active; log(s, u.email, "fee.schedule.active", f"fee:{fid}", {"active": active}); s.commit(); return fee_json(f)
    def inv_json(x): return {"id": x.id, "number": x.number, "application_id": x.application_id, "lines": x.lines, "subtotal": x.subtotal, "tax": x.tax, "total": x.total, "currency": x.currency, "status": x.status,
                             "issued": str(x.issued), "paid_at": str(x.paid_at) if x.paid_at else None, "payment_ref": x.payment_ref, "void_reason": x.void_reason}
    def raise_invoice(s, a, b):
        """Called on first submission: one invoice per application, from the most specific active schedule (none means no fee)."""
        def go():
            if s.query(Invoice).filter(Invoice.application_id == a.id, Invoice.status != "void").first(): return None
            v = s.get(FrameworkVersion, a.version_id); sch = FE.pick(s.query(FeeSchedule).all(), v.framework_id, b.category)
            if not sch: return None
            calc = FE.compute(sch, b.built_up_area or 0)
            if not calc["lines"]: return None
            x = Invoice(number="tmp", application_id=a.id, schedule_id=sch.id, status="issued", **calc); s.add(x); s.flush(); x.number = FE.number(x.id); s.flush(); return x
        x = as_system(s, go)
        if x: notify(s, a.applicant_id, "invoice", f"Invoice {x.number} for {x.currency} {x.total:,.2f} was issued for application #{a.id}.", f"invoice:{x.id}", f"invoice:{x.id}")
        return x
    def fee_gate(s, a):
        if os.environ.get("REQUIRE_FEE_BEFORE_REVIEW", "0") == "1":
            x = s.query(Invoice).filter(Invoice.application_id == a.id, Invoice.status == "issued").first()
            if x: raise HTTPException(402, f"invoice {x.number} is unpaid; review cannot start until the fee is recorded as paid")
    def inv_of(s, u, iid):
        x = s.get(Invoice, iid)
        if not x: raise HTTPException(404, "not found")
        get_app(s, x.application_id, u); return x
    @app.get("/applications/{aid}/invoices")
    def app_invoices(aid: int, u=Depends(user), s=Depends(db)):
        get_app(s, aid, u); return [inv_json(x) for x in s.query(Invoice).filter_by(application_id=aid).order_by(Invoice.id)]
    @app.get("/invoices")
    def all_invoices(status: str | None = None, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority"); q = s.query(Invoice).order_by(Invoice.id.desc())
        if status: q = q.filter(Invoice.status == status)
        rows = q.limit(500).all(); return {"invoices": [inv_json(x) for x in rows], "outstanding": round(sum(x.total for x in rows if x.status == "issued"), 2), "paid": round(sum(x.total for x in rows if x.status == "paid"), 2)}
    class PayIn(BaseModel): reference: str
    @app.post("/invoices/{iid}/pay")
    def pay_invoice(iid: int, i: PayIn, u=Depends(user), s=Depends(db)):
        need(u, "admin", "authority"); x = inv_of(s, u, iid)
        if x.status != "issued": raise HTTPException(409, f"invoice is {x.status}")
        if len(i.reference.strip()) < 3: raise HTTPException(422, "a payment reference is required")
        x.status, x.paid_at, x.payment_ref, x.recorded_by = "paid", dt.datetime.utcnow(), i.reference.strip(), u.email
        a = s.get(Application, x.application_id); log(s, u.email, "invoice.paid", f"app:{x.application_id}", {"invoice": x.number, "ref": x.payment_ref})
        notify(s, a.applicant_id, "invoice", f"Payment recorded for invoice {x.number}. Thank you.", f"invoice:{x.id}", f"invoice-paid:{x.id}"); s.commit(); return inv_json(x)
    @app.post("/invoices/{iid}/void")
    def void_invoice(iid: int, i: ReasonIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = inv_of(s, u, iid)
        if x.status == "paid": raise HTTPException(409, "a paid invoice cannot be voided")
        if x.status == "void": raise HTTPException(409, "already void")
        x.status, x.void_reason = "void", need_reason(i); log(s, u.email, "invoice.void", f"app:{x.application_id}", {"invoice": x.number, "reason": x.void_reason}); s.commit(); return inv_json(x)
    @app.get("/invoices/{iid}/pdf")
    def invoice_pdf(iid: int, u=Depends(user), s=Depends(db)):
        x = inv_of(s, u, iid); a = s.get(Application, x.application_id); b = s.get(Building, a.building_id); o = as_system(s, lambda: s.get(Org, b.org_id).name)
        return Response(FE.pdf(inv_json(x), b.name, o), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{x.number}.pdf"'})
    # ---- climate risk score and adaptation planning ----
    from . import resilience as RS
    from . import bms as BMS
    from . import riskmodel as RM
    class ActionIn(BaseModel): hazard: str; action: str; owner: str | None = None; due: str | None = None; cost: float | None = None; status: str = "planned"; note: str | None = None; reduction_steps: int | None = None
    def act_json(x): return {"id": x.id, "hazard": x.hazard, "action": x.action, "owner": x.owner, "due": x.due, "cost": x.cost, "status": x.status, "note": x.note, "reduction_steps": x.reduction_steps}
    def highest_levels(s, bid):
        hi = {}
        for r in s.query(ClimateIndicator).filter_by(building_id=bid):
            if r.hazard not in hi or LEVELS.index(r.level) > LEVELS.index(hi[r.hazard]): hi[r.hazard] = r.level
        return hi
    @app.get("/buildings/{bid}/resilience")
    def resilience(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); acts = s.query(AdaptationAction).filter_by(building_id=bid).order_by(AdaptationAction.id).all()
        r = RS.assess(highest_levels(s, bid), acts); r["actions"] = [act_json(x) for x in acts]; r["building"] = {"id": b.id, "name": b.name}; return r
    @app.post("/buildings/{bid}/adaptation-actions")
    def add_action(bid: int, i: ActionIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin", "assessor"); get_b(s, u, bid)
        try:
            RS.validate_action(i.model_dump())
            if i.reduction_steps is not None: RM.validate_steps(i.reduction_steps)
        except (RS.ResilienceError, RM.RiskError) as e: raise HTTPException(422, str(e))
        x = AdaptationAction(building_id=bid, hazard=i.hazard, action=i.action.strip(), owner=i.owner, due=i.due, cost=i.cost, status=i.status, note=i.note, reduction_steps=i.reduction_steps, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "adaptation.add", f"building:{bid}", {"id": x.id, "hazard": i.hazard}); s.commit(); return {"id": x.id}
    class ActionState(BaseModel): status: str; note: str | None = None; reduction_steps: int | None = None
    @app.put("/adaptation-actions/{xid}")
    def set_action(xid: int, i: ActionState, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin", "assessor"); x = s.get(AdaptationAction, xid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id)
        if i.status not in RS.STATUSES: raise HTTPException(422, f"status must be one of {RS.STATUSES}")
        if i.reduction_steps is not None:
            try: RM.validate_steps(i.reduction_steps)
            except RM.RiskError as e: raise HTTPException(422, str(e))
            x.reduction_steps = i.reduction_steps
        x.status = i.status
        if i.note is not None: x.note = i.note
        log(s, u.email, "adaptation.status", f"building:{x.building_id}", {"id": xid, "status": i.status}); s.commit(); return act_json(x)
    class RiskIn(BaseModel): consequence: int; rationale: str
    @app.put("/buildings/{bid}/risk-inputs/{hazard}")
    def set_risk_input(bid: int, hazard: str, i: RiskIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin", "assessor"); get_b(s, u, bid)
        if hazard not in RS.HAZARDS: raise HTTPException(422, f"hazard must be one of {RS.HAZARDS}")
        try: RM.validate_input(i.model_dump())
        except RM.RiskError as e: raise HTTPException(422, str(e))
        x = s.query(RiskInput).filter_by(building_id=bid, hazard=hazard).first()
        if x: x.consequence, x.rationale, x.set_by, x.updated = i.consequence, i.rationale.strip(), u.email, dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        else: s.add(RiskInput(building_id=bid, hazard=hazard, consequence=i.consequence, rationale=i.rationale.strip(), set_by=u.email))
        log(s, u.email, "risk.input", f"building:{bid}", {"hazard": hazard, "consequence": i.consequence}); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/climate-risk")
    def climate_risk(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); acts = s.query(AdaptationAction).filter_by(building_id=bid).all()
        cons = {r.hazard: (r.consequence, r.rationale) for r in s.query(RiskInput).filter_by(building_id=bid)}
        r = RM.assess(highest_levels(s, bid), cons, acts); r["building"] = {"id": b.id, "name": b.name}; return r
    # ---- peer benchmarking ----
    from . import benchmark as BM
    @app.get("/buildings/{bid}/benchmark")
    def benchmark(bid: int, same_climate: bool = True, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        own = {}
        for r in s.query(CalcResult).filter_by(building_id=bid).order_by(CalcResult.id):
            if r.value is not None: own[r.indicator] = r.value
        def peers():
            q = s.query(Building).filter(Building.category == b.category, Building.id != bid)
            if same_climate and b.climate_zone: q = q.filter(Building.climate_zone == b.climate_zone)
            ids = [x.id for x in q]; vals = {k: [] for k in BM.INDICATORS}; latest = {}
            for r in s.query(CalcResult).filter(CalcResult.building_id.in_(ids or [-1]), CalcResult.indicator.in_(list(BM.INDICATORS))).order_by(CalcResult.id):
                if r.value is not None: latest[(r.building_id, r.indicator)] = r.value
            for (bi, k), v in latest.items(): vals[k].append(v)
            return vals
        pv = as_system(s, peers)       # other organisations' buildings are not visible to the caller; only counts and quartiles are returned
        label = f"{b.category} buildings" + (f" in climate zone {b.climate_zone}" if same_climate and b.climate_zone else "")
        r = BM.build(own, pv, label); r["building"] = {"id": b.id, "name": b.name}; r["min_peers"] = BM.MIN_PEERS; return r
    # ---- carbon targets, pathway and scenarios ----
    from . import carbonplan as CP
    class TargetIn(BaseModel): baseline_year: int; baseline_tco2e: float | None = None; target_year: int; target_pct_reduction: float | None = None; target_tco2e: float | None = None
    @app.put("/buildings/{bid}/carbon-target")
    def set_target(bid: int, i: TargetIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); get_b(s, u, bid)
        try: CP.validate_target(i.model_dump())
        except CP.PlanError as e: raise HTTPException(422, str(e))
        x = s.query(CarbonTarget).filter_by(building_id=bid).first() or CarbonTarget(building_id=bid)
        old = None if x.id is None else {"target_year": x.target_year, "pct": x.target_pct_reduction, "tco2e": x.target_tco2e}
        x.baseline_year, x.baseline_tco2e, x.target_year, x.target_pct_reduction, x.target_tco2e, x.set_by, x.updated = i.baseline_year, i.baseline_tco2e, i.target_year, i.target_pct_reduction, i.target_tco2e, u.email, dt.datetime.utcnow()
        s.add(x); log(s, u.email, "carbon.target.set", f"building:{bid}", {"new": i.model_dump(), "old": old}); s.commit(); return {"ok": True}
    class ScenarioIn(BaseModel): name: str; measures: list[dict]
    @app.post("/buildings/{bid}/carbon-scenarios")
    def add_scenario(bid: int, i: ScenarioIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); get_b(s, u, bid)
        try: CP.validate_scenario(i.model_dump())
        except CP.PlanError as e: raise HTTPException(422, str(e))
        x = CarbonScenario(building_id=bid, name=i.name.strip(), measures=i.measures, created_by=u.email); s.add(x); s.flush(); log(s, u.email, "carbon.scenario.add", f"building:{bid}", {"id": x.id}); s.commit(); return {"id": x.id}
    @app.delete("/carbon-scenarios/{xid}")
    def del_scenario(xid: int, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); x = s.get(CarbonScenario, xid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id); log(s, u.email, "carbon.scenario.delete", f"building:{x.building_id}", {"id": xid}); s.delete(x); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/carbon-pathway")
    def carbon_pathway(bid: int, scenario_id: int | None = None, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); t = s.query(CarbonTarget).filter_by(building_id=bid).first()
        scs = [{"id": x.id, "name": x.name, "measures": x.measures} for x in s.query(CarbonScenario).filter_by(building_id=bid).order_by(CarbonScenario.id)]
        if not t: return {"target": None, "scenarios": scs, "pathway": {"ready": False, "reason": "no carbon target set"}}
        sc = next((x for x in scs if x["id"] == scenario_id), None) if scenario_id else None
        if scenario_id and not sc: raise HTTPException(404, "scenario not found")
        act = CP.actuals(s.query(CalcResult).filter_by(building_id=bid, indicator="operational_carbon").all())
        return {"building": {"id": b.id, "name": b.name, "area_m2": b.built_up_area}, "target": {"baseline_year": t.baseline_year, "baseline_tco2e": t.baseline_tco2e, "target_year": t.target_year, "target_pct_reduction": t.target_pct_reduction, "target_tco2e": t.target_tco2e},
                "scenarios": scs, "pathway": CP.pathway(t, act, sc, horizon_end=max(t.target_year, max((m["from_year"] for x in ([sc] if sc else []) for m in x["measures"]), default=0)))}
    # ---- assistant and evidence suggestions ----
    from . import assistant as AI
    @app.get("/assistant/status")
    def assistant_status(u=Depends(user)): return {"enabled": AI.enabled(), "provider": AI.provider() if AI.enabled() else None, "model": AI.model() if AI.enabled() else None,
                                                  "privacy": "Questions and a summary of the selected building's recorded data are sent to the model provider. Nothing else leaves the platform."}
    class AskIn(BaseModel): question: str; application_id: int | None = None
    def building_facts(s, u, b, app_id):
        latest = {}
        for r in s.query(CalcResult).filter_by(building_id=b.id).order_by(CalcResult.id):
            if r.value is not None: latest[r.indicator] = {"value": round(r.value, 2), "unit": r.unit, "basis": r.basis, "period": r.period}
        f = {"building": {"name": b.name, "category": b.category, "stage": b.stage, "built_up_area_m2": b.built_up_area, "floors": b.floors, "city": b.city, "climate_zone": b.climate_zone},
             "latest_results": latest, "climate_highest_levels": highest_levels(s, b.id)}
        a = s.get(Application, app_id) if app_id else s.query(Application).filter_by(building_id=b.id).order_by(Application.id.desc()).first()
        if a and a.building_id == b.id:
            rep = AR.build(s, a); sc = rep["score"]
            f["application"] = {"id": a.id, "status": a.status, "indicative_points": sc["indicative"]["total_points"], "indicative_rating": sc["indicative"]["rating"], "next_level": sc["next_level_indicative"],
                                "evidence_gaps": [{"credit": g["credit"], "severity": g["severity"], "message": g["message"]} for g in rep["gaps"]][:25],
                                "credits": [{"code": r["code"], "name": r["name"], "claimed": r["claimed"], "max": r["max"], "decision": r["decision"], "evidence": r["evidence_state"]} for r in rep["credits"]]}
        return f
    @app.post("/buildings/{bid}/assistant")
    def assistant(bid: int, i: AskIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin", "assessor", "facility_manager"); b = get_b(s, u, bid)
        if not AI.enabled(): raise HTTPException(503, "the assistant is not enabled on this platform")
        try: r = AI.ask_detailed(i.question, building_facts(s, u, b, i.application_id))
        except AI.AssistantError as e:
            if "question of" not in str(e): s.add(AiUsage(building_id=bid, user_email=u.email, purpose="assistant", provider=AI.provider(), model=AI.model(), status="error")); s.commit()
            raise HTTPException(422 if "question of" in str(e) else 502, str(e))
        s.add(AiUsage(building_id=bid, user_email=u.email, purpose="assistant", provider=r["provider"], model=r["model"], input_tokens=r["input_tokens"], output_tokens=r["output_tokens"], latency_ms=r["latency_ms"], status="ok", guard_flagged=r["guard_flagged"]))
        log(s, u.email, "assistant.ask", f"building:{bid}", {"q": i.question.strip()[:200], "provider": r["provider"], "model": r["model"]}); s.commit()
        return {"answer": r["answer"], "provider": r["provider"], "model": r["model"], "note": "AI-generated from your recorded data; check it before relying on it. It cannot award points or issue certificates."}
    @app.get("/ai/usage")
    def ai_usage(days: int = 30, u=Depends(user), s=Depends(db)):
        need(u, "admin"); since = MT.utcnow() - dt.timedelta(days=max(1, min(days, 365))); rows = s.query(AiUsage).filter(AiUsage.created >= since).all(); by = {}
        for r in rows:
            k = (r.provider, r.model); d = by.setdefault(k, {"provider": r.provider, "model": r.model, "calls": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0, "guard_flagged": 0})
            d["calls"] += 1; d["errors"] += r.status != "ok"; d["input_tokens"] += r.input_tokens or 0; d["output_tokens"] += r.output_tokens or 0; d["guard_flagged"] += bool(r.guard_flagged)
        return {"days": days, "calls": len(rows), "by_provider": list(by.values()), "note": "Counts only; prompts and answers are not stored."}
    class SuggestIn(BaseModel): title: str = ""; filename: str = ""
    @app.post("/applications/{aid}/evidence-suggestions")
    def evidence_suggestions(aid: int, i: SuggestIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "contractor"); a = get_app(s, aid, u, lock=False); v = s.get(FrameworkVersion, a.version_id)
        na = {x.credit_id for x in a.assessments if x.decision == "Not applicable"}
        return {"suggestions": AI.suggest_credits(i.title, i.filename, [c for c in v.credits if c.id not in na]), "method": "word overlap between the title / file name and credit names; a suggestion, not a decision"}
    # ---- green finance readiness ----
    from . import finance as FN, marketplace as MK
    class ProgIn(BaseModel): name: str; provider: str; criteria: list[dict]
    def prog_json(x): return {"id": x.id, "name": x.name, "provider": x.provider, "criteria": x.criteria, "active": x.active}
    @app.post("/finance-programmes")
    def add_prog(i: ProgIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        try: FN.validate_programme(i.model_dump())
        except FN.FinanceError as e: raise HTTPException(422, str(e))
        x = FinanceProgramme(name=i.name.strip(), provider=i.provider.strip(), criteria=i.criteria, created_by=u.email); s.add(x); s.flush(); log(s, u.email, "finance.programme.add", f"programme:{x.id}", {"name": x.name}); s.commit(); return {"id": x.id}
    @app.get("/finance-programmes")
    def list_progs(u=Depends(user), s=Depends(db)): return [prog_json(x) for x in s.query(FinanceProgramme).order_by(FinanceProgramme.id)]
    @app.put("/finance-programmes/{xid}/active")
    def prog_active(xid: int, active: bool, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(FinanceProgramme, xid)
        if not x: raise HTTPException(404, "not found")
        x.active = active; log(s, u.email, "finance.programme.active", f"programme:{xid}", {"active": active}); s.commit(); return prog_json(x)
    @app.get("/buildings/{bid}/finance-readiness")
    def finance_readiness(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); res = {}
        for r in s.query(CalcResult).filter_by(building_id=bid).order_by(CalcResult.id):
            if r.value is not None: res[r.indicator] = (r.value, r.unit, r.basis)
        cert = None; today = dt.date.today().isoformat()
        for c in s.query(Certificate).join(Application, Certificate.application_id == Application.id).filter(Application.building_id == bid).order_by(Certificate.id):
            st = "Expired" if c.status == "Active" and c.valid_until and today > c.valid_until else c.status
            if cert is None or (st == "Active" and cert["status"] != "Active") or (st == cert["status"]): cert = {"rating": c.rating, "status": st, "number": c.number, "valid_until": c.valid_until}
        hi = highest_levels(s, bid); progs = [FN.evaluate(prog_json(p), cert, res, hi) for p in s.query(FinanceProgramme).filter_by(active=True).order_by(FinanceProgramme.id)]
        return {"building": {"id": b.id, "name": b.name}, "certificate": cert, "programmes": progs, "note": "Readiness against criteria entered by an administrator; a lender makes its own decision."}
    # ---- marketplace directory ----
    class ListingIn(BaseModel): kind: str; title: str; description: str; tags: list[str] | None = None; region: str | None = None; contact_email: str
    def listing_json(x, org=None): return {"id": x.id, "org_id": x.org_id, "organisation": org, "kind": x.kind, "title": x.title, "description": x.description, "tags": x.tags or [], "region": x.region, "contact_email": x.contact_email, "active": x.active}
    @app.post("/listings")
    def add_listing(i: ListingIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin")
        try: MK.validate_listing(i.model_dump())
        except MK.MarketError as e: raise HTTPException(422, str(e))
        x = Listing(org_id=u.org_id, kind=i.kind, title=i.title.strip(), description=i.description.strip(), tags=[t.strip().lower() for t in i.tags or []], region=i.region, contact_email=i.contact_email.strip(), created_by=u.email)
        s.add(x); s.flush(); log(s, u.email, "listing.add", f"listing:{x.id}", {"kind": i.kind}); s.commit(); return {"id": x.id}
    @app.get("/listings")
    def search_listings(kind: str | None = None, q: str | None = None, tag: str | None = None, region: str | None = None, mine: bool = False, u=Depends(user), s=Depends(db)):
        qs = s.query(Listing).order_by(Listing.id.desc())
        qs = qs.filter(Listing.org_id == u.org_id) if mine else qs.filter(Listing.active == True)  # noqa: E712
        if kind: qs = qs.filter(Listing.kind == kind)
        if region: qs = qs.filter(Listing.region == region)
        orgs = {o.id: o.name for o in as_system(s, lambda: s.query(Org).all())}; out = []
        for x in qs.limit(300):
            if q and q.lower() not in f"{x.title} {x.description}".lower(): continue
            if tag and tag.lower() not in (x.tags or []): continue
            out.append(listing_json(x, orgs.get(x.org_id)))
        return out
    @app.put("/listings/{xid}/active")
    def listing_active(xid: int, active: bool, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); x = s.get(Listing, xid)
        if not x or (x.org_id != u.org_id and u.role != "admin"): raise HTTPException(404, "not found")
        x.active = active; log(s, u.email, "listing.active", f"listing:{xid}", {"active": active}); s.commit(); return listing_json(x)
    class EnqIn(BaseModel): message: str
    @app.post("/listings/{xid}/enquiries")
    def enquire(xid: int, i: EnqIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); x = s.get(Listing, xid)
        if not x or not x.active: raise HTTPException(404, "not found")
        if x.org_id == u.org_id: raise HTTPException(409, "this is your own listing")
        if len(i.message.strip()) < 10 or len(i.message) > 2000: raise HTTPException(422, "write a message of 10 to 2000 characters")
        recent = s.query(Enquiry).filter(Enquiry.from_user_id == u.id, Enquiry.created > dt.datetime.utcnow() - dt.timedelta(hours=24)).count()
        if recent >= int(env("ENQUIRIES_PER_DAY", "20")): raise HTTPException(429, "daily enquiry limit reached")
        s.add(Enquiry(listing_id=xid, from_user_id=u.id, from_org_id=u.org_id, message=i.message.strip())); s.flush()
        for uid in as_system(s, lambda: [m.id for m in s.query(User).filter_by(org_id=x.org_id, is_active=True) if m.role in ("owner", "consultant")]):
            notify(s, uid, "enquiry", f"New enquiry about your listing \"{x.title}\" from {u.email}.", f"listing:{xid}", f"enq:{xid}:{u.id}:{dt.datetime.utcnow().isoformat()}")
        log(s, u.email, "listing.enquiry", f"listing:{xid}"); s.commit(); return {"ok": True}
    @app.get("/listings/{xid}/enquiries")
    def my_enquiries(xid: int, u=Depends(user), s=Depends(db)):
        x = s.get(Listing, xid)
        if not x or (x.org_id != u.org_id and u.role != "admin"): raise HTTPException(404, "not found")
        emails = {m.id: m.email for m in as_system(s, lambda: s.query(User).all())}
        return [{"id": e.id, "from": emails.get(e.from_user_id), "message": e.message, "at": str(e.created)} for e in s.query(Enquiry).filter_by(listing_id=xid).order_by(Enquiry.id.desc())]
    # ---- utility bills and tariffs ----
    from . import tariffs as TF, storage as ST2
    class BillIn(BaseModel):
        bill_number: str; period_start: str; period_end: str; units: float; amount: float; currency: str = "INR"
        filename: str; content_base64: str; create_reading: bool = True
    @app.post("/meters/{mid}/bills")
    def add_bill(mid: int, i: BillIn, u=Depends(user), s=Depends(db)):
        m = get_meter(s, u, mid, True)
        if not i.bill_number.strip(): raise HTTPException(422, "bill_number is required")
        if i.amount < 0 or i.units < 0: raise HTTPException(422, "units and amount must be zero or more")
        if not re.fullmatch(r"[A-Z]{3}", i.currency): raise HTTPException(422, "currency must be a 3-letter code such as INR")
        if s.query(UtilityBill).filter_by(meter_id=mid, bill_number=i.bill_number.strip()).first(): raise HTTPException(409, "this bill number is already recorded for the meter")
        try: data = ST2.decode(i.content_base64); mime = ST2.sniff(data); h = put_file(s, u, data)
        except ST2.StorageError as e: raise HTTPException(422, str(e))
        try: row = MT.check_reading(dict(period_start=i.period_start, period_end=i.period_end, value=i.units, quality="actual", note=f"bill {i.bill_number.strip()}"))
        except MT.MeterError as e: raise HTTPException(422, str(e))
        for ob in s.query(UtilityBill).filter_by(meter_id=mid):
            if row["period_start"] <= ob.period_end and row["period_end"] >= ob.period_start: raise HTTPException(409, f"overlaps bill {ob.bill_number} ({ob.period_start} to {ob.period_end}); bills must not overlap or costs would be counted twice")
        rid = None
        if i.create_reading:
            if not m.active: raise HTTPException(409, "meter is retired")
            msg = MT.overlaps([row], [(r.period_start, r.period_end) for r in s.query(MeterReading).filter_by(meter_id=mid)])
            if msg: raise HTTPException(409, msg + "; use create_reading=false to keep the bill as a record only")
            r = MeterReading(meter_id=mid, entered_by=u.email, origin="manual", **row); s.add(r); s.flush(); rid = r.id
        b = UtilityBill(meter_id=mid, bill_number=i.bill_number.strip(), period_start=row["period_start"], period_end=row["period_end"], units=i.units, amount=i.amount, currency=i.currency,
                        filename=i.filename[:200], mime=mime, sha256=h, reading_id=rid, uploaded_by=u.email); s.add(b); s.flush()
        log(s, u.email, "bill.upload", f"meter:{mid}", {"bill": b.bill_number, "amount": i.amount, "sha256": h}); s.commit(); return {"id": b.id, "reading_id": rid}
    @app.get("/meters/{mid}/bills")
    def list_bills(mid: int, u=Depends(user), s=Depends(db)):
        get_meter(s, u, mid)
        return [dict(id=b.id, bill_number=b.bill_number, period_start=b.period_start, period_end=b.period_end, units=b.units, amount=b.amount, currency=b.currency, filename=b.filename,
                     has_reading=b.reading_id is not None, uploaded_by=b.uploaded_by) for b in s.query(UtilityBill).filter_by(meter_id=mid).order_by(UtilityBill.period_start)]
    @app.get("/bills/{bid}/file")
    def bill_file(bid: int, u=Depends(user), s=Depends(db)):
        b = s.get(UtilityBill, bid)
        if not b: raise HTTPException(404, "not found")
        get_meter(s, u, b.meter_id)
        try: data = get_file(s, b.sha256)
        except ST2.StorageError: raise HTTPException(404, "file missing")
        return Response(data, media_type=b.mime, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})
    class TariffIn(BaseModel):
        kind: str; name: str; effective_from: str; effective_to: str | None = None; slabs: list[dict]; fixed_monthly: float = 0; currency: str = "INR"
        tou_periods: list[dict] | None = None; demand_rate: float | None = None; demand_interval_minutes: int | None = None; utc_offset_minutes: int = 0
    @app.post("/buildings/{bid}/tariffs")
    def add_tariff(bid: int, i: TariffIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); get_b(s, u, bid)
        try: slabs = TF.check_tariff(i.kind, i.slabs, i.fixed_monthly, i.effective_from, i.effective_to, i.currency, i.tou_periods, i.demand_rate, i.demand_interval_minutes, i.utc_offset_minutes)
        except MT.MeterError as e: raise HTTPException(422, str(e))
        clash = TF.overlap(s.query(Tariff).filter_by(building_id=bid).all(), i.kind, i.effective_from, i.effective_to)
        if clash: raise HTTPException(409, f"overlaps tariff '{clash.name}' ({clash.effective_from} to {clash.effective_to or 'open'}); end it first")
        t = Tariff(building_id=bid, kind=i.kind, name=i.name, effective_from=i.effective_from, effective_to=i.effective_to, slabs=slabs, fixed_monthly=i.fixed_monthly, currency=i.currency,
                   tou_periods=[dict(p, rate=float(p['rate'])) for p in i.tou_periods] if i.tou_periods else None, demand_rate=i.demand_rate,
                   demand_interval_minutes=i.demand_interval_minutes if i.demand_rate is not None else None, utc_offset_minutes=i.utc_offset_minutes); s.add(t); s.flush()
        log(s, u.email, "tariff.create", f"building:{bid}", {"kind": i.kind, "name": i.name}); s.commit(); return {"id": t.id}
    @app.get("/buildings/{bid}/tariffs")
    def list_tariffs(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid)
        return [dict(id=t.id, kind=t.kind, name=t.name, effective_from=t.effective_from, effective_to=t.effective_to, slabs=t.slabs, fixed_monthly=t.fixed_monthly, currency=t.currency, active=t.active,
                tou_periods=t.tou_periods, demand_rate=t.demand_rate, demand_interval_minutes=t.demand_interval_minutes, utc_offset_minutes=t.utc_offset_minutes)
                for t in s.query(Tariff).filter_by(building_id=bid).order_by(Tariff.kind, Tariff.effective_from)]
    class EndIn(BaseModel): effective_to: str
    @app.post("/tariffs/{tid}/end")
    def end_tariff(tid: int, i: EndIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); t = s.get(Tariff, tid)
        if not t: raise HTTPException(404, "not found")
        get_b(s, u, t.building_id)
        try: d_ = dt.date.fromisoformat(i.effective_to)
        except ValueError: raise HTTPException(422, "effective_to must be YYYY-MM-DD")
        if i.effective_to < t.effective_from: raise HTTPException(422, "effective_to is before effective_from")
        t.effective_to = i.effective_to; log(s, u.email, "tariff.end", f"building:{t.building_id}", {"tariff": tid, "to": i.effective_to}); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/costs")
    def costs(bid: int, months: int = 12, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid)
        if not 1 <= months <= 36: raise HTTPException(422, "months must be 1..36")
        end = MT.utcnow().date().replace(day=1) - dt.timedelta(days=1); first = MT._shift(end.replace(day=1), -(months - 1)); out = []; tot = {}
        cur = first
        while cur <= end:
            r = compute_report(s, b, f"{cur.year}-{cur.month:02d}"); row = dict(month=r["month"], cost=r["cost"])
            for k, c in r["cost"].items():
                v = c["billed"] if c["billed"] is not None else c["estimated"]
                if v is not None: tot[k] = round(tot.get(k, 0) + v, 2)
            out.append(row); cur = MT._shift(cur, 1)
        area = b.built_up_area or 0; grand = round(sum(tot.values()), 2)
        return dict(from_month=out[0]["month"], to_month=out[-1]["month"], months=out, totals_by_utility=tot, total=grand, cost_per_m2=round(grand / area, 2) if area else None,
                    note="Each month uses the billed amount where bills exist, otherwise the tariff estimate (only when the month has at least 90% meter coverage).")
    # ---- monthly operations reports ----
    def compute_report(s, b, month):
        ms = s.query(Meter).filter_by(building_id=b.id).all()
        rbm = {m.id: s.query(MeterReading).filter_by(meter_id=m.id).all() for m in ms}
        bills = {m.id: s.query(UtilityBill).filter_by(meter_id=m.id).all() for m in ms}
        tfs = s.query(Tariff).filter_by(building_id=b.id).all(); first, last = MT.month_bounds(month); sm = {}
        if any(TF.uses_interval(x) for x in tfs):    # only load interval samples when a time-of-use or demand tariff needs them
            lo = (first - dt.timedelta(days=1)).isoformat(); hi = (last + dt.timedelta(days=2)).isoformat()
            for m in ms:
                if m.kind == "electricity": sm[m.id] = [(r.ts, r.value) for r in s.query(MeterSample).filter(MeterSample.meter_id == m.id, MeterSample.ts >= lo, MeterSample.ts < hi).order_by(MeterSample.ts)]
        return MT.month_report(b, ms, rbm, s.query(Alert).filter_by(building_id=b.id).all(), month, tfs, bills, sm)
    def check_month(month):
        try: first, last = MT.month_bounds(month)
        except MT.MeterError as e: raise HTTPException(422, str(e))
        if first > MT.utcnow().date(): raise HTTPException(422, "month is in the future")
    def pdf_resp(data, name): return Response(MT.report_pdf(data), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
    @app.get("/buildings/{bid}/ops-report")
    def ops_report(bid: int, month: str, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); check_month(month); return compute_report(s, b, month)
    @app.get("/buildings/{bid}/ops-report.pdf")
    def ops_report_pdf(bid: int, month: str, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); check_month(month); return pdf_resp(compute_report(s, b, month), f"operations-{b.code}-{month}.pdf")
    @app.get("/buildings/{bid}/ops-reports")
    def ops_reports(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [dict(id=r.id, month=r.month, created=str(r.created)) for r in s.query(OpsReport).filter_by(building_id=bid).order_by(OpsReport.month.desc())]
    @app.get("/ops-reports/{rid}.pdf")
    def ops_report_saved_pdf(rid: int, u=Depends(user), s=Depends(db)):
        r = s.get(OpsReport, rid)
        if not r: raise HTTPException(404, "not found")
        get_b(s, u, r.building_id); return pdf_resp(r.data, f"operations-{r.data['building']['code']}-{r.month}.pdf")
    @app.get("/ops-reports/{rid}")
    def ops_report_saved(rid: int, u=Depends(user), s=Depends(db)):
        r = s.get(OpsReport, rid)
        if not r: raise HTTPException(404, "not found")
        get_b(s, u, r.building_id); return r.data
    def job_monthly(s, u, month=None):
        """Idempotent: a building's month is snapshotted once and never overwritten."""
        if not month: t0 = MT.utcnow().date().replace(day=1) - dt.timedelta(days=1); month = f"{t0.year}-{t0.month:02d}"
        check_month(month); made = 0
        for (bid,) in s.query(Meter.building_id).distinct().all():
            if s.query(OpsReport).filter_by(building_id=bid, month=month).first(): continue
            b = s.get(Building, bid); data = compute_report(s, b, month)
            if not data["kinds"]: continue
            from sqlalchemy.exc import IntegrityError
            try:
                with s.begin_nested(): s.add(OpsReport(building_id=bid, month=month, data=data)); s.flush()
            except IntegrityError: continue
            made += 1
            for x in audience(s, b): notify(s, x.id, "ops_report", f"Operations report for {b.name}, {month} is ready.", f"building:{bid}", f"opsreport:{bid}:{month}:{x.id}")
        log(s, u.email, "ops_reports.run", f"month:{month}", {"created": made}); s.commit(); return {"month": month, "created": made}
    @app.post("/admin/run-monthly-reports")
    def run_monthly_reports(month: str | None = None, u=Depends(user), s=Depends(db)):
        """Run on the 1st-2nd of each month (cron). Idempotent: a building's month is snapshotted once and never overwritten."""
        need(u, "admin"); return job_monthly(s, u, month)
    # ---- water balance and waste register ----
    from . import water as WT, waste as WS
    class WaterIn(BaseModel): values: dict[str, float]; note: str | None = None
    @app.get("/water/kinds")
    def water_kinds(u=Depends(user)): return {"sources": WT.SOURCES, "uses": WT.USES, "wastewater": WT.WASTE_CHAIN}
    @app.put("/buildings/{bid}/water/{month}")
    def put_water(bid: int, month: str, i: WaterIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid); check_month(month)
        if not i.values: raise HTTPException(422, "give at least one value")
        bad = [k for k in i.values if k not in WT.KINDS]
        if bad: raise HTTPException(422, f"unknown kinds {bad}; use {sorted(WT.KINDS)}")
        if any(v < 0 or v != v or v > 1e9 for v in i.values.values()): raise HTTPException(422, "volumes must be between 0 and 1,000,000,000 kL")
        for k, v in i.values.items():
            x = s.query(WaterEntry).filter_by(building_id=bid, month=month, kind=k).first()
            if x: x.kl, x.entered_by, x.updated, x.note = v, u.email, now(), i.note or x.note
            else: s.add(WaterEntry(building_id=bid, month=month, kind=k, kl=v, note=i.note, entered_by=u.email))
        log(s, u.email, "water.put", f"building:{bid}", {"month": month, "kinds": sorted(i.values)}); s.commit(); return {"month": month, "saved": len(i.values)}
    @app.delete("/buildings/{bid}/water/{month}/{kind}")
    def del_water(bid: int, month: str, kind: str, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid); x = s.query(WaterEntry).filter_by(building_id=bid, month=month, kind=kind).first()
        if not x: raise HTTPException(404, "not found")
        s.delete(x); log(s, u.email, "water.delete", f"building:{bid}", {"month": month, "kind": kind, "kl": x.kl}); s.commit(); return {"ok": True}
    def water_months(s, bid, frm, to):
        for m in (frm, to):
            if m:
                try: MT.month_bounds(m)
                except MT.MeterError as e: raise HTTPException(422, str(e))
        q = s.query(WaterEntry).filter_by(building_id=bid)
        if frm: q = q.filter(WaterEntry.month >= frm)
        if to: q = q.filter(WaterEntry.month <= to)
        by = {}
        for x in q.order_by(WaterEntry.month): by.setdefault(x.month, {})[x.kind] = x.kl
        if not frm and not to and len(by) > 12: by = {k: by[k] for k in sorted(by)[-12:]}      # default: latest 12 months with data
        return by
    @app.get("/buildings/{bid}/water-balance")
    def water_balance(bid: int, frm: str | None = None, to: str | None = None, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = WT.balance(b.built_up_area, water_months(s, bid, frm, to)); d["building"] = {"id": b.id, "name": b.name, "area_m2": b.built_up_area}; return d
    @app.post("/buildings/{bid}/water-balance/record")
    def record_water(bid: int, frm: str | None = None, to: str | None = None, u=Depends(user), s=Depends(db)):
        """Store the annualised intensity and reuse figures as indicators (they then feed portfolio and reports)."""
        need(u, *OPS); b = get_b(s, u, bid); by = water_months(s, bid, frm, to); d = WT.balance(b.built_up_area, by)
        if not d["months_covered"]: raise HTTPException(409, "no water data in this range")
        per = f"{min(by)}..{max(by)}"; out = {}; f = d.get("annualisation_factor", 1)
        if "freshwater_intensity" in d["indicators"]:
            x = d["indicators"]["freshwater_intensity"]
            s.add(CalcResult(building_id=bid, indicator="water_intensity", value=x["value"], unit=x["unit"], basis="measured" if d["months_covered"] >= 12 else "self_reported", period=per,
                             inputs={"fresh_kl": d["fresh_kl"], "months": d["months_covered"], "area_m2": b.built_up_area}, method="freshwater (municipal+groundwater+tanker+other) / area, annualised, from water balance")); out["water_intensity"] = x["value"]
        if "wastewater_reuse" in d["indicators"]:
            x = d["indicators"]["wastewater_reuse"]
            s.add(CalcResult(building_id=bid, indicator="water_reuse", value=x["value"], unit=x["unit"], basis="self_reported", period=per,
                             inputs={"generated_kl": d["totals"]["wastewater_generated"], "reused_kl": d["totals"]["treated_reused"]}, method="treated water reused / wastewater generated, from water balance")); out["water_reuse"] = x["value"]
        if not out: raise HTTPException(409, "not enough data for an indicator (needs freshwater volumes and a built-up area)")
        log(s, u.email, "water.record", f"building:{bid}", {"period": per, **out}); s.commit(); return {"period": per, "recorded": out, "notes": d["notes"]}
    # ---- energy and water performance: baselines, reductions, leak screening ----
    from . import performance as PERF
    class BaselineIn(BaseModel): value: float; period: str | None = None; basis: str = "measured"; note: str | None = None
    def baseline_out(x): return {"id": x.id, "kind": x.kind, "value": x.value, "unit": x.unit, "period": x.period, "basis": x.basis, "note": x.note, "set_by": x.set_by, "created": x.created.isoformat() if x.created else None}
    def latest_baseline(s, bid, kind): return s.query(Baseline).filter_by(building_id=bid, kind=kind).order_by(Baseline.id.desc()).first()
    @app.put("/buildings/{bid}/baselines/{kind}")
    def put_baseline(bid: int, kind: str, i: BaselineIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS); get_b(s, u, bid)
        if kind not in PERF.BASELINE_KINDS: raise HTTPException(422, f"kind must be one of {sorted(PERF.BASELINE_KINDS)}")
        if not 0 < i.value < 1e7: raise HTTPException(422, "value must be positive")
        if i.basis not in ("measured", "estimated", "design"): raise HTTPException(422, "basis must be measured, estimated or design")
        x = Baseline(building_id=bid, kind=kind, value=i.value, unit=PERF.BASELINE_KINDS[kind], period=i.period, basis=i.basis, note=i.note, set_by=u.email); s.add(x); s.flush()
        log(s, u.email, "baseline.set", f"building:{bid}", {"kind": kind, "value": i.value}); s.commit(); return baseline_out(x)
    @app.get("/buildings/{bid}/baselines")
    def get_baselines(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [baseline_out(x) for x in s.query(Baseline).filter_by(building_id=bid).order_by(Baseline.id.desc())]
    @app.get("/buildings/{bid}/performance/energy")
    def energy_performance(bid: int, u=Depends(user), s=Depends(db)):
        """Annual energy use intensity from metered data (12-month window), change against the baseline, renewable share and base load. Not weather-normalised."""
        b = get_b(s, u, bid); sm, _ = consumption(s, b, 12); ind = MT.indicators(sm, b.built_up_area); notes = ["Not weather-normalised: a mild or severe year changes the result."]
        out = {"building": {"id": b.id, "area_m2": b.built_up_area}, "window": sm.get("window"), "eui_kwh_m2_year": None, "renewable_share_pct": None, "base_load": None, "baseline": None, "reduction_vs_baseline_pct": None, "notes": notes}
        if "eui" in ind: out["eui_kwh_m2_year"] = round(ind["eui"]["annual_kwh"] / b.built_up_area, 1)
        else: notes.append("EUI needs 90% meter coverage for electricity (and solar/gas where metered) and a built-up area.")
        if "renewable_share" in ind: r = ind["renewable_share"]; out["renewable_share_pct"] = round(100 * r["renewable_kwh"] / r["total_kwh"], 1) if r["total_kwh"] else None; notes.append("Renewable share = on-site generation metered as 'solar' / total energy; export to the grid is not netted.")
        el = sm.get("kinds", {}).get("electricity")
        if el: out["base_load"] = PERF.base_load([x["value"] for x in (el.get("series") or [])[1:-1]]); notes.append("Base load excludes the first and last (usually partial) month.")
        bl = latest_baseline(s, bid, "energy_eui")
        if bl: out["baseline"] = baseline_out(bl); out["reduction_vs_baseline_pct"] = PERF.reduction(bl.value, out["eui_kwh_m2_year"])
        return out
    @app.get("/buildings/{bid}/performance/water")
    def water_performance(bid: int, frm: str | None = None, to: str | None = None, u=Depends(user), s=Depends(db)):
        """Freshwater intensity, litres per person per day (design capacity), change against the baseline, unaccounted water and night-flow leak screening of water meters with interval samples."""
        b = get_b(s, u, bid); by = water_months(s, bid, frm, to); d = WT.balance(b.built_up_area, by); notes = list(d["notes"])
        out = {"building": {"id": b.id, "area_m2": b.built_up_area, "occupancy_capacity": b.occupancy_capacity}, "months_covered": d["months_covered"], "freshwater_intensity_l_m2_year": None, "litres_per_person_day": None,
               "unaccounted_pct": None, "baseline": None, "reduction_vs_baseline_pct": None, "leak_screening": [], "flags": d["flags"], "notes": notes}
        fi = d["indicators"].get("freshwater_intensity")
        if fi: out["freshwater_intensity_l_m2_year"] = fi["value"]
        out["litres_per_person_day"] = PERF.per_occupant_litres_per_day(d["fresh_kl"], d["months_covered"], b.occupancy_capacity)
        if out["litres_per_person_day"] is not None: notes.append("Per-person figure uses the building's design occupancy capacity, not counted occupants.")
        sup = d["supply_kl"]
        if sup > 0: out["unaccounted_pct"] = round(100 * (sup - d["use_kl"]) / sup, 1); notes.append("Unaccounted = (recorded supply - recorded use) / supply; negative means use exceeds recorded supply.")
        bl = latest_baseline(s, bid, "water_intensity")
        if bl and out["freshwater_intensity_l_m2_year"] is not None: out["baseline"] = baseline_out(bl); out["reduction_vs_baseline_pct"] = PERF.reduction(bl.value, out["freshwater_intensity_l_m2_year"])
        for m in s.query(Meter).filter_by(building_id=bid, kind="water", active=True):
            smp = [(x.ts, x.value) for x in s.query(MeterSample).filter_by(meter_id=m.id).order_by(MeterSample.ts.desc()).limit(24 * 28)]
            try: out["leak_screening"].append({"meter_id": m.id, "meter": m.name, **PERF.night_flow(smp)})
            except PERF.PerfError as e: out["leak_screening"].append({"meter_id": m.id, "meter": m.name, "status": "not screened", "reason": str(e)})
        return out
    class WasteIn(BaseModel):
        date: str; phase: str; stream: str; destination: str; kg: float
        hauler: str | None = None; facility: str | None = None; ticket_ref: str | None = None; note: str | None = None
    @app.get("/waste/kinds")
    def waste_kinds(u=Depends(user)): return {"phases": WS.PHASES, "streams": WS.STREAMS, "destinations": WS.DESTINATIONS, "diverted": WS.DIVERTED, "hazardous_streams": WS.HAZARDOUS}
    @app.post("/buildings/{bid}/waste")
    def add_waste(bid: int, i: WasteIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS, "contractor"); get_b(s, u, bid)
        if u.role == "contractor" and i.phase == "operation": raise HTTPException(403, "contractors may record construction and demolition waste only")
        try:
            d = dt.date.fromisoformat(i.date)
            if d > dt.date.today(): raise HTTPException(422, "date is in the future")
            WS.validate(i.model_dump())
        except ValueError as e: raise HTTPException(422, str(e))
        if i.ticket_ref and s.query(WasteEntry).filter_by(building_id=bid, ticket_ref=i.ticket_ref.strip(), stream=i.stream, voided=False).first():
            raise HTTPException(409, "a consignment with this ticket reference and stream is already registered")
        x = WasteEntry(building_id=bid, date=i.date, phase=i.phase, stream=i.stream, destination=i.destination, kg=i.kg, hauler=(i.hauler or "").strip() or None,
                       facility=(i.facility or "").strip() or None, ticket_ref=(i.ticket_ref or "").strip() or None, note=i.note, entered_by=u.email); s.add(x); s.flush()
        log(s, u.email, "waste.add", f"building:{bid}", {"id": x.id, "stream": i.stream, "kg": i.kg}); s.commit(); return {"id": x.id}
    def waste_rows(s, bid, frm, to, phase=None, include_voided=False):
        for d in (frm, to):
            if d:
                try: dt.date.fromisoformat(d)
                except ValueError: raise HTTPException(422, "dates must be YYYY-MM-DD")
        q = s.query(WasteEntry).filter_by(building_id=bid)
        if frm: q = q.filter(WasteEntry.date >= frm)
        if to: q = q.filter(WasteEntry.date <= to)
        if phase: q = q.filter_by(phase=phase)
        if not include_voided: q = q.filter_by(voided=False)
        return q.order_by(WasteEntry.date, WasteEntry.id).all()
    def waste_json(x): return {"id": x.id, "date": x.date, "phase": x.phase, "stream": x.stream, "destination": x.destination, "kg": x.kg, "hauler": x.hauler, "facility": x.facility,
                               "ticket_ref": x.ticket_ref, "note": x.note, "voided": x.voided, "void_reason": x.void_reason, "entered_by": x.entered_by}
    @app.get("/buildings/{bid}/waste")
    def list_waste(bid: int, frm: str | None = None, to: str | None = None, phase: str | None = None, voided: bool = False, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [waste_json(x) for x in waste_rows(s, bid, frm, to, phase, voided)]
    @app.get("/buildings/{bid}/waste.csv")
    def waste_csv(bid: int, frm: str | None = None, to: str | None = None, phase: str | None = None, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return Response(WS.to_csv(waste_rows(s, bid, frm, to, phase, True)), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="waste-register-{bid}.csv"'})
    @app.get("/buildings/{bid}/waste-summary")
    def waste_summary(bid: int, frm: str | None = None, to: str | None = None, phase: str | None = None, target_pct: float | None = Query(None, allow_inf_nan=False, le=finite.MAX_ABS), u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = WS.summary(waste_rows(s, bid, frm, to, phase), b.built_up_area, target_pct); d["building"] = {"id": b.id, "name": b.name}; return d
    class VoidIn(BaseModel): reason: str
    @app.post("/waste/{wid}/void")
    def void_waste(wid: int, i: VoidIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS, "contractor"); x = s.get(WasteEntry, wid)
        if not x: raise HTTPException(404, "not found")
        get_b(s, u, x.building_id)
        if u.role == "contractor" and x.entered_by != u.email: raise HTTPException(403, "contractors can void only their own entries")
        if x.voided: raise HTTPException(409, "already voided")
        if len((i.reason or "").strip()) < 5: raise HTTPException(422, "a reason of at least 5 characters is required")
        x.voided, x.void_reason, x.voided_by = True, i.reason.strip(), u.email; log(s, u.email, "waste.void", f"building:{x.building_id}", {"id": wid, "reason": x.void_reason}); s.commit(); return {"ok": True}
    @app.post("/buildings/{bid}/waste-summary/record")
    def record_waste(bid: int, frm: str | None = None, to: str | None = None, phase: str | None = None, u=Depends(user), s=Depends(db)):
        need(u, *OPS); b = get_b(s, u, bid); d = WS.summary(waste_rows(s, bid, frm, to, phase), b.built_up_area)
        if not d["indicator"]: raise HTTPException(409, "no waste recorded in this range")
        x = d["indicator"]; per = f"{frm or 'start'}..{to or 'today'}" + (f" ({phase})" if phase else "")
        s.add(CalcResult(building_id=bid, indicator="waste_diversion", value=x["value"], unit=x["unit"], basis="measured", period=per, inputs={"total_kg": d["total_kg"], "by_destination": d["by_destination"]}, method=x["method"] + " (from waste register)"))
        log(s, u.email, "waste.record", f"building:{bid}", {"period": per, "value": x["value"]}); s.commit(); return {"period": per, "waste_diversion": x["value"]}
    # ---- material / EPD catalogue, bill of quantities, net-zero evaluation ----
    from . import materials as MA, netzero as NZ
    class MatIn(BaseModel):
        name: str; category: str; unit: str; gwp_a1_a3: float; gwp_a4: float | None = None; gwp_a5: float | None = None; gwp_c1_c4: float | None = None
        supplier: str | None = None; source: str = "generic"; epd_number: str | None = None; epd_programme: str | None = None; epd_valid_until: str | None = None
        epd_verified: bool = False; recycled_content_pct: float | None = None; density_kg_m3: float | None = None; region: str | None = None
    def mat_json(m):
        return {"id": m.id, "scope": "platform" if m.org_id is None else "organisation", "name": m.name, "category": m.category, "unit": m.unit,
                "gwp_a1_a3": m.gwp_a1_a3, "gwp_a4": m.gwp_a4, "gwp_a5": m.gwp_a5, "gwp_c1_c4": m.gwp_c1_c4, "supplier": m.supplier, "source": m.source, "epd_number": m.epd_number,
                "epd_programme": m.epd_programme, "epd_valid_until": m.epd_valid_until, "epd_verified": m.epd_verified, "epd_state": MA.epd_state(m), "recycled_content_pct": m.recycled_content_pct,
                "density_kg_m3": m.density_kg_m3, "region": m.region, "status": m.status}
    def mat_scope(u): return None if u.role == "admin" else u.org_id
    @app.get("/materials/kinds")
    def material_kinds(u=Depends(user)): return {"categories": MA.CATEGORIES, "units": MA.UNITS, "sources": MA.SOURCES, "stages": [k for k, _ in MA.STAGES]}
    @app.post("/materials")
    def add_material(i: MatIn, u=Depends(user), s=Depends(db)):
        need(u, "admin", "owner", "consultant"); d = i.model_dump()
        try: MA.validate(d)
        except ValueError as e: raise HTTPException(422, str(e))
        oid = mat_scope(u)
        if s.query(Material).filter_by(org_id=oid, name=i.name.strip(), supplier=i.supplier, epd_number=i.epd_number, unit=i.unit, status="active").first(): raise HTTPException(409, "this material already exists in the catalogue")
        x = Material(**{**d, "name": i.name.strip()}, org_id=oid, created_by=u.email); s.add(x); s.flush()
        log(s, u.email, "material.create", f"material:{x.id}", {"name": x.name, "source": x.source}); s.commit(); return {"id": x.id}
    def get_mat(s, u, mid, write=False):
        m = s.get(Material, mid)
        if not m or (u.role in APPLICANT_SIDE and m.org_id is not None and m.org_id != u.org_id): raise HTTPException(404, "not found")
        if write and not (u.role == "admin" or (m.org_id is not None and m.org_id == u.org_id and u.role in ("owner", "consultant"))): raise HTTPException(403, "you can change only your own organisation's materials")
        return m
    @app.put("/materials/{mid}")
    def edit_material(mid: int, i: MatIn, u=Depends(user), s=Depends(db)):
        need(u, "admin", "owner", "consultant"); m = get_mat(s, u, mid, True); d = i.model_dump()
        try: MA.validate(d)
        except ValueError as e: raise HTTPException(422, str(e))
        used = s.query(BuildingMaterial).filter_by(material_id=mid).count()
        if used and (d["gwp_a1_a3"] != m.gwp_a1_a3 or d["unit"] != m.unit): raise HTTPException(409, f"used in {used} bill-of-quantities line(s); add a new entry for the new figures and retire this one")
        for k, v in d.items(): setattr(m, k, v)
        log(s, u.email, "material.update", f"material:{mid}"); s.commit(); return {"ok": True}
    @app.post("/materials/{mid}/retire")
    def retire_material(mid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin", "owner", "consultant"); m = get_mat(s, u, mid, True); m.status = "retired"; log(s, u.email, "material.retire", f"material:{mid}"); s.commit(); return {"ok": True}
    @app.get("/materials")
    def list_materials(category: str | None = None, q: str | None = None, supplier: str | None = None, source: str | None = None, verified_only: bool = False, include_retired: bool = False,
                       u=Depends(user), s=Depends(db)):
        qr = s.query(Material)
        if u.role in APPLICANT_SIDE: qr = qr.filter((Material.org_id.is_(None)) | (Material.org_id == u.org_id))
        if category: qr = qr.filter_by(category=category)
        if source: qr = qr.filter_by(source=source)
        if supplier: qr = qr.filter(Material.supplier.ilike(f"%{supplier}%"))
        if q: qr = qr.filter(Material.name.ilike(f"%{q}%"))
        if not include_retired: qr = qr.filter_by(status="active")
        out = [mat_json(m) for m in qr.order_by(Material.category, Material.name).limit(500)]
        if verified_only: out = [m for m in out if m["epd_state"] in ("valid", "expiring")]
        return out
    @app.get("/materials/{mid}")
    def one_material(mid: int, u=Depends(user), s=Depends(db)): return mat_json(get_mat(s, u, mid))
    class BomIn(BaseModel):
        material_id: int; quantity: float; element: str | None = None; supplier: str | None = None; invoice_ref: str | None = None
        recycled_content_pct: float | None = None; note: str | None = None
    @app.post("/buildings/{bid}/materials")
    def add_bom(bid: int, i: BomIn, u=Depends(user), s=Depends(db)):
        need(u, *OPS, "contractor"); b = get_b(s, u, bid); m = s.get(Material, i.material_id)
        if not m or m.status != "active": raise HTTPException(404, "material not found or retired")
        if m.org_id is not None and m.org_id != b.org_id: raise HTTPException(422, "that material belongs to another organisation's catalogue")
        if not (i.quantity > 0 and i.quantity < 1e12): raise HTTPException(422, "quantity must be greater than zero")
        if i.recycled_content_pct is not None and not 0 <= i.recycled_content_pct <= 100: raise HTTPException(422, "recycled_content_pct must be 0..100")
        x = BuildingMaterial(building_id=bid, **i.model_dump(), entered_by=u.email); s.add(x); s.flush()
        log(s, u.email, "bom.add", f"building:{bid}", {"material": m.name, "quantity": i.quantity}); s.commit(); return {"id": x.id}
    def bom_lines(s, bid):
        rows = s.query(BuildingMaterial).filter_by(building_id=bid).order_by(BuildingMaterial.id).all()
        mats = as_system(s, lambda: {m.id: m for m in s.query(Material).filter(Material.id.in_([r.material_id for r in rows] or [-1]))})      # catalogue rows of other organisations are hidden by row-level security
        return [(r, mats[r.material_id]) for r in rows if r.material_id in mats]
    @app.get("/buildings/{bid}/materials")
    def list_bom(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid)
        return [{"id": r.id, "material": m.name, "material_id": m.id, "category": m.category, "unit": m.unit, "quantity": r.quantity, "element": r.element, "supplier": r.supplier or m.supplier, "invoice_ref": r.invoice_ref,
                 "recycled_content_pct": r.recycled_content_pct if r.recycled_content_pct is not None else m.recycled_content_pct, "epd_state": MA.epd_state(m), "entered_by": r.entered_by} for r, m in bom_lines(s, bid)]
    @app.delete("/buildings/{bid}/materials/{lid}")
    def del_bom(bid: int, lid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS, "contractor"); get_b(s, u, bid); x = s.get(BuildingMaterial, lid)
        if not x or x.building_id != bid: raise HTTPException(404, "not found")
        if u.role == "contractor" and x.entered_by != u.email: raise HTTPException(403, "contractors can remove only their own lines")
        s.delete(x); log(s, u.email, "bom.delete", f"building:{bid}", {"line": lid}); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/materials-summary")
    def bom_summary(bid: int, u=Depends(user), s=Depends(db)):
        b = get_b(s, u, bid); d = MA.rollup(bom_lines(s, bid), b.built_up_area); d["building"] = {"id": b.id, "name": b.name, "area_m2": b.built_up_area}; return d
    @app.post("/buildings/{bid}/materials-summary/record")
    def record_bom(bid: int, u=Depends(user), s=Depends(db)):
        need(u, *OPS); b = get_b(s, u, bid); d = MA.rollup(bom_lines(s, bid), b.built_up_area)
        if not d["lines"]: raise HTTPException(409, "the bill of quantities is empty")
        s.add(CalcResult(building_id=bid, indicator="embodied_carbon", value=d["total_tco2e"], unit="tCO2e", basis="calculated", period="",
                         inputs={"by_stage_tco2e": d["by_stage_tco2e"], "stage_coverage": d["stage_coverage"], "data_quality": d["data_quality"], "lines": d["lines"]}, method="bill of quantities x catalogue GWP (EPD / generic) by life-cycle stage"))
        out = {"embodied_carbon": d["total_tco2e"]}
        if d["recycled_content"]:
            s.add(CalcResult(building_id=bid, indicator="recycled_content", value=d["recycled_content"]["pct_by_mass"], unit="%", basis="calculated", period="", inputs=d["recycled_content"], method="mass-weighted recycled content of the bill of quantities")); out["recycled_content"] = d["recycled_content"]["pct_by_mass"]
        log(s, u.email, "bom.record", f"building:{bid}", out); s.commit(); return out
    # net-zero evaluation
    class NzEnergy(BaseModel): generation_kwh: float; grid_kwh: float
    class NzWater(BaseModel): alternative_kl: float; supply_kl: float
    class NzWaste(BaseModel): diversion_pct: float; total_kg: float | None = None
    class NzCarbon(BaseModel): gross_tco2e: float; offsets_tco2e: float = 0
    class NzIn(BaseModel): energy: NzEnergy | None = None; water: NzWater | None = None; waste: NzWaste | None = None; carbon: NzCarbon | None = None; record: bool = False
    def nz_inputs(s, b, o):
        inp = {}
        if o and o.energy: inp["energy"] = (o.energy.generation_kwh, o.energy.grid_kwh, "manual figures")
        else:
            sm, _ = consumption(s, b, 12); K = sm.get("kinds", {}); days = (sm.get("window") or {}).get("days") or 0
            ok = days and "electricity" in K and all(K[k]["coverage"] >= 0.9 for k in ("electricity", "solar", "gas") if k in K)
            if ok:
                ann = lambda k: K[k]["total"] * 365 / days if k in K else 0.0
                inp["energy"] = (ann("solar"), ann("electricity") + ann("gas"), f"meters {sm['window']['start']}..{sm['window']['end']}")
            else: inp["energy"] = (None, None, None)
        if o and o.water: inp["water"] = (o.water.alternative_kl, o.water.supply_kl, "manual figures")
        else:
            wb = WT.balance(b.built_up_area, water_months(s, b.id, None, None))
            inp["water"] = (wb["alternative_kl"], wb["supply_kl"], f"water balance ({wb['months_covered']} month(s))") if wb["supply_kl"] > 0 else (None, None, None)
        if o and o.waste: inp["waste"] = (o.waste.diversion_pct, o.waste.total_kg, "manual figure")
        else:
            since = (dt.date.today() - dt.timedelta(days=365)).isoformat(); ws = WS.summary(waste_rows(s, b.id, since, None, "operation"), b.built_up_area)
            inp["waste"] = (ws["indicator"]["value"], ws["total_kg"], "waste register, last 12 months, operation") if ws["indicator"] else (None, None, None)
        if o and o.carbon: inp["carbon"] = (o.carbon.gross_tco2e, o.carbon.offsets_tco2e, "manual figures")
        else:
            r = s.query(CalcResult).filter_by(building_id=b.id, indicator="operational_carbon").order_by(CalcResult.id.desc()).first()
            off = (r.inputs or {}).get("offsets_tco2e", 0) or 0 if r else 0
            inp["carbon"] = (r.value, off if finite.ok(off) else 0, f"operational carbon calculation of {str(r.created)[:10]} ({r.period or 'no period'})") if r and r.value is not None else (None, None, None)
        d = MA.rollup(bom_lines(s, b.id), b.built_up_area)
        if d["lines"]: inp["embodied"] = {"total_tco2e": d["total_tco2e"], "intensity_kgco2e_per_m2": d.get("intensity_kgco2e_per_m2"), "source": "bill of quantities"}
        else:
            r = s.query(CalcResult).filter_by(building_id=b.id, indicator="embodied_carbon").order_by(CalcResult.id.desc()).first()
            if r and r.value is not None: inp["embodied"] = {"total_tco2e": r.value, "intensity_kgco2e_per_m2": round(r.value * 1000 / b.built_up_area, 1) if b.built_up_area else None, "source": f"calculation of {str(r.created)[:10]}"}
        return inp
    def nz_quality(s, b, o, r):
        """Add data-quality context to the net-zero dimensions: how old the carbon calculation is, whether its emission factors are still approved, offsets are self-declared, and strict (reuse+recycle) waste diversion."""
        d = r["dimensions"]
        if not (o and o.carbon) and d["carbon"].get("status") != "no_data":
            c = s.query(CalcResult).filter_by(building_id=b.id, indicator="operational_carbon").order_by(CalcResult.id.desc()).first()
            if c:
                age = (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - c.created).days if c.created else None; q = {"calculated": str(c.created)[:10], "age_days": age, "period": c.period or None, "stale": bool(age is not None and age > 400), "factor_issues": []}
                for fu in (c.inputs or {}).get("lines", []):
                    f = s.get(EmissionFactor, fu.get("factor_id"))
                    if not f: q["factor_issues"].append(f"factor {fu.get('factor_id')} no longer exists")
                    elif f.status != "approved": q["factor_issues"].append(f"factor {f.id} is now {f.status}")
                if q["stale"]: q["note"] = "The operational carbon calculation is more than 13 months old; recalculate before relying on this result."
                d["carbon"]["data_quality"] = q
        if (d["carbon"].get("offsets_tco2e") or 0) > 0: d["carbon"]["offsets_note"] = "Offsets are self-declared; the platform does not verify registry, vintage or retirement."
        if d["waste"].get("status") not in (None, "no_data") and not (o and o.waste):
            since = (dt.date.today() - dt.timedelta(days=365)).isoformat(); ws = WS.summary(waste_rows(s, b.id, since, None, "operation"), b.built_up_area)
            if "strict_diversion_pct" in ws: d["waste"]["strict_diversion_pct"] = ws["strict_diversion_pct"]; d["waste"]["ticket_coverage_pct"] = ws["ticket_coverage_pct"]
    def nz_eval(s, u, bid, o=None):
        b = get_b(s, u, bid); r = NZ.evaluate(nz_inputs(s, b, o)); nz_quality(s, b, o, r); r["building"] = {"id": b.id, "name": b.name}; r["evaluated"] = dt.date.today().isoformat(); r["manual_overrides"] = bool(o and any((o.energy, o.water, o.waste, o.carbon))); return b, r
    @app.get("/buildings/{bid}/net-zero")
    def net_zero(bid: int, u=Depends(user), s=Depends(db)): return nz_eval(s, u, bid)[1]
    @app.post("/buildings/{bid}/net-zero")
    def net_zero_whatif(bid: int, i: NzIn, u=Depends(user), s=Depends(db)):
        """With manual figures: a what-if for design-stage buildings. With record=true the result is stored as a snapshot."""
        if i.record: need(u, *OPS)
        b, r = nz_eval(s, u, bid, i)
        finite_result(r["dimensions"])
        if i.record:
            s.add(NetZeroEval(building_id=bid, overall=r["overall"]["status"], result=r, by=u.email)); log(s, u.email, "netzero.record", f"building:{bid}", {"overall": r["overall"]["status"]}); s.commit()
        return r
    @app.get("/buildings/{bid}/net-zero/history")
    def net_zero_history(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [{"id": e.id, "at": str(e.created)[:19], "by": e.by, "overall": e.overall, "dimensions": {k: v["status"] for k, v in e.result["dimensions"].items()}, "manual_overrides": e.result.get("manual_overrides")}
                                  for e in s.query(NetZeroEval).filter_by(building_id=bid).order_by(NetZeroEval.id.desc())]
    # ---- calculators (Phase 2) ----
    from . import calculators as C
    class CalcIn(BaseModel): building_id: int; indicator: str; inputs: dict; basis: str = "design_estimate"; period: str = ""
    SIMPLE = {"eui": C.eui, "renewable_share": C.renewable_share, "water_intensity": C.water_intensity,
              "water_reuse": C.water_reuse, "rainwater_potential": C.rainwater_potential, "waste_diversion": C.waste_diversion, "green_cover": C.green_cover,
              "ventilation_rate": C.ventilation_rate, "daylight_factor": C.daylight_factor}
    @app.post("/calculations")
    def calc(i: CalcIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "assessor", "admin"); b = s.get(Building, i.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        if i.basis not in ("design_estimate", "measured", "calculated", "self_reported"): raise HTTPException(422, "invalid basis")
        if i.indicator not in SIMPLE: raise HTTPException(422, f"unknown indicator; choose {sorted(SIMPLE)}")
        try: v, unit, method = SIMPLE[i.indicator](**i.inputs)
        except (C.CalcError, TypeError, ZeroDivisionError, OverflowError) as e: raise HTTPException(422, str(e))
        finite_result(v)
        r = CalcResult(building_id=b.id, indicator=i.indicator, value=v, unit=unit, basis=i.basis, inputs=i.inputs, method=method, period=i.period)
        s.add(r); log(s, u.email, "calc", f"building:{b.id}", {"indicator": i.indicator, "value": v}); s.commit()
        return {"id": r.id, "value": v, "unit": unit, "basis": i.basis, "method": method}
    @app.get("/buildings/{bid}/calculations")
    def calcs(bid: int, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        return [{"indicator": r.indicator, "value": r.value, "unit": r.unit, "basis": r.basis, "period": r.period}
                for r in s.query(CalcResult).filter_by(building_id=bid).order_by(CalcResult.id)]
    class EFIn(BaseModel):
        activity: str; unit: str; kg_co2e_per_unit: float; source: str; version: str; year: int; region: str = "IN"; gwp_basis: str = "AR5"
        source_url: str | None = None; valid_from: str | None = None; valid_to: str | None = None; scope: int | None = None; supersedes_id: int | None = None; notes: str | None = None
    PLACEHOLDER_SOURCES = {"test", "sample", "todo", "tbd", "n/a", "na", "none", "unknown", "x", "source", "default", "xxx", "-"}
    def iso_date(v, name):
        try: return dt.date.fromisoformat(v) if v else None
        except ValueError: raise HTTPException(422, f"{name} must be an ISO date (YYYY-MM-DD)")
    def ef_out(e): return {"id": e.id, "activity": e.activity, "unit": e.unit, "kg_co2e_per_unit": e.kg_co2e_per_unit, "source": e.source, "version": e.version, "year": e.year, "region": e.region, "gwp_basis": e.gwp_basis,
                           "status": e.status, "source_url": e.source_url, "valid_from": e.valid_from, "valid_to": e.valid_to, "scope": e.scope, "approved_by": e.approved_by, "approved_at": e.approved_at.isoformat() if e.approved_at else None,
                           "supersedes_id": e.supersedes_id, "notes": e.notes, "created_by": e.created_by, "history": e.history or [], "usable": ef_usable(e) is None,
                           "legacy": e.status == "legacy"}
    def ef_usable(e):
        """None when the factor may be used in a new calculation, else the reason it may not."""
        if e.status != "approved": return f"emission factor {e.id} is {e.status}; only approved factors can be used in new calculations"
        today = dt.date.today()
        if e.valid_from and dt.date.fromisoformat(e.valid_from) > today: return f"emission factor {e.id} is not valid until {e.valid_from}"
        if e.valid_to and dt.date.fromisoformat(e.valid_to) < today: return f"emission factor {e.id} expired on {e.valid_to}"
        return None
    def ef_hist(x, frm, to, by, note=""): x.history = (x.history or []) + [{"at": now().isoformat(), "by": by, "from": frm, "to": to, "note": note[:300]}]
    def ef_check_fields(e):
        if e.kg_co2e_per_unit < 0: raise HTTPException(422, "a factor cannot be negative")
        if e.scope is not None and e.scope not in (1, 2, 3): raise HTTPException(422, "scope must be 1, 2 or 3")
        vf, vt = iso_date(e.valid_from, "valid_from"), iso_date(e.valid_to, "valid_to")
        if vf and vt and vt < vf: raise HTTPException(422, "valid_to is before valid_from")
        if not e.source.strip(): raise HTTPException(422, "a source is required")
    @app.post("/emission-factors")
    def mk_ef(e: EFIn, u=Depends(user), s=Depends(db)):
        """New factors start as drafts. Only approved factors inside their validity window can be used in a new calculation. The platform ships no factor values: an administrator enters them from a cited source."""
        need(u, "admin"); ef_check_fields(e)
        if s.query(EmissionFactor).filter_by(activity=e.activity, unit=e.unit, region=e.region, year=e.year, version=e.version).first(): raise HTTPException(409, "this factor (activity, unit, region, year, version) already exists")
        if e.supersedes_id and not s.get(EmissionFactor, e.supersedes_id): raise HTTPException(404, "superseded factor not found")
        x = EmissionFactor(**e.model_dump(), status="draft", created_by=u.email); ef_hist(x, None, "draft", u.email, "created"); s.add(x); s.flush()
        log(s, u.email, "ef.create", f"ef:{x.id}"); s.commit(); return {"id": x.id, "status": x.status}
    class EFDecision(BaseModel): status: str; note: str = ""
    @app.put("/emission-factors/{fid}/status")
    def ef_status(fid: int, i: EFDecision, u=Depends(user), s=Depends(db)):
        """Approve (needs a citation of at least 15 characters that is not a placeholder, an https source URL, a scope and a validity start date) or retire. Every change is kept in the factor's history."""
        need(u, "admin"); x = s.get(EmissionFactor, fid)
        if not x: raise HTTPException(404)
        if i.status not in ("approved", "retired", "draft"): raise HTTPException(422, "status must be draft, approved or retired")
        if i.status == "draft" and x.status == "approved": raise HTTPException(422, "an approved factor cannot go back to draft; retire it and create a new version")
        if i.status == "retired" and not i.note.strip(): raise HTTPException(422, "retiring a factor needs a reason in the note")
        if i.status == "approved":
            cite = (x.source or "").strip()
            if len(cite) < 15 or cite.lower() in PLACEHOLDER_SOURCES: raise HTTPException(422, "approval needs a full citation (at least 15 characters, not a placeholder)")
            if not (x.source_url or "").lower().startswith("https://"): raise HTTPException(422, "approval needs an https source URL")
            if x.scope not in (1, 2, 3): raise HTTPException(422, "approval needs the factor's scope (1, 2 or 3)")
            vf = iso_date(x.valid_from, "valid_from")
            if not vf: raise HTTPException(422, "approval needs valid_from")
            vt = iso_date(x.valid_to, "valid_to")
            if vt and vt < vf: raise HTTPException(422, "valid_to is before valid_from")
            x.approved_by, x.approved_at = u.email, now()
            if x.supersedes_id and (old := s.get(EmissionFactor, x.supersedes_id)) and old.status == "approved":
                ef_hist(old, old.status, "retired", u.email, f"superseded by factor {x.id}"); old.status = "retired"
        ef_hist(x, x.status, i.status, u.email, i.note); x.status = i.status
        log(s, u.email, "ef.status", f"ef:{fid}", {"status": i.status, "note": i.note[:200]}); s.commit(); return ef_out(x)
    @app.get("/emission-factors")
    def list_ef(status: str | None = None, u=Depends(user), s=Depends(db)):
        q = s.query(EmissionFactor)
        if status: q = q.filter_by(status=status)
        return [ef_out(e) for e in q.order_by(EmissionFactor.id)]
    class GhgLine(BaseModel): factor_id: int; quantity: float; scope: int
    class GhgIn(BaseModel): building_id: int; lines: list[GhgLine]; reductions_tco2e: float = 0; offsets_tco2e: float = 0; period: str = ""
    @app.post("/carbon/operational")
    def carbon(i: GhgIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); b = s.get(Building, i.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        items = []
        for l in i.lines:
            f = s.get(EmissionFactor, l.factor_id)
            if not f: raise HTTPException(404, f"emission factor {l.factor_id}")
            why = ef_usable(f)
            if why: raise HTTPException(422, why)
            if f.scope != l.scope: raise HTTPException(422, f"emission factor {f.id} is a scope {f.scope} factor and cannot be used on a scope {l.scope} line")
            if l.scope not in (1, 2, 3): raise HTTPException(422, "scope must be 1, 2 or 3")
            items.append({"activity": f.activity, "quantity": l.quantity, "factor_kg_per_unit": f.kg_co2e_per_unit, "scope": f"scope{l.scope}"})
        try: g = C.ghg(items); rep = C.carbon_report(g["gross_tco2e"], i.reductions_tco2e, i.offsets_tco2e)
        except C.CalcError as e: raise HTTPException(422, str(e))
        rep["by_scope"] = g["by_scope"]; finite_result(rep)
        rep["factors_used"] = [{"id": l.factor_id, "version": s.get(EmissionFactor, l.factor_id).version, "kg_co2e_per_unit": s.get(EmissionFactor, l.factor_id).kg_co2e_per_unit, "source": s.get(EmissionFactor, l.factor_id).source} for l in i.lines]
        s.add(CalcResult(building_id=b.id, indicator="operational_carbon", value=rep["gross_tco2e"], unit="tCO2e",
                         basis="calculated", inputs=i.model_dump(), method="activity x emission factor", period=i.period))
        log(s, u.email, "carbon.calc", f"building:{b.id}"); s.commit(); return rep
    class MatLine(BaseModel): name: str; quantity: float; factor_kg_per_unit: float | None = None; stage: str = "A1-A3"; factor_id: int | None = None   # factor_id = an approved, in-validity scope 3 registry factor
    class EmbIn(BaseModel): building_id: int; materials: list[MatLine]; basis: str = "design_estimate"
    @app.post("/carbon/embodied")
    def embodied(i: EmbIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "admin"); b = s.get(Building, i.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        lines = []; registry = 0
        for m in i.materials:
            d = m.model_dump(exclude={"factor_id"})
            if m.factor_id is not None:
                f = s.get(EmissionFactor, m.factor_id)
                if not f: raise HTTPException(404, f"emission factor {m.factor_id}")
                why = ef_usable(f)
                if why: raise HTTPException(422, why)
                if f.scope != 3: raise HTTPException(422, f"emission factor {f.id} is a scope {f.scope} factor; embodied carbon uses scope 3 factors")
                d["factor_kg_per_unit"] = f.kg_co2e_per_unit; registry += 1
            elif m.factor_kg_per_unit is None: raise HTTPException(422, f"material '{m.name}' needs a factor_id or a factor_kg_per_unit")
            lines.append(d)
        try: r = C.embodied_carbon(lines)
        except C.CalcError as e: raise HTTPException(422, str(e))
        finite_result(r)
        r["registry_factor_lines"] = registry; r["manual_factor_lines"] = len(lines) - registry
        r["data_quality_note"] = "all lines use approved registry factors" if registry == len(lines) else "lines with a manually typed factor are unverified; use catalogue/registry factors for reporting"
        s.add(CalcResult(building_id=b.id, indicator="embodied_carbon", value=r["total_tco2e"], unit="tCO2e", basis=i.basis,
                         inputs={**i.model_dump(), "by_stage_tco2e": r["by_stage_tco2e"]}, method="sum(quantity x factor) by life-cycle stage", period=""))
        log(s, u.email, "carbon.embodied", f"building:{b.id}"); s.commit(); return r

    class Driver(BaseModel): name: str; baseline: float; reporting: float; weight: float
    class SaveIn(BaseModel): building_id: int; baseline_year: str; reporting_year: str; baseline_kwh: float; actual_kwh: float; drivers: list[Driver] = []
    @app.post("/energy/savings")
    def savings(i: SaveIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "assessor", "admin"); b = s.get(Building, i.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        if i.baseline_year == i.reporting_year: raise HTTPException(422, "baseline and reporting year must differ")
        try: r = C.energy_savings(i.baseline_kwh, i.actual_kwh, [d.model_dump() for d in i.drivers])
        except (C.CalcError, ZeroDivisionError, OverflowError) as e: raise HTTPException(422, str(e))
        finite_result(r)
        s.add(CalcResult(building_id=b.id, indicator="energy_savings", value=r["savings_kwh"], unit="kWh", basis="calculated",
                         inputs=i.model_dump(), method="normalised baseline minus actual", period=f"{i.baseline_year}->{i.reporting_year}"))
        log(s, u.email, "energy.savings", f"building:{b.id}"); s.commit(); return r

    # ---- GIS and climate screening ----
    from . import geo as G
    class BoundaryIn(BaseModel): ring: list[list[float]]
    @app.post("/buildings/{bid}/boundary")
    def boundary(bid: int, p: BoundaryIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant"); b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        if len(p.ring) > G.MAX_SITE_POINTS + 1: raise HTTPException(422, f"a site boundary may have at most {G.MAX_SITE_POINTS} points; simplify the outline")
        try:
            ring = G.parse_ring(p.ring)
            if G.self_intersects(ring): raise G.GeoError("polygon edges cross each other")
            area = G.area_m2(ring)
            if area < 1: raise G.GeoError("polygon area is effectively zero")
        except G.GeoError as e: raise HTTPException(422, str(e))
        lat, lon = G.centroid(ring); warn = []
        if b.lat is None or b.lon is None: warn.append("the building has no registered coordinates to compare with the boundary")
        elif not G.point_in_ring(b.lon, b.lat, ring): warn.append("registered building coordinates fall outside the boundary")
        s.add(SiteBoundary(building_id=bid, ring=ring, area_m2=area, by=u.email))
        log(s, u.email, "boundary.set", f"building:{bid}", {"area_m2": round(area, 1)}); s.commit()
        return {"area_m2": round(area, 1), "centroid": {"lat": lat, "lon": lon}, "warnings": warn}
    HAZARDS = {"flood", "heat", "cyclone", "coastal", "landslide", "water_stress", "air_quality", "biodiversity"}
    LEVELS = ("low", "moderate", "high", "very_high")
    TYPES = ("observed", "historical", "modelled", "projected", "professional")
    class ClimIn(BaseModel):
        hazard: str; level: str; evidence_type: str; source: str; source_date: str; resolution: str = ""; notes: str = ""
    @app.post("/buildings/{bid}/climate")
    def add_clim(bid: int, c: ClimIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "assessor"); b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        if c.hazard not in HAZARDS: raise HTTPException(422, f"hazard must be one of {sorted(HAZARDS)}")
        if c.level not in LEVELS: raise HTTPException(422, f"level must be one of {LEVELS}")
        if c.evidence_type not in TYPES: raise HTTPException(422, f"evidence_type must be one of {TYPES}")
        if not c.source.strip(): raise HTTPException(422, "source is required: indicators must be traceable")
        x = ClimateIndicator(building_id=bid, by=u.email, **c.model_dump()); s.add(x); s.flush()
        log(s, u.email, "climate.add", f"indicator:{x.id}"); s.commit(); return {"id": x.id}
    @app.get("/buildings/{bid}/climate-profile")
    def profile(bid: int, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        rows = s.query(ClimateIndicator).filter_by(building_id=bid).order_by(ClimateIndicator.id).all()
        out = {}
        for h in sorted(HAZARDS):
            mine = [r for r in rows if r.hazard == h]
            if not mine: out[h] = {"status": "requires assessment", "indicators": []}; continue
            out[h] = {"status": "assessed", "indicators": [{"level": r.level, "evidence_type": r.evidence_type, "source": r.source,
                      "source_date": r.source_date, "resolution": r.resolution} for r in mine],
                      "highest_level": max((r.level for r in mine), key=LEVELS.index),
                      "note": "indicators of different evidence types are shown separately, never averaged"}
        bnd = s.query(SiteBoundary).filter_by(building_id=bid).order_by(SiteBoundary.id.desc()).first()
        return {"building": b.code, "site_area_m2": round(bnd.area_m2, 1) if bnd else None, "hazards": out,
                "disclaimer": "Screening only; supplements, and does not replace, engineering assessment and framework criteria."}

    # ---- hazard layers and GIS screening ----
    import hashlib as _hl
    class LayerIn(BaseModel):
        name: str; hazard: str; provider: str; source_url: str | None = None; licence: str | None = None; terms_verified: bool = False; version: str | None = None
        data_year: int | None = None; resolution: str | None = None; geojson: dict
    def layer_out(x, features=False):
        d = {"id": x.id, "name": x.name, "hazard": x.hazard, "provider": x.provider, "source_url": x.source_url, "licence": x.licence, "terms_verified": x.terms_verified, "version": x.version, "data_year": x.data_year,
             "resolution": x.resolution, "status": x.status, "feature_count": x.feature_count, "holes_ignored": x.holes_ignored, "sha256": x.sha256, "uploaded_by": x.uploaded_by, "approved_by": x.approved_by, "history": x.history or []}
        if features: d["features"] = x.features
        return d
    @app.post("/geo-layers")
    def mk_layer(i: LayerIn, u=Depends(user), s=Depends(db)):
        """Admin uploads a hazard layer (GeoJSON polygons with properties.level). It starts as a draft; the platform ships no hazard data."""
        need(u, "admin")
        if i.hazard not in HAZARDS: raise HTTPException(422, f"hazard must be one of {sorted(HAZARDS)}")
        if not i.name.strip() or not i.provider.strip(): raise HTTPException(422, "name and provider are required")
        try: feats, holes = G.parse_feature_collection(i.geojson, LEVELS)
        except G.GeoError as e: raise HTTPException(422, str(e))
        x = GeoLayer(name=i.name.strip(), hazard=i.hazard, provider=i.provider.strip(), source_url=i.source_url, licence=i.licence, terms_verified=i.terms_verified, version=i.version, data_year=i.data_year, resolution=i.resolution,
                     status="draft", features=feats, feature_count=len(feats), holes_ignored=holes, sha256=_hl.sha256(json.dumps(i.geojson, sort_keys=True).encode()).hexdigest(), uploaded_by=u.email,
                     history=[{"at": now().isoformat(), "by": u.email, "from": None, "to": "draft", "note": "uploaded"}]); s.add(x); s.flush()
        log(s, u.email, "geolayer.create", f"layer:{x.id}", {"hazard": i.hazard, "features": len(feats)}); s.commit(); return layer_out(x)
    class LayerDecision(BaseModel): status: str; note: str = ""
    @app.put("/geo-layers/{lid}/status")
    def layer_status(lid: int, i: LayerDecision, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(GeoLayer, lid)
        if not x: raise HTTPException(404)
        if i.status not in ("approved", "retired"): raise HTTPException(422, "status must be approved or retired")
        if i.status == "approved":
            if not (x.source_url or "").lower().startswith("https://"): raise HTTPException(422, "approval needs an https source URL")
            if not (x.licence or "").strip(): raise HTTPException(422, "approval needs the licence the data is published under")
            if not x.terms_verified: raise HTTPException(422, "approval needs terms_verified: confirm the licence permits this use")
            if not x.data_year: raise HTTPException(422, "approval needs the data year")
            x.approved_by = u.email
        elif not i.note.strip(): raise HTTPException(422, "retiring a layer needs a reason in the note")
        x.history = (x.history or []) + [{"at": now().isoformat(), "by": u.email, "from": x.status, "to": i.status, "note": i.note[:300]}]; x.status = i.status
        log(s, u.email, "geolayer.status", f"layer:{lid}", {"status": i.status}); s.commit(); return layer_out(x)
    @app.get("/geo-layers")
    def list_layers(u=Depends(user), s=Depends(db)): return [layer_out(x) for x in s.query(GeoLayer).order_by(GeoLayer.id)]
    @app.get("/buildings/{bid}/hazard-screen")
    def hazard_screen(bid: int, u=Depends(user), s=Depends(db)):
        """Screen the building's coordinates and site boundary against every APPROVED hazard layer. Hazards with no layer are reported as 'no data', never as low. Results are screening only and are not written to the climate profile."""
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b); bnd = s.query(SiteBoundary).filter_by(building_id=bid).order_by(SiteBoundary.id.desc()).first()
        if not bnd and (b.lat is None or b.lon is None): raise HTTPException(422, "the building needs a latitude and longitude, or a site boundary, to be screened")
        layers = s.query(GeoLayer).filter_by(status="approved").order_by(GeoLayer.id).all(); out = {}
        for h in sorted(HAZARDS):
            ls = [l for l in layers if l.hazard == h]
            if not ls: out[h] = {"status": "no data", "note": "no approved layer for this hazard; this is NOT a low-risk result"}; continue
            res = []
            for l in ls:
                r = G.screen_site(bnd.ring if bnd else None, b.lon, b.lat, l.features, LEVELS)
                res.append({"layer_id": l.id, "layer": l.name, "provider": l.provider, "licence": l.licence, "data_year": l.data_year, "resolution": l.resolution, "version": l.version, **r,
                            "outside_layer": r["highest_level"] is None})
            lv = [r["highest_level"] for r in res if r["highest_level"]]
            out[h] = {"status": "screened", "highest_level": max(lv, key=LEVELS.index) if lv else None, "layers": res,
                      "note": "layers are shown separately; a point outside every polygon of a layer means the layer records no hazard there, which is only as good as that layer's coverage"}
        return {"building": b.code, "site_boundary": bool(bnd), "hazards": out, "disclaimer": "Screening only; it does not replace a site-specific assessment. Confirm any result before recording it in the climate profile."}
    # ---- climate data connectors ----
    from . import climatedata as CD
    def cd_out(x, full=False):
        d = {"id": x.id, "provider": x.provider, "year_from": x.year_from, "year_to": x.year_to, "coordinates_sent": {"lat": x.lat_sent, "lon": x.lon_sent}, "source_url": x.source_url, "licence": x.licence,
             "status": x.status, "error": x.error, "response_sha256": x.response_sha256, "summary": x.summary, "fetched_by": x.fetched_by, "fetched": x.created.isoformat() if x.created else None}
        if full: d["monthly"] = x.monthly
        return d
    def assigned_if_assessor(s, u, b):
        """A lookup sends the building's location to an outside service, so an assessor may only start one for a building they are assigned to."""
        if u.role == "assessor" and not s.query(Application).filter_by(building_id=b.id, assessor_id=u.id).first(): raise HTTPException(403, "only for buildings assigned to you")
    class CDIn(BaseModel): provider: str; years: int = 10
    @app.post("/buildings/{bid}/climate-data")
    def fetch_climate(bid: int, i: CDIn, u=Depends(user), s=Depends(db)):
        """Fetch observed monthly temperature and precipitation for the building's location (rounded to 3 decimals) from one provider and keep it with its provenance. Switched off unless CLIMATE_DATA_ENABLED=1."""
        need(u, "owner", "consultant", "assessor"); b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        assigned_if_assessor(s, u, b)
        if os.environ.get("CLIMATE_DATA_ENABLED") != "1": raise HTTPException(404, "climate data fetching is switched off (the administrator can set CLIMATE_DATA_ENABLED=1; it sends the building's rounded coordinates to the chosen provider)")
        if i.provider not in CD.FETCH: raise HTTPException(422, f"provider must be one of {sorted(CD.FETCH)}")
        if not CD.MIN_YEARS <= i.years <= CD.MAX_YEARS: raise HTTPException(422, f"years must be {CD.MIN_YEARS}..{CD.MAX_YEARS}")
        if b.lat is None or b.lon is None: raise HTTPException(422, "the building needs a latitude and longitude")
        last = s.query(ClimateData).filter_by(building_id=bid, provider=i.provider).order_by(ClimateData.id.desc()).first()
        if last and last.created and (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - last.created).total_seconds() < 600 and last.status == "ok" and last.year_to - last.year_from + 1 == i.years: return cd_out(last)   # reuse a fresh identical fetch
        y1 = dt.date.today().year - 1; y0 = y1 - i.years + 1; meta = CD.PROVIDERS[i.provider]
        x = ClimateData(building_id=bid, provider=i.provider, year_from=y0, year_to=y1, lat_sent=round(b.lat, 3), lon_sent=round(b.lon, 3), source_url=meta["source_page"], licence=meta["licence"], fetched_by=u.email)
        try:
            monthly, raw = CD.FETCH[i.provider](b.lat, b.lon, y0, y1)
            if not monthly: raise CD.ClimateError("the provider returned no data")
            x.monthly, x.summary, x.response_sha256, x.status = monthly, CD.summarise(monthly), CD.digest(raw), "ok"
        except CD.ClimateError as e: x.status, x.error = "failed", str(e)[:300]
        s.add(x); log(s, u.email, "climate.fetch", f"building:{bid}", {"provider": i.provider, "status": x.status}); s.commit()
        if x.status == "failed": raise HTTPException(502, x.error)
        return cd_out(x)
    @app.get("/buildings/{bid}/climate-data")
    def get_climate_data(bid: int, full: bool = False, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b); return [cd_out(x, full) for x in s.query(ClimateData).filter_by(building_id=bid).order_by(ClimateData.id.desc()).limit(20)]
    # ---- land cover around a building (Bhuvan) ----
    from . import bhuvan as BH
    def lc_out(x, rows=False):
        area = ("the building's point" if x.theme == "point" else f"{(x.summary or {}).get('district') or 'the chosen'} district" if x.theme == "district"
                else "site boundary" if not x.radius_m else f"{x.radius_m} m around the building")
        d = {"id": x.id, "theme": x.theme, "scale": BH.THEMES[x.theme]["scale"], "radius_m": x.radius_m, "area": area,
             "year": x.year, "status": x.status, "error": x.error, "summary": x.summary, "source_url": x.source_url, "response_sha256": x.response_sha256,
             "fetched_by": x.fetched_by, "fetched": x.created.isoformat() if x.created else None, "note": BH.TERMS_NOTE}
        if rows: d["rows"] = x.rows; d["geometry_sent"] = x.geometry_sent
        return d
    class LandIn(BaseModel): theme: str = "250k"; radius_m: int = 1000; year: str = "all"; token: str | None = None; distcode: str | None = None
    @app.get("/bhuvan/districts")
    def bhuvan_districts(u=Depends(user)):
        if os.environ.get("BHUVAN_ENABLED") != "1": raise HTTPException(404, "Bhuvan lookups are switched off")
        try: return BH.districts()
        except BH.BhuvanError as e: raise HTTPException(502, str(e))
    @app.post("/buildings/{bid}/land-cover")
    def fetch_land_cover(bid: int, i: LandIn, u=Depends(user), s=Depends(db)):
        """Ask Bhuvan for land-cover areas around the building (radius_m) or inside its site boundary (radius_m=0). Sends that polygon to NRSC. Off unless BHUVAN_ENABLED=1."""
        need(u, "owner", "consultant", "assessor"); b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        assigned_if_assessor(s, u, b)
        if os.environ.get("BHUVAN_ENABLED") != "1": raise HTTPException(404, "Bhuvan lookups are switched off (the administrator can set BHUVAN_ENABLED=1; a lookup sends the chosen area's coordinates to NRSC)")
        if i.theme not in BH.THEMES: raise HTTPException(422, f"theme must be one of {sorted(BH.THEMES)}")
        compare = i.year in ("all", "compare")
        if i.theme in ("250k", "point") and not compare and i.year not in BH.YEARS: raise HTTPException(422, f"year must be 'all' (first and latest) or one of {BH.YEARS[0]} .. {BH.YEARS[-1]}")
        year = i.year if i.theme in ("250k", "point") else ""; radius = None; ring = None; distcode = (i.distcode or "").strip()
        bnd = s.query(SiteBoundary).filter_by(building_id=bid).order_by(SiteBoundary.id.desc()).first()
        if i.theme == "district":
            year = "1112" if compare else i.year
            if year not in BH.DISTRICT_YEARS: raise HTTPException(422, f"district figures exist for {', '.join(BH.DISTRICT_YEARS)}")
            if not (distcode.isdigit() and len(distcode) == 4): raise HTTPException(422, "choose a district (its Bhuvan code has four digits)")
            sent = f"distcode={distcode}"
        elif i.theme == "point":
            if b.lat is not None and b.lon is not None: lat, lon = b.lat, b.lon
            elif bnd: lat, lon = G.centroid(bnd.ring)
            else: raise HTTPException(422, "the building needs a latitude and longitude")
            sent = f"POINT({lon:.5f} {lat:.5f})"
        else:
            radius = i.radius_m
            if radius and not BH.MIN_RADIUS_M <= radius <= BH.MAX_RADIUS_M: raise HTTPException(422, f"radius_m must be 0 (site boundary) or {BH.MIN_RADIUS_M}..{BH.MAX_RADIUS_M}")
            if not radius:
                if not bnd: raise HTTPException(422, "no site boundary yet: add one on the Map page, or choose a distance around the building")
                ring = bnd.ring
            else:
                if bnd: lat, lon = G.centroid(bnd.ring)
                elif b.lat is not None and b.lon is not None: lat, lon = b.lat, b.lon
                else: raise HTTPException(422, "the building needs a latitude and longitude")
                ring = BH.circle(lat, lon, radius)
            sent = BH.wkt(ring)
        token = (i.token or "").strip() or os.environ.get(BH.THEMES[i.theme]["token_env"], "")
        if not token or len(token) > 200: raise HTTPException(422, f"a Bhuvan access token for this service is needed: sign in at {BH.DOC_PAGE}, choose Access Token, and paste it here")
        x = LandCover(building_id=bid, theme=i.theme, radius_m=radius, geometry_sent=sent, year=year, source_url=BH.DOC_PAGE, fetched_by=u.email)
        try:
            if i.theme == "point":
                found = []; raws = []
                for y in ([BH.YEARS[0], BH.YEARS[-1]] if compare else [i.year]):
                    name, raw = BH.fetch_point(lat, lon, y, token); raws.append(raw)
                    if name: found.append({"year": y, "class": name})
                x.rows, x.summary, x.response_sha256 = found, {"latest": None, "change": None, "point": found}, BH.digest(raws)
                x.status = "ok" if found else "no data"
            elif i.theme == "district":
                name, rows, raw = BH.fetch_district(distcode, year, token)
                x.rows, x.summary, x.response_sha256 = rows, {**BH.summarise(rows), "district": name, "code": distcode}, BH.digest(raw)
                x.status = "ok" if x.summary["latest"] else "no data"
            else:
                rows, raw = BH.fetch(i.theme, ring, year, token)
                x.rows, x.summary, x.response_sha256 = rows, BH.summarise(rows), BH.digest(raw)
                x.status = "ok" if x.summary["latest"] else "no data"
        except BH.BhuvanError as e: x.status, x.error = "failed", str(e)[:300]
        s.add(x); log(s, u.email, "landcover.fetch", f"building:{bid}", {"theme": i.theme, "radius_m": radius, "status": x.status}); s.commit()
        if x.status == "failed": raise HTTPException(502, x.error)
        return lc_out(x, True)
    @app.get("/buildings/{bid}/land-cover")
    def get_land_cover(bid: int, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        return {"enabled": os.environ.get("BHUVAN_ENABLED") == "1", "themes": {k: v["name"] for k, v in BH.THEMES.items()}, "token_page": BH.DOC_PAGE,
                "records": [lc_out(x, True) for x in s.query(LandCover).filter_by(building_id=bid).order_by(LandCover.id.desc()).limit(30)]}

    # ---- attachments (photos / PDFs) ----
    from . import storage as ST
    class AttIn(BaseModel): building_id: int; entity: str; filename: str; content_base64: str
    @app.post("/attachments")
    def attach(a: AttIn, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "assessor", "contractor", "facility_manager"); b = s.get(Building, a.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        kind, _, ref = a.entity.partition(":")
        if kind not in ("inspection", "nc") or not ref.isdigit(): raise HTTPException(422, "entity must look like inspection:<id> or nc:<id>")
        target = s.get(Inspection if kind == "inspection" else NonConformance, int(ref))
        if not target or target.building_id != b.id: raise HTTPException(404, "entity not found on this building")
        try: data = ST.decode(a.content_base64); mime = ST.sniff(data); h = put_file(s, u, data)
        except ST.StorageError as e: raise HTTPException(422, str(e))
        x = Attachment(building_id=b.id, entity=a.entity, sha256=h, mime=mime, size=len(data), original_name=a.filename[:200], by=u.email)
        s.add(x); s.flush(); log(s, u.email, "attachment.add", a.entity, {"sha256": h}); s.commit()
        return {"id": x.id, "sha256": h, "mime": mime, "size": len(data)}
    @app.get("/attachments/{aid}")
    def get_att(aid: int, u=Depends(user), s=Depends(db)):
        x = s.get(Attachment, aid)
        if not x: raise HTTPException(404)
        own(s, u, s.get(Building, x.building_id))
        try: data = get_file(s, x.sha256)
        except ST.StorageError: raise HTTPException(404, "file missing")
        return Response(data, media_type=x.mime, headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})
    @app.get("/buildings/{bid}/attachments")
    def list_att(bid: int, entity: str | None = None, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b); q = s.query(Attachment).filter_by(building_id=bid)
        if entity: q = q.filter_by(entity=entity)
        return [{"id": x.id, "entity": x.entity, "mime": x.mime, "size": x.size, "name": x.original_name, "sha256": x.sha256} for x in q]

    # ---- site inspection and non-conformance (construction monitoring) ----
    class InspIn(BaseModel): building_id: int; notes: str; lat: float; lon: float; photo_content: str | None = None; kind: str | None = None; checklist: list[dict] | None = None
    @app.post("/inspections")
    def inspect(i: InspIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor", "consultant", "owner", "contractor"); b = s.get(Building, i.building_id)
        if not b: raise HTTPException(404)
        own(s, u, b)
        h = hashlib.sha256(i.photo_content.encode()).hexdigest() if i.photo_content else None
        try: cl, failed = CN.check_inspection(i.kind, i.checklist)
        except CN.ConstructionError as e: raise HTTPException(422, str(e))
        x = Inspection(building_id=b.id, inspector=u.email, notes=i.notes, lat=i.lat, lon=i.lon, photo_sha256=h, kind=i.kind, checklist=cl)
        s.add(x); s.flush(); log(s, u.email, "inspection.create", f"inspection:{x.id}", {"kind": i.kind, "failed": failed}); s.commit(); return {"id": x.id, "photo_sha256": h, "failed_items": failed}
    @app.get("/inspection-templates")
    def inspection_templates(u=Depends(user)): return {"templates": CN.INSPECTION_TEMPLATES, "results": list(CN.RESULTS)}
    @app.get("/buildings/{bid}/inspections")
    def list_inspections(bid: int, u=Depends(user), s=Depends(db)):
        get_b(s, u, bid); return [{"id": x.id, "inspector": x.inspector, "notes": x.notes, "kind": x.kind, "checklist": x.checklist, "failed_items": sum(1 for r in (x.checklist or []) if r["result"] == "fail"), "at": str(x.created)} for x in s.query(Inspection).filter_by(building_id=bid).order_by(Inspection.id.desc())]
    class NCIn(BaseModel): inspection_id: int; credit_code: str; description: str; responsible: str; due: str
    @app.post("/non-conformances")
    def mk_nc(n: NCIn, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); ins = s.get(Inspection, n.inspection_id)
        if not ins: raise HTTPException(404, "inspection")
        x = NonConformance(building_id=ins.building_id, **n.model_dump()); s.add(x); s.flush()
        log(s, u.email, "nc.open", f"nc:{x.id}"); s.commit(); return {"id": x.id, "code": f"NC-{x.id:05d}"}
    class NCAct(BaseModel): corrective_action: str
    @app.post("/non-conformances/{nid}/action")
    def nc_action(nid: int, a: NCAct, u=Depends(user), s=Depends(db)):
        need(u, "owner", "consultant", "contractor"); x = s.get(NonConformance, nid)
        if not x: raise HTTPException(404)
        b = s.get(Building, x.building_id); own(s, u, b)
        if x.status != "Open": raise HTTPException(409, x.status)
        x.corrective_action, x.status = a.corrective_action, "Action taken"
        log(s, u.email, "nc.action", f"nc:{nid}"); s.commit(); return {"status": x.status}
    class NCClose(BaseModel): closure_evidence: str
    @app.post("/non-conformances/{nid}/close")
    def nc_close(nid: int, a: NCClose, u=Depends(user), s=Depends(db)):
        need(u, "assessor"); x = s.get(NonConformance, nid)
        if not x: raise HTTPException(404)
        if x.status != "Action taken": raise HTTPException(409, "corrective action must be recorded first")
        x.closure_evidence_sha256 = hashlib.sha256(a.closure_evidence.encode()).hexdigest(); x.status = "Verified closed"
        log(s, u.email, "nc.close", f"nc:{nid}"); s.commit(); return {"status": x.status}
    @app.get("/buildings/{bid}/non-conformances")
    def list_nc(bid: int, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404)
        own(s, u, b)
        return [{"code": f"NC-{n.id:05d}", "credit": n.credit_code, "status": n.status, "due": n.due} for n in s.query(NonConformance).filter_by(building_id=bid)]

    # ---- project teams: cross-organisation access to one building ----
    ACCESS = ("view", "contribute", "manage")
    def can_manage_team(s, u, b):
        if u.role == "admin": return True
        if u.org_id == b.org_id and u.role in ("owner", "consultant"): return True
        m = member(s, u, b.id); return bool(m and m.access == "manage" and u.role in APPLICANT_SIDE)
    def team_building(s, u, bid):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404, "not found")
        own(s, u, b)
        if not can_manage_team(s, u, b): raise HTTPException(403, "only the owning organisation, an admin or a project manager can manage the team")
        return b
    class TeamIn(BaseModel): email: str; access: str = "view"
    class TeamEdit(BaseModel): access: str
    @app.post("/buildings/{bid}/team")
    def team_add(bid: int, i: TeamIn, u=Depends(user), s=Depends(db)):
        b = team_building(s, u, bid)
        if i.access not in ACCESS: raise HTTPException(422, f"access must be one of {ACCESS}")
        t_ = as_system(s, lambda: s.query(User).filter_by(email=i.email).first())
        if not t_ or not t_.is_active: raise HTTPException(404, "no active user with that email")
        if t_.role not in APPLICANT_SIDE: raise HTTPException(422, f"a {t_.role} cannot join a project team: that role already has access through its own function")
        if t_.org_id == b.org_id: raise HTTPException(409, "this user already has access through the building's organisation")
        if as_system(s, lambda: s.query(ProjectMember).filter_by(building_id=bid, user_id=t_.id).first()): raise HTTPException(409, "already on the team; change their access instead")
        s.add(ProjectMember(building_id=bid, user_id=t_.id, access=i.access, added_by=u.email))
        notify(s, t_.id, "project_team_added", f"You were added to the project team of {b.name} ({b.code}) with {i.access} access.", f"building:{bid}", f"team:{bid}:{t_.id}:{i.access}")
        log(s, u.email, "team.add", f"building:{bid}", {"user": t_.email, "access": i.access}); s.commit(); return {"ok": True}
    @app.get("/buildings/{bid}/team")
    def team_list(bid: int, u=Depends(user), s=Depends(db)):
        team_building(s, u, bid)
        def rows():
            return [dict(user_id=m.user_id, email=x.email, role=x.role, org_id=x.org_id, access=m.access, added_by=m.added_by, added_at=str(m.added_at))
                    for m, x in s.query(ProjectMember, User).join(User, User.id == ProjectMember.user_id).filter(ProjectMember.building_id == bid).order_by(ProjectMember.id)]
        return as_system(s, rows)
    @app.put("/buildings/{bid}/team/{uid}")
    def team_edit(bid: int, uid: int, i: TeamEdit, u=Depends(user), s=Depends(db)):
        team_building(s, u, bid)
        if i.access not in ACCESS: raise HTTPException(422, f"access must be one of {ACCESS}")
        m = as_system(s, lambda: s.query(ProjectMember).filter_by(building_id=bid, user_id=uid).first())
        if not m: raise HTTPException(404, "not on the team")
        if uid == u.id: raise HTTPException(409, "you cannot change your own access")
        old = m.access; m.access = i.access; log(s, u.email, "team.edit", f"building:{bid}", {"user_id": uid, "from": old, "to": i.access}); s.commit(); return {"ok": True}
    @app.delete("/buildings/{bid}/team/{uid}")
    def team_remove(bid: int, uid: int, u=Depends(user), s=Depends(db)):
        b = s.get(Building, bid)
        if not b: raise HTTPException(404, "not found")
        if uid != u.id: team_building(s, u, bid)          # anyone may leave a project; removing others needs team-manager rights
        m = as_system(s, lambda: s.query(ProjectMember).filter_by(building_id=bid, user_id=uid).first())
        if not m: raise HTTPException(404, "not on the team")
        s.delete(m); log(s, u.email, "team.remove", f"building:{bid}", {"user_id": uid}); s.commit(); return {"ok": True}
    @app.get("/my/projects")
    def my_projects(u=Depends(user), s=Depends(db)):
        return [dict(building_id=b.id, code=b.code, name=b.name, access=m.access) for m, b in s.query(ProjectMember, Building).join(Building, Building.id == ProjectMember.building_id).filter(ProjectMember.user_id == u.id)]
    # ---- list endpoints for the UI ----
    @app.get("/buildings")
    def list_b(u=Depends(user), s=Depends(db)):
        return [{"id": b.id, "code": b.code, "name": b.name, "category": b.category, "stage": b.stage} for b in s.query(Building) if u.role not in APPLICANT_SIDE or sees(s, u, b)]
    @app.get("/applications")
    def list_a(u=Depends(user), s=Depends(db)):
        out = []
        for a in s.query(Application):
            b = s.get(Building, a.building_id)
            if u.role in APPLICANT_SIDE and not sees(s, u, b): continue
            if u.role == "assessor" and a.assessor_id != u.id: continue
            if u.role == "reviewer" and a.reviewer_id != u.id: continue
            out.append({"id": a.id, "building": b.name, "status": a.status, "version_id": a.version_id})
        return out
    @app.get("/applications/{aid}")
    def app_detail(aid: int, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); v = s.get(FrameworkVersion, a.version_id); cr = {c.id: c for c in v.credits}
        return {"id": a.id, "status": a.status, "credits": [
            {"credit_id": x.credit_id, "code": cr[x.credit_id].code, "name": cr[x.credit_id].name,
             "mandatory": cr[x.credit_id].mandatory, "max": cr[x.credit_id].max_points,
             "claimed": x.claimed_points, "awarded": x.awarded_points, "decision": x.decision, "path": x.path, "paths": cr[x.credit_id].paths, "note": x.comment if x.decision == "Not applicable" else None} for x in a.assessments],
            "observations": [{"id": o.id, "issue": o.issue, "status": o.status} for o in s.query(Observation).filter_by(application_id=aid)]}
    # ---- e-mail delivery, invite / reset links, scheduler ----
    from . import mailer
    import secrets, types, threading
    def nn(): return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)      # naive UTC for scheduler / outbox timestamps
    def base_url(): return os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    def kind_label(k): return (k or "notification").replace("_", " ").capitalize()
    MAIL_DEFAULT = ("[Green Building] {kind_label}", "{message}\n\nOpen {link} to respond.\n\nYou can switch these e-mails off in the Security tab.")
    MAIL_TOKENS = ("message", "link", "kind", "kind_label")
    def render_mail(s, kind, message, link):
        """Subject and body for a notification e-mail: the administrator's template for this kind (or the '*' default template), else the built-in text."""
        def find():
            rows = {x.kind: x for x in s.query(MailTemplate).filter(MailTemplate.kind.in_([kind, "*"]))}
            return rows.get(kind) or rows.get("*")
        tpl = as_system(s, lambda: (lambda x: (x.subject, x.body) if x else None)(find()))
        subj, body = tpl or MAIL_DEFAULT
        vals = {"message": message, "link": link, "kind": kind, "kind_label": kind_label(kind)}
        for k, v in vals.items(): subj = (subj or MAIL_DEFAULT[0]).replace("{%s}" % k, v); body = (body or MAIL_DEFAULT[1]).replace("{%s}" % k, v)
        return subj.replace("\n", " ")[:200], body
    class MailTplIn(BaseModel): subject: str; body: str
    @app.get("/admin/mail-templates")
    def mail_tpl_list(u=Depends(user), s=Depends(db)):
        need(u, "admin")
        kinds = sorted({n.kind for n in s.query(Notification.kind).distinct() if n.kind})
        rows = {x.kind: x for x in s.query(MailTemplate)}
        return {"tokens": list(MAIL_TOKENS), "default": {"subject": MAIL_DEFAULT[0], "body": MAIL_DEFAULT[1]},
                "templates": [dict(kind=k, subject=x.subject, body=x.body, updated_by=x.updated_by, updated=str(x.updated)) for k, x in sorted(rows.items())],
                "known_kinds": sorted(set(kinds) | {k for k in rows if k != "*"})}
    @app.put("/admin/mail-templates/{kind}")
    def mail_tpl_put(kind: str, i: MailTplIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if not i.subject.strip() or not i.body.strip(): raise HTTPException(422, "subject and body are required")
        if len(i.subject) > 200 or len(i.body) > 5000: raise HTTPException(422, "subject up to 200 and body up to 5000 characters")
        if "{message}" not in i.body: raise HTTPException(422, "the body must contain {message}, otherwise recipients would not see what happened")
        import re as _re
        bad = [x for x in _re.findall(r"\{(\w+)\}", i.subject + i.body) if x not in MAIL_TOKENS]
        if bad: raise HTTPException(422, f"unknown placeholder(s): {sorted(set(bad))}; allowed: {list(MAIL_TOKENS)}")
        x = s.query(MailTemplate).filter_by(kind=kind).first()
        if not x: x = MailTemplate(kind=kind); s.add(x)
        x.subject = i.subject.strip(); x.body = i.body; x.updated_by = u.email; x.updated = now()
        log(s, u.email, "mailtemplate.put", f"kind:{kind}", {}); s.commit(); return {"kind": kind, "ok": True}
    @app.delete("/admin/mail-templates/{kind}")
    def mail_tpl_del(kind: str, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.query(MailTemplate).filter_by(kind=kind).first()
        if not x: raise HTTPException(404)
        s.delete(x); log(s, u.email, "mailtemplate.reset", f"kind:{kind}", {}); s.commit(); return {"ok": True}
    def queue_mail(s, user_id, kind, message, dedupe):
        """Queue an e-mail copy of a notification (nothing happens unless a mail backend is configured). Honours the recipient's preferences."""
        if not mailer.enabled(): return
        from sqlalchemy.exc import IntegrityError
        info = as_system(s, lambda: (lambda x: None if not x else (x.email, x.is_active, x.email_notifications, list(x.email_muted or [])))(s.get(User, user_id)))
        if not info or not info[1] or info[2] is False or kind in info[3]: return
        link = f"{base_url()}/ui" if base_url() else "the platform"
        subject, body = render_mail(s, kind, message, link)
        try:
            with s.begin_nested():
                s.add(EmailOutbox(user_id=user_id, to_email=info[0], subject=subject, kind=kind, status="queued", attempts=0, next_attempt=nn(), created=nn(),
                                  body=body, dedupe=f"n:{dedupe}" if dedupe else None)); s.flush()
        except IntegrityError: pass
    def enqueue_direct(s, user, kind, subject, body):
        """Account e-mails (invites, resets): not subject to notification preferences."""
        s.add(EmailOutbox(user_id=user.id, to_email=user.email, subject=subject, body=body, kind=kind, status="queued", attempts=0, next_attempt=nn(), created=nn())); s.flush()
    MAX_MAIL_TRIES = 5
    def deliver_outbox(s, limit=50):
        sent = failed = retry = 0
        rows = s.query(EmailOutbox).filter(EmailOutbox.status == "queued", EmailOutbox.next_attempt <= nn()).order_by(EmailOutbox.id).limit(limit).all()
        for m in rows:
            m.attempts = (m.attempts or 0) + 1
            try: mailer.send(m.to_email, m.subject, m.body); m.status = "sent"; m.sent_at = nn(); m.last_error = None; sent += 1
            except (mailer.MailError, ValueError) as e:
                m.last_error = str(e)[:300]
                if m.attempts >= MAX_MAIL_TRIES: m.status = "failed"; failed += 1
                else: m.next_attempt = nn() + dt.timedelta(minutes=2 ** m.attempts); retry += 1
            s.commit()
        return {"sent": sent, "failed": failed, "will_retry": retry}
    @app.get("/admin/outbox")
    def outbox(status: str | None = None, limit: int = 100, u=Depends(user), s=Depends(db)):
        need(u, "admin"); q = s.query(EmailOutbox)
        if status: q = q.filter_by(status=status)
        counts = {k: s.query(EmailOutbox).filter_by(status=k).count() for k in ("queued", "sent", "failed")}
        return {"backend": mailer.backend() or "none", "counts": counts, "items": [
            {"id": m.id, "to": m.to_email, "subject": m.subject, "kind": m.kind, "status": m.status, "attempts": m.attempts, "last_error": m.last_error, "created": str(m.created), "sent_at": str(m.sent_at) if m.sent_at else None}
            for m in q.order_by(EmailOutbox.id.desc()).limit(min(max(limit, 1), 500))]}
    @app.post("/admin/outbox/run")
    def outbox_run(u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if not mailer.enabled(): raise HTTPException(409, "no mail backend is configured (set SMTP_HOST or MAIL_BACKEND)")
        return deliver_outbox(s)
    @app.post("/admin/outbox/{mid}/retry")
    def outbox_retry(mid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); m = s.get(EmailOutbox, mid)
        if not m: raise HTTPException(404, "not found")
        if m.status != "failed": raise HTTPException(409, "only failed messages can be retried")
        m.status, m.attempts, m.next_attempt = "queued", 0, nn(); log(s, u.email, "outbox.retry", f"mail:{mid}"); s.commit(); return {"ok": True}
    class TestMailIn(BaseModel): to: str | None = None
    @app.post("/admin/email-test")
    def email_test(i: TestMailIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if not mailer.enabled(): raise HTTPException(409, "no mail backend is configured (set SMTP_HOST or MAIL_BACKEND)")
        to = (i.to or u.email).strip()
        try: mailer.send(to, "[Green Building] Test e-mail", "If you can read this, outgoing e-mail works.")
        except (mailer.MailError, ValueError) as e: raise HTTPException(502, f"delivery failed: {e}")
        log(s, u.email, "email.test", "system"); s.commit(); return {"sent_to": to}
    class PrefIn(BaseModel): email_notifications: bool = True; muted: list[str] = []
    @app.get("/me/notification-preferences")
    def get_prefs(u=Depends(user)):
        return {"email_notifications": u.email_notifications is not False, "muted": list(u.email_muted or []), "email_available": mailer.enabled()}
    @app.put("/me/notification-preferences")
    def set_prefs(i: PrefIn, u=Depends(user), s=Depends(db)):
        if len(i.muted) > 50 or any(len(k) > 60 for k in i.muted): raise HTTPException(422, "too many or too long kinds")
        u.email_notifications = i.email_notifications; u.email_muted = sorted(set(i.muted)); log(s, u.email, "notification.prefs", f"user:{u.id}"); s.commit()
        return {"email_notifications": u.email_notifications, "muted": u.email_muted}
    # invite and password-reset links: single use, expiring, only the hash is stored
    def th(raw): return hashlib.sha256(raw.encode()).hexdigest()
    def issue_token(s, usr, kind, hours):
        s.query(AuthToken).filter(AuthToken.user_id == usr.id, AuthToken.kind == kind, AuthToken.used_at.is_(None)).update({"used_at": nn()})
        raw = secrets.token_urlsafe(32)
        s.add(AuthToken(user_id=usr.id, kind=kind, token_hash=th(raw), expires=nn() + dt.timedelta(hours=hours), created=nn())); s.flush(); return raw
    @app.post("/users/{uid}/invite")
    def invite_user(uid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        if not x.is_active: raise HTTPException(409, "user is disabled")
        raw = issue_token(s, x, "invite", 72); link = f"{base_url()}/ui#invite={raw}"
        log(s, u.email, "user.invite", f"user:{uid}")
        if mailer.enabled():
            enqueue_direct(s, x, "invite", "[Green Building] You have been invited", f"You have been invited to the Green Building Certification Platform.\n\nChoose your password here (valid 72 hours, single use):\n{link}\n")
            s.commit(); return {"emailed": True}
        s.commit(); return {"emailed": False, "link": link, "note": "no mail backend is configured: pass this link to the user yourself"}
    class TokenPw(BaseModel): token: str; password: str
    def consume_token(s, kind, i):
        set_ctx(s, "auth"); minlen = int(env("MIN_PASSWORD_LENGTH", "10"))
        t = s.query(AuthToken).filter_by(token_hash=th(i.token or ""), kind=kind).first()
        if not t or t.used_at is not None or t.expires < nn(): raise HTTPException(400, "this link is invalid or has expired")
        if len(i.password) < minlen: raise HTTPException(422, f"password must be at least {minlen} characters")
        x = s.get(User, t.user_id)
        if not x or not x.is_active: raise HTTPException(400, "this link is invalid or has expired")
        x.password_hash = hash_pw(i.password); x.password_changed_at = now(); t.used_at = nn()
        s.query(AuthToken).filter(AuthToken.user_id == x.id, AuthToken.used_at.is_(None)).update({"used_at": nn()})
        n = s.query(AuthSession).filter(AuthSession.user_id == x.id, AuthSession.revoked == False).update({"revoked": True})
        log(s, x.email, f"password.{kind}", f"user:{x.id}", {"sessions_revoked": n}); s.commit(); return {"ok": True, "email": x.email}
    @app.post("/invite/accept")
    def invite_accept(i: TokenPw, s=Depends(db)): return consume_token(s, "invite", i)
    @app.post("/password/reset")
    def password_reset(i: TokenPw, s=Depends(db)): return consume_token(s, "reset", i)
    class ForgotIn(BaseModel): email: str
    @app.post("/password/forgot")
    def password_forgot(i: ForgotIn, req: Request, s=Depends(db)):
        """Always answers the same, so it cannot be used to find out who has an account. A user gets at most 3 links an hour."""
        set_ctx(s, "auth"); generic = {"ok": True, "message": "If that address has an account and e-mail is set up, a reset link is on its way."}
        if not mailer.enabled(): return generic
        x = s.query(User).filter_by(email=(i.email or "").strip()).first()
        if not x or not x.is_active: return generic
        if s.query(AuthToken).filter(AuthToken.user_id == x.id, AuthToken.kind == "reset", AuthToken.created > nn() - dt.timedelta(hours=1)).count() >= 3: return generic
        raw = issue_token(s, x, "reset", 1)
        enqueue_direct(s, x, "reset", "[Green Building] Reset your password", f"Someone asked to reset the password for this account. If it was you, choose a new one here (valid 1 hour, single use):\n{base_url()}/ui#reset={raw}\n\nIf it was not you, ignore this e-mail.\n")
        log(s, x.email, "password.forgot", f"user:{x.id}"); s.commit(); return generic

    # scheduler: jobs share state in the database, so any number of workers can run it and each due job runs once
    SYSTEM = types.SimpleNamespace(role="admin", email="system:scheduler", id=None, org_id=None, _write=True)
    def job_cleanup(s):
        old = nn() - dt.timedelta(days=30); n = {}
        n["login_attempts"] = s.query(LoginAttempt).filter(LoginAttempt.at < nn() - dt.timedelta(days=7)).delete(synchronize_session=False)
        n["sessions"] = s.query(AuthSession).filter((AuthSession.expires < old) | ((AuthSession.revoked == True) & (AuthSession.last_seen < old))).delete(synchronize_session=False)
        n["tokens"] = s.query(AuthToken).filter((AuthToken.expires < old) | (AuthToken.used_at < old)).delete(synchronize_session=False)
        n["sent_mail"] = s.query(EmailOutbox).filter(EmailOutbox.status == "sent", EmailOutbox.sent_at < nn() - dt.timedelta(days=90)).delete(synchronize_session=False)
        s.commit(); return n
    JOB_DEFS = {   # name -> (interval seconds, function(session))
        "outbox": (60, lambda s: deliver_outbox(s) if mailer.enabled() else {"skipped": "no mail backend"}),
        "alerts": (900, lambda s: job_alerts(s)),
        "reminders": (86400, lambda s: job_reminders(s, SYSTEM, dt.date.today())),
        "sla": (86400, lambda s: job_sla(s, SYSTEM)),
        "monthly": (21600, lambda s: job_monthly(s, SYSTEM)),
        "cleanup": (86400, job_cleanup),
        "retention": (86400, lambda s: RT.run(s, dry_run=False)),
        "rescan": (86400, lambda s: job_rescan(s))}
    LEASE = dt.timedelta(minutes=10)
    def claim(s, name, force=False):
        """Atomically take a due job. Returns True for exactly one caller."""
        from sqlalchemy.exc import IntegrityError
        if not s.query(JobRun).filter_by(name=name).first():
            try:
                with s.begin_nested(): s.add(JobRun(name=name, next_due=nn())); s.flush()
            except IntegrityError: pass
        t0 = nn(); q = s.query(JobRun).filter(JobRun.name == name, (JobRun.locked_until.is_(None)) | (JobRun.locked_until < t0))
        if not force: q = q.filter(JobRun.next_due <= t0)
        n = q.update({"locked_until": t0 + LEASE, "last_started": t0}, synchronize_session=False); s.commit(); return n == 1
    def run_job(name, force=False):
        s = S()
        try:
            set_ctx(s, "system")
            if not claim(s, name, force): return {"job": name, "ran": False}
            iv, fn = JOB_DEFS[name]
            try: res = fn(s); st, detail = "ok", json.dumps(res, default=str)[:1000]
            except Exception as e:
                s.rollback(); st, detail = "error", f"{type(e).__name__}: {e}"[:1000]
            t1 = nn(); j = s.query(JobRun).filter_by(name=name).first()
            j.locked_until = None; j.last_finished = t1; j.last_status = st; j.last_detail = detail
            j.next_due = t1 + dt.timedelta(seconds=iv if st == "ok" else min(iv, 300)); s.commit()
            return {"job": name, "ran": True, "status": st, "detail": detail}
        finally: s.close()
    def scheduler_tick(only=None, force=False): return [run_job(n, force and only == n) for n in JOB_DEFS if only in (None, n)]
    stop_flag = threading.Event()
    @app.on_event("startup")
    def start_scheduler():
        if os.environ.get("SCHEDULER") != "1": return
        stop_flag.clear()
        def loop():
            while not stop_flag.wait(15):
                try: scheduler_tick()
                except Exception: logging.getLogger("scheduler").exception("scheduler tick failed")      # per-job results are stored; this catches a failure of the tick itself (e.g. database down)
        threading.Thread(target=loop, name="scheduler", daemon=True).start()
    @app.on_event("shutdown")
    def stop_scheduler(): stop_flag.set()
    @app.get("/admin/scheduler")
    def scheduler_status(u=Depends(user), s=Depends(db)):
        need(u, "admin"); rows = {j.name: j for j in s.query(JobRun)}
        return {"running_in_this_process": os.environ.get("SCHEDULER") == "1", "mail_backend": mailer.backend() or "none", "jobs": [
            {"name": n, "every_seconds": iv, "next_due": str(rows[n].next_due) if n in rows else "now", "last_started": str(rows[n].last_started) if n in rows and rows[n].last_started else None,
             "last_finished": str(rows[n].last_finished) if n in rows and rows[n].last_finished else None, "last_status": rows[n].last_status if n in rows else None, "last_detail": rows[n].last_detail if n in rows else None}
            for n, (iv, _) in JOB_DEFS.items()]}
    class RunJobIn(BaseModel): job: str | None = None
    @app.post("/admin/scheduler/run")
    def scheduler_run(i: RunJobIn, u=Depends(user), s=Depends(db)):
        """Run every job that is due now, or force one named job."""
        need(u, "admin")
        if i.job and i.job not in JOB_DEFS: raise HTTPException(422, f"job must be one of {sorted(JOB_DEFS)}")
        log(s, u.email, "scheduler.run", "system", {"job": i.job}); s.commit()
        return {"results": scheduler_tick(i.job, force=bool(i.job))}
    # ---- single sign-on (OpenID Connect) ----
    from . import sso as SSO
    from fastapi.responses import RedirectResponse
    from sqlalchemy import func as _f
    class SsoIn(BaseModel):
        name: str; issuer: str; client_id: str; client_secret: str | None = None; scopes: str = "openid email profile"; allowed_domains: list[str]
        org_id: int | None = None; auto_create: bool = False; default_role: str = "owner"; allow_privileged: bool = False; trust_idp_mfa: bool = False; enabled: bool = True
    def sso_json(p): return {"id": p.id, "name": p.name, "issuer": p.issuer, "client_id": p.client_id, "has_secret": bool(p.client_secret_enc), "scopes": p.scopes, "allowed_domains": p.allowed_domains, "org_id": p.org_id,
                              "auto_create": p.auto_create, "default_role": p.default_role, "allow_privileged": p.allow_privileged, "trust_idp_mfa": p.trust_idp_mfa, "enabled": p.enabled, "callback_url": sso_redirect_uri(None)}
    def sso_redirect_uri(req): return (base_url() or (str(req.base_url).rstrip("/") if req else "http://<your-host>")) + "/sso/callback"
    def sso_validate(i, s, creating):
        try: SSO.check_issuer(i.issuer)
        except SSO.SsoError as e: raise HTTPException(422, str(e))
        doms = [d.strip().lower().lstrip("@") for d in i.allowed_domains if d.strip()]
        if not doms or any("." not in d or " " in d for d in doms): raise HTTPException(422, "list the e-mail domains allowed to sign in through this provider (for example example.com)")
        if i.default_role not in SSO.SAFE_ROLES: raise HTTPException(422, f"default_role must be one of {SSO.SAFE_ROLES}")
        if i.auto_create and not (i.org_id and s.get(Org, i.org_id)): raise HTTPException(422, "automatic account creation needs the organisation new users join (org_id)")
        if creating and not i.client_secret: raise HTTPException(422, "client_secret is required")
        return doms
    @app.post("/admin/sso-providers")
    def sso_add(i: SsoIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); doms = sso_validate(i, s, True)
        if s.query(SsoProvider).filter_by(name=i.name).first(): raise HTTPException(409, "a provider with this name exists")
        try: SSO.discover(i.issuer)
        except SSO.SsoError as e: raise HTTPException(422, f"discovery failed: {e}")
        p = SsoProvider(name=i.name, issuer=i.issuer.rstrip("/"), client_id=i.client_id, client_secret_enc=enc_secret(i.client_secret), scopes=i.scopes, allowed_domains=doms, org_id=i.org_id,
                        auto_create=i.auto_create, default_role=i.default_role, allow_privileged=i.allow_privileged, trust_idp_mfa=i.trust_idp_mfa, enabled=i.enabled); s.add(p); s.flush()
        log(s, u.email, "sso.provider.create", f"sso:{p.id}", {"issuer": p.issuer, "domains": doms, "auto_create": p.auto_create, "allow_privileged": p.allow_privileged}); s.commit(); return sso_json(p)
    @app.get("/admin/sso-providers")
    def sso_list(u=Depends(user), s=Depends(db)):
        need(u, "admin"); return [sso_json(p) for p in s.query(SsoProvider).order_by(SsoProvider.id)]
    @app.put("/admin/sso-providers/{pid}")
    def sso_edit(pid: int, i: SsoIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); p = s.get(SsoProvider, pid)
        if not p: raise HTTPException(404, "not found")
        doms = sso_validate(i, s, False); changed = []
        for k, v in (("issuer", i.issuer.rstrip("/")), ("client_id", i.client_id), ("scopes", i.scopes), ("allowed_domains", doms), ("org_id", i.org_id), ("auto_create", i.auto_create), ("default_role", i.default_role),
                     ("allow_privileged", i.allow_privileged), ("trust_idp_mfa", i.trust_idp_mfa), ("enabled", i.enabled), ("name", i.name)):
            if getattr(p, k) != v: setattr(p, k, v); changed.append(k)
        if i.client_secret: p.client_secret_enc = enc_secret(i.client_secret); changed.append("client_secret")
        log(s, u.email, "sso.provider.edit", f"sso:{pid}", {"changed": changed}); s.commit(); return sso_json(p)
    @app.delete("/admin/sso-providers/{pid}")
    def sso_del(pid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); p = s.get(SsoProvider, pid)
        if not p: raise HTTPException(404, "not found")
        s.query(SsoState).filter_by(provider_id=pid).delete(); s.query(SsoIdentity).filter_by(provider_id=pid).delete(); s.delete(p); log(s, u.email, "sso.provider.delete", f"sso:{pid}"); s.commit(); return {"ok": True}
    @app.post("/admin/sso-providers/{pid}/test")
    def sso_test(pid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); p = s.get(SsoProvider, pid)
        if not p: raise HTTPException(404, "not found")
        try: d = SSO.discover(p.issuer)
        except SSO.SsoError as e: raise HTTPException(502, str(e))
        return {"ok": True, "authorization_endpoint": d["authorization_endpoint"], "callback_url": sso_redirect_uri(None)}
    @app.get("/sso/providers")
    def sso_public(s=Depends(db)):
        set_ctx(s, "auth"); return [{"id": p.id, "name": p.name} for p in s.query(SsoProvider).filter_by(enabled=True).order_by(SsoProvider.id)]
    @app.get("/sso/{pid}/login")
    def sso_login(pid: int, req: Request, s=Depends(db)):
        set_ctx(s, "auth"); p = s.get(SsoProvider, pid)
        if not p or not p.enabled: raise HTTPException(404, "unknown sign-in provider")
        try: doc = SSO.discover(p.issuer)
        except SSO.SsoError: raise HTTPException(502, "the identity provider is not reachable right now")
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32); ver, ch = SSO.pkce()
        s.query(SsoState).filter(SsoState.expires < nn()).delete()
        s.add(SsoState(provider_id=pid, state_hash=th(state), nonce=nonce, verifier=ver, expires=nn() + dt.timedelta(minutes=10), created=nn())); s.commit()
        return RedirectResponse(SSO.auth_url(doc, p.client_id, sso_redirect_uri(req), state, nonce, ch, p.scopes), status_code=302)
    def sso_fail(req, msg, detail=None):
        if detail: pass
        return RedirectResponse(f"{base_url() or str(req.base_url).rstrip('/')}/ui#sso_error={urllib.parse.quote(msg)}", status_code=302)
    import urllib.parse
    @app.get("/sso/callback")
    def sso_callback(req: Request, code: str | None = None, state: str | None = None, error: str | None = None, s=Depends(db)):
        set_ctx(s, "system"); ip = client_ip(req)
        if error or not code or not state: return sso_fail(req, "Sign-in was cancelled or refused by the identity provider.")
        st = s.query(SsoState).filter_by(state_hash=th(state)).first()
        if not st or st.expires < nn(): return sso_fail(req, "This sign-in link has expired. Start again.")
        s.delete(st); s.flush(); p = s.get(SsoProvider, st.provider_id)
        if not p or not p.enabled: s.commit(); return sso_fail(req, "This sign-in provider is not available.")
        try:
            doc = SSO.discover(p.issuer); tok = SSO.exchange(doc, p.client_id, dec_secret(p.client_secret_enc), code, sso_redirect_uri(req), st.verifier)
            claims = SSO.verify_id_token(doc, tok, p.client_id, st.nonce, p.issuer); email, amr = SSO.email_of(claims)
        except SSO.SsoError as e:
            log(s, "sso", "sso.login.failed", f"sso:{p.id}", {"reason": str(e)[:200], "ip": ip}); s.commit(); return sso_fail(req, "Sign-in failed: the identity provider's answer could not be verified.")
        if email.split("@")[-1] not in (p.allowed_domains or []):
            log(s, email, "sso.login.refused", f"sso:{p.id}", {"reason": "domain not allowed", "ip": ip}); s.commit(); return sso_fail(req, "Your e-mail domain is not allowed to sign in with this provider.")
        ident = s.query(SsoIdentity).filter_by(provider_id=p.id, subject=str(claims["sub"])).first()
        u = s.get(User, ident.user_id) if ident else s.query(User).filter(_f.lower(User.email) == email).first()
        if not u:
            if not (p.auto_create and p.org_id and p.default_role in SSO.SAFE_ROLES):
                log(s, email, "sso.login.refused", f"sso:{p.id}", {"reason": "no account", "ip": ip}); s.commit(); return sso_fail(req, "There is no account for this e-mail address. Ask an administrator to invite you.")
            u = User(email=email, role=p.default_role, org_id=p.org_id, password_hash=None); s.add(u); s.flush(); log(s, email, "user.create.sso", f"user:{u.id}", {"provider": p.name, "role": u.role})
        if not u.is_active: log(s, email, "sso.login.refused", f"sso:{p.id}", {"reason": "disabled"}); s.commit(); return sso_fail(req, "This account is disabled.")
        if u.role not in SSO.SAFE_ROLES and not p.allow_privileged:
            log(s, email, "sso.login.refused", f"sso:{p.id}", {"reason": "privileged role"}); s.commit(); return sso_fail(req, f"Accounts with the {u.role} role must sign in with their password and two-factor code.")
        if not ident: s.add(SsoIdentity(provider_id=p.id, subject=str(claims["sub"]), user_id=u.id, linked=nn()))
        else: ident.last_login = nn()
        raw = secrets.token_urlsafe(32); s.add(AuthToken(user_id=u.id, kind=f"sso_login:{p.id}", token_hash=th(raw), expires=nn() + dt.timedelta(minutes=2), created=nn()))
        log(s, u.email, "login.sso", f"user:{u.id}", {"provider": p.name, "amr": amr, "ip": ip}); s.commit()
        return RedirectResponse(f"{base_url() or str(req.base_url).rstrip('/')}/ui#sso={raw}", status_code=302)
    class SsoExchange(BaseModel): code: str
    @app.post("/sso/exchange")
    def sso_exchange(i: SsoExchange, req: Request, s=Depends(db)):
        set_ctx(s, "auth"); t = s.query(AuthToken).filter(AuthToken.token_hash == th(i.code or ""), AuthToken.kind.like("sso_login:%")).first()
        if not t or t.used_at is not None or t.expires < nn(): raise HTTPException(401, "this sign-in has expired; start again")
        t.used_at = nn(); u = s.get(User, t.user_id); p = s.get(SsoProvider, int(t.kind.split(":")[1]))
        if not u or not u.is_active or not p: s.commit(); raise HTTPException(401, "this sign-in has expired; start again")
        trust = bool(p.trust_idp_mfa)
        if u.mfa_enabled and not trust: s.commit(); return {"mfa_required": True, "mfa_token": make_token(u.email, 300, scope="mfa_pending")}
        r = start_session(s, u, req); log(s, u.email, "login", f"user:{u.id}", {"via": "sso"}); s.commit()
        need_mfa = mfa_roles()
        if u.role in need_mfa and not trust: r["mfa_setup_required"] = True
        return r
    # ---- file storage and malware scanning ----
    from . import scan as SC
    def referenced(s, h): return s.query(EvidenceVersion).filter_by(sha256=h).count() + s.query(Attachment).filter_by(sha256=h).count() + s.query(UtilityBill).filter_by(sha256=h).count()
    def record_scan(s, h, size, r):
        from sqlalchemy.exc import IntegrityError
        def go():
            row = s.query(FileScan).filter_by(sha256=h).first()
            if row is None:
                try:
                    with s.begin_nested(): s.add(FileScan(sha256=h, size=size, status=r["status"], detail=(r["detail"] or "")[:300], engine=r["engine"])); s.flush()
                    return
                except IntegrityError: row = s.query(FileScan).filter_by(sha256=h).first()
            if row.status != "infected" and not (row.status == "clean" and r["status"] == "unscanned"):
                row.status = r["status"]; row.detail = (r["detail"] or "")[:300]; row.engine = r["engine"]; row.scanned_at = nn(); row.purged = False
            s.flush()
        as_system(s, go)
    def put_file(s, u, data):
        """Scan, then store under the content hash and record the verdict. Raises StorageError when the file must not be kept."""
        from . import storage as ST
        h = hashlib.sha256(data).hexdigest(); prior = s.query(FileScan).filter_by(sha256=h).first()
        if prior is not None and prior.status == "infected": raise ST.StorageError("the file was rejected: it was previously flagged by the virus scan")
        try: r = SC.scan(data)
        except SC.ScanUnavailable: raise ST.StorageError("the virus scanner is unavailable, so the file cannot be accepted right now; try again shortly")
        if r["status"] == "infected" or (r["status"] == "suspicious" and SC.block_suspicious()):
            log(s, getattr(u, "email", "system"), "file.rejected", "upload", {"sha256": h, "status": r["status"], "detail": r["detail"], "engine": r["engine"]}); record_scan(s, h, len(data), r); s.commit()
            raise ST.StorageError(f"the file was rejected by the virus scan ({r['detail']})")
        ST.save(data); record_scan(s, h, len(data), r)
        if r["status"] == "suspicious": log(s, getattr(u, "email", "system"), "file.suspicious", "upload", {"sha256": h, "detail": r["detail"]})
        return h
    def get_file(s, h):
        from . import storage as ST
        row = s.query(FileScan).filter_by(sha256=h).first()
        if row is not None and row.status == "infected": raise HTTPException(423, "this file is quarantined: the virus scan flagged it")
        if row is not None and row.purged: raise ST.StorageError("missing")
        return ST.load(h)
    def job_rescan(s, limit=100):
        """Scan stored files that have no verdict yet, and re-scan older ones with current signatures. Runs as the system."""
        from . import storage as ST
        days = int(env("SCAN_RESCAN_DAYS", "7")); n = {"new": 0, "rescanned": 0, "flagged": 0, "missing": 0, "unavailable": 0}
        known = {h for (h,) in s.query(FileScan.sha256)}
        todo = []
        for M_ in (EvidenceVersion, Attachment, UtilityBill):
            for (h,) in s.query(M_.sha256).distinct():
                if h and h not in known and h not in [t[0] for t in todo]: todo.append((h, None))
        stale = s.query(FileScan).filter(FileScan.purged == False, (FileScan.scanned_at < nn() - dt.timedelta(days=days)) | (FileScan.status == "unscanned")).order_by(FileScan.scanned_at).limit(limit).all()
        todo += [(f.sha256, f) for f in stale]
        admins = [x.id for x in s.query(User).filter_by(role="admin", is_active=True)]
        for h, row in todo[:limit]:
            try: data = ST.load(h)
            except ST.StorageError: n["missing"] += 1; continue
            try: r = SC.scan(data)
            except SC.ScanUnavailable: n["unavailable"] += 1; break
            was = row.status if row else None
            if row is None: n["new"] += 1
            else: n["rescanned"] += 1
            record_scan(s, h, len(data), r)
            if r["status"] in ("infected", "suspicious") and was != r["status"]:
                n["flagged"] += 1; log(s, "system:scanner", "file.flagged", f"file:{h[:12]}", {"status": r["status"], "detail": r["detail"], "references": referenced(s, h)})
                if r["status"] == "infected":
                    for aid in admins: notify(s, aid, "malware", f"A stored file was flagged by the virus scan: {r['detail']} (file {h[:12]}). It is blocked from download; review it in Admin.", f"file:{h[:12]}", f"malware:{h}:{aid}")
        s.commit(); return n
    @app.get("/admin/storage")
    def storage_status(u=Depends(user), s=Depends(db)):
        need(u, "admin"); from . import storage as ST; from sqlalchemy import func
        be = ST.backend(); d = be.describe()
        try: d["reachable"] = bool(be.check())
        except Exception as e: d["reachable"] = False; d["error"] = type(e).__name__
        eng = SC.engine(); sc = {"engine": eng, "reachable": SC.ping() if eng == "clamav" else None, "version": SC.version() if eng == "clamav" else None, "fail_open": SC.fail_open(), "block_suspicious": SC.block_suspicious(),
              "required": SC.required(), "rescan_days": int(env("SCAN_RESCAN_DAYS", "7")), "note": None if eng == "clamav" else "Only the built-in checks run (test signature, PDF active content). Connect ClamAV (CLAMD_HOST) for real malware scanning."}
        counts = {k: n for k, n in s.query(FileScan.status, func.count()).group_by(FileScan.status)}
        flagged = [{"sha256": f.sha256, "status": f.status, "detail": f.detail, "engine": f.engine, "scanned_at": f.scanned_at.isoformat() if f.scanned_at else None, "purged": f.purged, "references": referenced(s, f.sha256)}
                   for f in s.query(FileScan).filter(FileScan.status.in_(("infected", "suspicious"))).order_by(FileScan.id.desc()).limit(50)]
        return {"storage": d, "scanner": sc, "files": counts, "flagged": flagged}
    class RescanIn(BaseModel): limit: int = 100
    @app.post("/admin/storage/rescan")
    def storage_rescan(i: RescanIn, u=Depends(user), s=Depends(db)):
        need(u, "admin"); r = as_system(s, lambda: job_rescan(s, max(1, min(i.limit, 1000)))); log(s, u.email, "storage.rescan", "storage", r); s.commit(); return r
    @app.post("/admin/storage/{sha}/purge")
    def storage_purge(sha: str, u=Depends(user), s=Depends(db)):
        """Delete a flagged file's content for good. Records that referred to it keep the hash and show it as missing."""
        need(u, "admin"); from . import storage as ST
        row = s.query(FileScan).filter_by(sha256=sha).first()
        if not row or row.status not in ("infected", "suspicious"): raise HTTPException(404, "no flagged file with that hash")
        try: ST.delete(sha)
        except ST.StorageError: raise HTTPException(422, "bad hash")
        row.purged = True; log(s, u.email, "file.purge", f"file:{sha[:12]}", {"status": row.status, "detail": row.detail}); s.commit(); return {"ok": True}
    @app.post("/admin/storage/{sha}/accept")
    def storage_accept(sha: str, u=Depends(user), s=Depends(db)):
        """A person has looked at a 'suspicious' PDF and accepts it. Infected files cannot be accepted."""
        need(u, "admin"); row = s.query(FileScan).filter_by(sha256=sha).first()
        if not row or row.status != "suspicious": raise HTTPException(404, "no suspicious file with that hash")
        row.status = "clean"; row.detail = f"accepted by {u.email} after review ({row.detail})"[:300]; log(s, u.email, "file.accept", f"file:{sha[:12]}"); s.commit(); return {"ok": True}

    # ---- data export, retention, legal holds, erasure ----
    from . import retention as RT
    @app.get("/orgs/{oid}/export")
    def org_export(oid: int, files: int = 0, u=Depends(user), s=Depends(db)):
        """Everything an organisation owns, as a ZIP of JSON-lines tables plus a manifest with checksums (optionally the stored files)."""
        if not (u.role == "admin" or (u.role == "owner" and u.org_id == oid)): raise HTTPException(403, "only an administrator or the organisation's owner can export its data")
        o = s.get(Org, oid)
        if not o: raise HTTPException(404, "not found")
        data, man = RT.org_export(s, o, include_files=bool(files), max_files_bytes=int(env("EXPORT_MAX_FILE_BYTES", 200 * 1024 * 1024)))
        log(s, u.email, "org.export", f"org:{oid}", {"files": bool(files), "tables": man["tables"], "bytes": len(data)}); s.commit()
        return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="org-{oid}-export.zip"', "Cache-Control": "no-store"})
    @app.get("/me/export")
    def my_export(u=Depends(user), s=Depends(db)):
        x = s.get(User, u.id) if getattr(u, "id", None) else None
        if not x: raise HTTPException(400, "not a person account")
        log(s, u.email, "me.export", f"user:{x.id}"); s.commit()
        return Response(json.dumps(RT.person_export(s, x), indent=1, default=str), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="my-data.json"', "Cache-Control": "no-store"})
    def retention_state(s):
        return {"policies": list(RT.effective(s).values()), "holds": [{"id": h.id, "org_id": h.org_id, "org": (s.get(Org, h.org_id).name if s.get(Org, h.org_id) else None), "reason": h.reason, "placed_by": h.placed_by, "created": h.created.isoformat() if h.created else None,
                "released": h.released_at is not None} for h in s.query(LegalHold).order_by(LegalHold.id.desc()).limit(50)],
                "never_purged": ["audit log", "certificates and their status history", "applications, assessments, evidence records and score history", "observation threads", "building change history"]}
    @app.get("/admin/retention")
    def retention_get(u=Depends(user), s=Depends(db)):
        need(u, "admin"); r = retention_state(s); r["preview"] = as_system(s, lambda: RT.run(s, dry_run=True)); return r
    class RetIn(BaseModel):
        days: int; enabled: bool = False
    @app.put("/admin/retention/{key}")
    def retention_put(key: str, i: RetIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if key not in RT.CLASSES: raise HTTPException(404, "unknown data class")
        mn = RT.CLASSES[key][2]
        if i.days < mn: raise HTTPException(422, f"keep this data for at least {mn} days")
        p = s.query(RetentionPolicy).filter_by(key=key).first() or RetentionPolicy(key=key)
        p.days = i.days; p.enabled = i.enabled; p.updated = nn(); p.updated_by = u.email; s.add(p)
        log(s, u.email, "retention.set", f"retention:{key}", {"days": i.days, "enabled": i.enabled}); s.commit(); return RT.effective(s)[key]
    class RetRun(BaseModel):
        dry_run: bool = True; only: str | None = None
    @app.post("/admin/retention/run")
    def retention_run(i: RetRun, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if i.only and i.only not in RT.CLASSES: raise HTTPException(404, "unknown data class")
        r = as_system(s, lambda: RT.run(s, dry_run=i.dry_run, only=i.only))
        if not i.dry_run: log(s, u.email, "retention.run", "retention", r); s.commit()
        return {"dry_run": i.dry_run, "result": r}
    class HoldIn(BaseModel):
        org_id: int; reason: str
    @app.post("/admin/legal-holds")
    def hold_add(i: HoldIn, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        if not s.get(Org, i.org_id): raise HTTPException(404, "organisation not found")
        if not i.reason.strip(): raise HTTPException(422, "a reason is required")
        if i.org_id in as_system(s, lambda: RT.held_orgs(s)): raise HTTPException(409, "already under legal hold")
        h = LegalHold(org_id=i.org_id, reason=i.reason.strip(), placed_by=u.email, created=nn()); s.add(h); s.flush()
        log(s, u.email, "legal_hold.place", f"org:{i.org_id}", {"reason": h.reason}); s.commit(); return {"id": h.id}
    @app.post("/admin/legal-holds/{hid}/release")
    def hold_release(hid: int, u=Depends(user), s=Depends(db)):
        need(u, "admin"); h = s.get(LegalHold, hid)
        if not h or h.released_at: raise HTTPException(404, "no active hold with that id")
        h.released_at = nn(); h.released_by = u.email; log(s, u.email, "legal_hold.release", f"org:{h.org_id}"); s.commit(); return {"ok": True}
    class EraseIn(BaseModel):
        confirm: bool = False
    @app.post("/users/{uid}/anonymise")
    def user_anonymise(uid: int, i: EraseIn, u=Depends(user), s=Depends(db)):
        """Erase a person's identity (e-mail, credentials, sessions, notifications) but keep the records they took part in. Irreversible."""
        need(u, "admin"); x = s.get(User, uid)
        if not x: raise HTTPException(404, "not found")
        if x.id == getattr(u, "id", None): raise HTTPException(409, "you cannot erase your own account")
        if x.email.startswith("erased-"): raise HTTPException(409, "already erased")
        if x.org_id in as_system(s, lambda: RT.held_orgs(s)): raise HTTPException(409, "this person's organisation is under legal hold")
        if x.role == "admin" and s.query(User).filter(User.role == "admin", User.is_active == True, User.id != x.id).count() == 0: raise HTTPException(409, "cannot erase the last active administrator")
        if not i.confirm: raise HTTPException(422, "send confirm=true: this cannot be undone")
        n = as_system(s, lambda: RT.anonymise(s, x)); log(s, u.email, "user.anonymise", f"user:{uid}", n); s.commit(); return {"ok": True, "removed": n, "note": "the append-only audit log still holds the old address"}
    STATIC_DIR = pathlib.Path(__file__).parent / "static"
    @app.get("/static/{name}")
    def static_file(name: str):
        """Page scripts and stylesheets. Only plain file names ending .js or .css that exist in app/static are served (no paths)."""
        if not re.fullmatch(r"[a-z0-9_-]+\.(js|css)", name) or not (STATIC_DIR / name).is_file(): raise HTTPException(404, "not found")
        return Response((STATIC_DIR / name).read_bytes(), media_type="text/javascript" if name.endswith(".js") else "text/css", headers={"Cache-Control": "no-cache"})
    @app.get("/ui", response_class=HTMLResponse)
    def ui(): return (pathlib.Path(__file__).parent / "ui.html").read_text()
    # credit work plan, target-rating gap view and document checklist
    from . import features_workplan as WP
    WP.register(app, db=db, user=user, need=need, get_app=get_app, member=member, sees=sees, log=log, notify=notify, as_system=as_system,
                capabilities=CAPABILITIES, job_defs=JOB_DEFS, terminal=TERMINAL_APP)
    return app

app = create_app()
