#!/usr/bin/env python3
"""Smoke test a running deployment. Standard library only, so it runs from any machine.

  python scripts/smoke_test.py https://app.example.com                      # read-only checks, safe on a live system
  BOOTSTRAP_TOKEN=... python scripts/smoke_test.py https://host --full      # THROWAWAY install only: bootstrap, users, building, certificate

Options: --ca-file FILE   trust this CA too (for example Caddy's local root when testing with DOMAIN=localhost)
         --http-url URL   also check that plain HTTP redirects to https
         --full           needs an EMPTY database: it performs the first-run bootstrap itself and leaves demo records behind
         --expect-scanner fail unless an EICAR upload is refused and the ClamAV daemon answers (with --full)
Exit status 0 only if every check passed."""
import argparse, base64, hashlib, hmac, json, os, secrets, ssl, struct, sys, time, urllib.error, urllib.request

FAILS = []


def check(label, ok, detail=""):
    print(("PASS  " if ok else "FAIL  ") + label + (f"  [{detail}]" if detail and not ok else ""))
    if not ok: FAILS.append(label)
    return ok


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None


class Client:
    def __init__(self, base, ca_file=None):
        self.base = base.rstrip("/")
        ctx = ssl.create_default_context()
        if ca_file: ctx.load_verify_locations(ca_file)
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), NoRedirect)

    def __call__(self, method, path, body=None, token=None, headers=None, raw=False, url=None):
        h = {"User-Agent": "gb-smoke-test", **(headers or {})}
        if token: h["Authorization"] = "Bearer " + token
        data = None
        if body is not None:
            data = body if raw else json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url or self.base + path, data, h, method=method)
        try:
            with self.opener.open(req, timeout=60) as r: status, rh, content = r.status, r.headers, r.read()
        except urllib.error.HTTPError as e: status, rh, content = e.code, e.headers, e.read()
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e: return 0, {}, str(getattr(e, "reason", e)).encode()
        return status, rh, content

    def j(self, method, path, body=None, token=None, headers=None, expect=200):
        """Call and decode JSON; stop with a clear message if the status is not the expected one."""
        status, _, content = self(method, path, body, token, headers)
        if status != expect: raise SystemExit(f"FAIL  {method} {path} -> {status}: {content[:300].decode(errors='replace')}")
        return json.loads(content or b"null")


def totp(secret, at=None):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", int((at or time.time()) // 30)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%06d" % ((struct.unpack(">I", h[o:o + 4])[0] & 0x7fffffff) % 1_000_000)


def read_only(c, args):
    st, h, body = c("GET", "/healthz")
    if st == 0: raise SystemExit(f"FAIL  cannot reach {c.base}: {body.decode()}")
    check("healthz answers 200 with a working database", st == 200 and json.loads(body) == {"ok": True}, f"{st} {body[:80]!r}")
    hsts = h.get_all("Strict-Transport-Security") or [] if hasattr(h, "get_all") else []
    if c.base.startswith("https://"): check("HSTS is sent exactly once", len(hsts) == 1, str(hsts))
    check("security headers present", all(h.get(k) for k in ("Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy")))
    check("server software is not advertised", not h.get("Server") or h.get("Server", "").lower() in ("caddy",), str(h.get("Server")))
    for p in ("/docs", "/redoc", "/openapi.json"):
        st, _, _ = c("GET", p); check(f"{p} is switched off", st == 404, str(st))
    st, _, b = c("GET", "/ui"); check("portal page loads", st == 200 and b"<html" in b.lower(), str(st))
    st, _, _ = c("GET", "/static/ui.js"); check("portal script loads", st == 200, str(st))
    st, _, _ = c("POST", "/bootstrap", {"name": "probe", "type": "platform"})
    check("bootstrap without the token creates nothing", st in (403, 409), str(st))
    st, _, _ = c("POST", "/login", {"email": f"probe-{secrets.token_hex(4)}@example.invalid", "password": "wrong-password-1"})
    check("sign-in with unknown credentials is refused", st in (401, 429), str(st))
    st, _, b = c("GET", "/verify/CERT-0000-00000")
    check("public verify answers 'not valid' for an unknown number", st == 200 and json.loads(b) == {"valid": False}, f"{st} {b[:80]!r}")
    st, _, b = c("GET", "/verify/CERT-0000-00000", headers={"Accept": "text/html"})
    check("public verify page renders for browsers", st == 200 and b"No certificate with this number" in b, str(st))
    if args.http_url:
        st, h, _ = c("GET", "", url=args.http_url.rstrip("/") + "/ui")
        check("plain HTTP redirects to https", st in (301, 308) and h.get("Location", "").startswith("https://"), f"{st} {h.get('Location')}")


# ---- full flow (throwaway install only) ----
FRAMEWORK = {"code": "SMOKE-TEST", "name": "Smoke test framework (not a real rating system)", "version": "1", "building_types": ["commercial"],
             "levels": [{"name": "Certified", "min_points": 10}], "validity_years": 3, "lifecycle": "validated",
             "credits": [{"code": "P1", "category": "Basics", "name": "Prerequisite", "mandatory": True, "max_points": 0},
                         {"code": "E1", "category": "Energy", "name": "Energy credit", "mandatory": False, "max_points": 20}]}


def pdf(tag):
    return base64.b64encode(f"%PDF-1.4\n% smoke evidence {tag}\n%%EOF\n".encode()).decode()


def enrol_and_sign_in(c, email, password):
    """Sign in, enrol in MFA when the server asks for it, then sign in again with the second factor. Returns a full-scope token."""
    first = c.j("POST", "/login", {"email": email, "password": password})
    if first.get("mfa_required"): raise SystemExit(f"FAIL  {email} already has MFA enabled: --full needs an empty database")
    tok = first["token"]
    if not first.get("mfa_setup_required"):
        return tok, False
    st, _, b = c("GET", "/buildings", token=tok)
    if st != 403: raise SystemExit(f"FAIL  {email} without MFA could call the API ({st})")
    setup = c.j("POST", "/mfa/setup", token=tok)
    codes = c.j("POST", "/mfa/enable", {"code": totp(setup["secret"])}, token=tok)["recovery_codes"]
    c.j("POST", "/logout", token=tok)
    second = c.j("POST", "/login", {"email": email, "password": password})
    if not second.get("mfa_required"): raise SystemExit(f"FAIL  {email}: MFA was not asked for on the next sign-in")
    return c.j("POST", "/login/mfa", {"mfa_token": second["mfa_token"], "code": codes[0]})["token"], True


def full(c, args):
    boot = os.environ.get("BOOTSTRAP_TOKEN", "")
    if not boot: raise SystemExit("set BOOTSTRAP_TOKEN in the environment for --full")
    pw = {k: "Smoke-" + secrets.token_urlsafe(12) for k in ("admin", "owner", "assessor", "authority")}
    st, _, b = c("POST", "/bootstrap", {"name": "Smoke Platform", "type": "platform", "admin_password": pw["admin"]}, headers={"X-Bootstrap-Token": boot})
    if st != 200: raise SystemExit(f"FAIL  bootstrap -> {st}: {b[:200].decode(errors='replace')} (--full needs an empty database)")
    check("first administrator created with the bootstrap token", True)
    st, _, _ = c("POST", "/bootstrap", {"name": "Second", "type": "platform", "admin_password": pw["admin"]}, headers={"X-Bootstrap-Token": boot})
    check("bootstrap refuses to run twice", st == 409, str(st))
    admin, mfa = enrol_and_sign_in(c, "admin@platform", pw["admin"])
    check("administrator sign-in requires MFA enrolment, then a second factor", mfa)

    orgs = {k: c.j("POST", "/orgs", {"name": f"Smoke {k} org", "type": "developer"}, token=admin)["id"] for k in ("owner", "assessor", "authority")}
    for role in ("owner", "assessor", "authority"):
        c.j("POST", "/users", {"email": f"{role}@smoke.invalid", "role": role, "org_id": orgs[role], "password": pw[role]}, token=admin)
    owner, _ = enrol_and_sign_in(c, "owner@smoke.invalid", pw["owner"])
    forged = c.j("POST", "/login", {"email": "owner@smoke.invalid", "password": pw["owner"]}, headers={"X-Forwarded-For": "203.0.113.77"})["token"]
    addresses = [s["ip"] for s in c.j("GET", "/sessions", token=forged) if s["current"]]
    check("a client cannot forge its address with X-Forwarded-For", bool(addresses) and addresses[0] != "203.0.113.77", str(addresses))
    assessor, a_mfa = enrol_and_sign_in(c, "assessor@smoke.invalid", pw["assessor"])
    authority, c_mfa = enrol_and_sign_in(c, "authority@smoke.invalid", pw["authority"])
    check("assessor and authority are made to use MFA", a_mfa and c_mfa)

    vid = c.j("POST", "/frameworks", FRAMEWORK, token=admin)["version_id"]
    c.j("POST", f"/framework-versions/{vid}/publish", token=admin)
    credits = {x["code"]: x["id"] for x in c.j("GET", f"/framework-versions/{vid}", token=owner)["credits"]}
    building = c.j("POST", "/buildings", {"name": "Smoke Tower", "category": "commercial", "lat": 19.07, "lon": 72.87, "built_up_area": 5000, "floors": 5, "city": "Mumbai", "state": "Maharashtra"}, token=owner)
    check("building registered", bool(building.get("id")))
    app_id = c.j("POST", "/applications", {"building_id": building["id"], "version_id": vid}, token=owner)["id"]
    c.j("POST", f"/applications/{app_id}/claims", {"credit_id": credits["E1"], "points": 15}, token=owner)
    ev = c.j("POST", f"/applications/{app_id}/evidence", {"title": "Smoke evidence", "filename": "smoke.pdf", "content_base64": pdf(secrets.token_hex(6)),
                                                          "credit_ids": [credits["P1"], credits["E1"]], "folder": "Energy"}, token=owner)
    check("evidence uploaded through the file store and scanner", bool(ev.get("evidence_id")))
    st, _, b = c("GET", f"/evidence/{ev['evidence_id']}/file", token=owner)
    check("evidence file reads back intact", st == 200 and hashlib.sha256(b).hexdigest() == ev["sha256"], str(st))
    eicar = base64.b64encode(b"%PDF-1.4\n" + b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").decode()
    st, _, b = c("POST", f"/applications/{app_id}/evidence", {"title": "EICAR", "filename": "eicar.pdf", "content_base64": eicar, "credit_ids": [credits["E1"]], "folder": "Energy"}, token=owner)
    check("EICAR test file is refused", st == 422, f"{st} {b[:120]!r}")
    if args.expect_scanner:
        stat = c.j("GET", "/admin/storage", token=admin)
        check("ClamAV daemon answers", stat["scanner"]["engine"] == "clamav" and bool(stat["scanner"]["reachable"]), json.dumps(stat["scanner"]))
    st, _, _ = c("POST", "/verify-pdf", {"content_base64": "A" * (21 * 1024 * 1024)})
    check("a 21 MB request body is refused", st == 413, str(st))

    c.j("POST", f"/applications/{app_id}/submit", token=owner)
    c.j("POST", f"/applications/{app_id}/assign?assessor_email=assessor@smoke.invalid", token=authority)
    c.j("POST", f"/applications/{app_id}/conflict-declaration", {"conflict": False}, token=assessor)
    c.j("POST", f"/evidence/{ev['evidence_id']}/status?status=Accepted", token=assessor)
    for code, pts in (("P1", 0), ("E1", 15)):
        c.j("POST", f"/applications/{app_id}/decisions", {"credit_id": credits[code], "decision": "Accepted", "awarded_points": pts, "comment": "smoke test"}, token=assessor)
    c.j("POST", f"/applications/{app_id}/recommend", token=assessor)
    cert = c.j("POST", f"/applications/{app_id}/approve", token=authority)["certificate"]
    check("certificate issued", bool(cert), cert)
    st, h, b = c("GET", f"/certificates/{cert}/pdf", token=owner)
    check("certificate PDF downloads", st == 200 and b.startswith(b"%PDF-"), str(st))
    print(f"      certificate PDF signed: {h.get('X-PDF-Signed')}")
    st, _, b = c("GET", f"/verify/{cert}")
    check("public verify shows the certificate as valid", st == 200 and json.loads(b).get("valid") is True, f"{st} {b[:120]!r}")
    st, _, b = c("GET", f"/verify/{cert}", headers={"Accept": "text/html"})
    check("public verify page says the certificate is active", st == 200 and b"This certificate is active" in b, str(st))
    st, h, b = c("GET", f"/verify/{cert}/qr.png")
    check("certificate QR code renders", st == 200 and b.startswith(b"\x89PNG"), str(st))
    sched = c.j("GET", "/admin/scheduler", token=admin)
    check("background scheduler is enabled", sched["running_in_this_process"] is True)
    print(f"      smoke-test certificate number: {cert}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("base"); p.add_argument("--ca-file"); p.add_argument("--http-url"); p.add_argument("--full", action="store_true"); p.add_argument("--expect-scanner", action="store_true")
    args = p.parse_args(argv)
    c = Client(args.base, args.ca_file)
    read_only(c, args)
    if args.full: full(c, args)
    print(f"\n{'ALL CHECKS PASSED' if not FAILS else str(len(FAILS)) + ' CHECK(S) FAILED: ' + '; '.join(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__": sys.exit(main())
