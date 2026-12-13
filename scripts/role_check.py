#!/usr/bin/env python3
"""Sign in as every demo role and probe what each can read and write. Run after scripts/seed_demo.py.

    python scripts/role_check.py [http://127.0.0.1:8000]

Prints a matrix (OK = allowed, -- = refused with 403/404) and exits non-zero if a role gets something it should not."""
import json, sys, urllib.error, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/"); PW = "Demo-pass-1234"
ROLES = [("admin@platform", "Admin1", "Admin-demo-pass-1"), ("owner@demo", "Owner", PW), ("fm@demo", "Facility", PW), ("architect@demo", "Architect", PW), ("wireman@demo", "Wireman", PW),
         ("engineer@demo", "Engineer", PW), ("reviewer@demo", "Reviewer", PW), ("authority@demo", "Authority", PW), ("regulator@demo", "Regulator", PW), ("investor@demo", "Investor", PW)]


def req(method, path, tok=None, body=None):
    r = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, {"content-type": "application/json", **({"authorization": "Bearer " + tok} if tok else {})}, method=method)
    try:
        with urllib.request.urlopen(r) as x: return x.status, json.loads(x.read() or b"null")
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, None


def main():
    ADM = "admin@platform"; toks = {}
    for e, _, pw in ROLES:
        c, d = req("POST", "/login", body={"email": e, "password": pw})
        if c != 200: raise SystemExit(f"cannot sign in as {e}: run scripts/seed_demo.py first")
        toks[e] = d["token"]
    plaza = next(b for b in req("GET", "/buildings", toks[ADM])[1] if b["name"] == "Demo Plaza"); bid = plaza["id"]
    aid = next(a for a in req("GET", "/applications", toks[ADM])[1] if a["building"] == "Demo Plaza")["id"]
    tower = next(b for b in req("GET", "/buildings", toks[ADM])[1] if b["name"] == "Demo Tower")["id"]
    ro = lambda p: ("GET", p, None)
    # (label, who should be allowed, request)
    ALL = "*"
    reads = [("Own buildings list", ALL, ro("/buildings")), ("Portfolio dashboard", {"admin", "owner", "fm", "arch", "wire", "auth", "reg", "inv"}, ro("/dashboard/portfolio")), ("Notifications", ALL, ro("/notifications")),
             ("Building detail (Demo Plaza)", {"admin", "owner", "fm", "arch", "wire", "eng", "rev", "auth", "reg", "inv"}, ro(f"/buildings/{bid}")),
             ("Energy & meters", ALL, ro(f"/buildings/{bid}/consumption")), ("Water balance", ALL, ro(f"/buildings/{bid}/water-balance")), ("Waste register", ALL, ro(f"/buildings/{bid}/waste-summary")),
             ("Materials & carbon", ALL, ro(f"/buildings/{bid}/materials-summary")), ("Net-zero evaluation", ALL, ro(f"/buildings/{bid}/net-zero")),
             ("Assessment report", {"admin", "owner", "fm", "arch", "wire", "inv", "auth", "eng", "reg"}, ro(f"/applications/{aid}/assessment-report")),
             ("Audit trail", {"admin", "auth"}, ro("/audit?limit=5")), ("Admin: users", {"admin"}, ro("/users")), ("Admin: scheduler", {"admin"}, ro("/admin/scheduler")),
             ("Admin: e-mail outbox", {"admin"}, ro("/admin/outbox")), ("SLA overdue list", ALL, ro("/sla"))]
    writes = [("Edit claim on Demo Tower", {"owner", "arch"}, ("POST", f"/applications/{{}}/claims", {"credit_id": 1, "points": 0})),
              ("Add waste consignment (operation)", {"admin", "owner", "fm", "arch"}, ("POST", f"/buildings/{bid}/waste", dict(date="2026-01-05", phase="operation", stream="glass", destination="recycled", kg=5, hauler="X", ticket_ref="RC-{}"))),
              ("Add waste consignment (construction)", {"admin", "owner", "fm", "arch", "wire"}, ("POST", f"/buildings/{bid}/waste", dict(date="2026-01-05", phase="construction", stream="glass", destination="recycled", kg=5, hauler="X", ticket_ref="RC2-{}"))),
              ("Record water month", {"admin", "owner", "fm", "arch"}, ("PUT", f"/buildings/{bid}/water/2026-01", {"values": {"municipal": 1}})),
              ("Create a catalogue material", {"admin", "owner", "arch"}, ("POST", "/materials", dict(name="RC-{}", category="other", unit="kg", gwp_a1_a3=1))),
              ("Invite a user", {"admin"}, ("POST", "/users/1/invite", None)), ("Assign an assessor", {"admin", "auth"}, ("POST", f"/applications/{aid}/assign?assessor_email=engineer@demo", None)),
              ("Decide a credit", {"eng"}, ("POST", f"/applications/{aid}/decisions", dict(credit_id=999999, decision="Accepted", awarded_points=0)))]
    short = {"admin@platform": "admin", "owner@demo": "owner", "fm@demo": "fm", "architect@demo": "arch", "wireman@demo": "wire", "engineer@demo": "eng", "reviewer@demo": "rev", "authority@demo": "auth", "regulator@demo": "reg", "investor@demo": "inv"}
    import time; tag = str(int(time.time()))
    print(f"{'':40}" + "".join(f"{l:>11}" for _, l, _ in ROLES)); bad = []
    def run(label, who, rq, write):
        row = f"{label:40}"
        for e, _, _ in ROLES:
            m, p, b = rq; p = p.replace("{}", str(tower)) if "claims" in p else p
            if b: b = json.loads(json.dumps(b).replace("{}", tag + short[e]))
            c, _d = req(m, p, toks[e], b)
            if write: allowed = c not in (403, 404)       # a 422/409 means the role got past the permission check
            else: allowed = c == 200
            row += f"{'OK' if allowed else '--':>11}"
            exp = who == "*" or short[e] in who
            if allowed != exp and not (not write and c == 404 and not exp): bad.append(f"{label} as {e}: got {c}, expected {'allowed' if exp else 'refused'}")
        print(row)
    print("READ"); [run(l, w, r, False) for l, w, r in reads]
    print("WRITE (OK = permitted; the request itself may still be rejected as incomplete)"); [run(l, w, r, True) for l, w, r in writes]
    print("\nUNEXPECTED:" if bad else "\nAll roles behave as designed."); [print("  ", x) for x in bad]
    sys.exit(1 if bad else 0)


if __name__ == "__main__": main()
