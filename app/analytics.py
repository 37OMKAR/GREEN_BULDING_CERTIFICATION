"""Authority analytics: processing times, workload, outcomes, throughput. Pure functions over loaded rows."""
import datetime as dt, statistics

OPEN = ("Submitted", "Under review", "Clarification requested", "Technical review", "Ready for approval", "Appealed")


def _days(a, b): return round((b - a).total_seconds() / 86400, 2)


def _stats(vals):
    return {"n": len(vals), "mean": round(sum(vals) / len(vals), 1), "median": round(statistics.median(vals), 1), "max": round(max(vals), 1)} if vals else {"n": 0, "mean": None, "median": None, "max": None}


def build(apps, history, certs, users, now=None):
    now = now or dt.datetime.utcnow().replace(tzinfo=None)
    hist = {}
    for h in history: hist.setdefault(h.application_id, []).append(h)
    for v in hist.values(): v.sort(key=lambda h: (h.at, h.id))
    strip = lambda d: d.replace(tzinfo=None) if d is not None and d.tzinfo else d
    # time spent in each status (closed intervals only, plus the open one up to now)
    in_status = {}; totals = []; submitted_month = {}
    for a in apps:
        hs = hist.get(a.id, []); first_sub = next((h for h in hs if h.to_status == "Submitted"), None)
        if first_sub: submitted_month[strip(first_sub.at).strftime("%Y-%m")] = submitted_month.get(strip(first_sub.at).strftime("%Y-%m"), 0) + 1
        for i, h in enumerate(hs):
            end = strip(hs[i + 1].at) if i + 1 < len(hs) else (now if h.to_status in OPEN else None)
            if end is not None and h.to_status != "Draft": in_status.setdefault(h.to_status, []).append(max(0.0, _days(strip(h.at), end)))
        fin = next((h for h in reversed(hs) if h.to_status in ("Certificate issued", "Rejected", "Withdrawn")), None)
        if first_sub and fin and fin.to_status == "Certificate issued": totals.append(max(0.0, _days(strip(first_sub.at), strip(fin.at))))
    by_status = {}
    for a in apps: by_status[a.status] = by_status.get(a.status, 0) + 1
    name = {u.id: u.email for u in users}
    load = {}
    for a in apps:
        if a.status in OPEN and a.assessor_id: load[name.get(a.assessor_id, str(a.assessor_id))] = load.get(name.get(a.assessor_id, str(a.assessor_id)), 0) + 1
    unassigned = sum(1 for a in apps if a.status in OPEN and not a.assessor_id)
    ratings = {}; issued_month = {}; cert_status = {}
    for c in certs:
        st = c.status_on(now.date()); cert_status[st] = cert_status.get(st, 0) + 1
        if st == "Active": ratings[c.rating] = ratings.get(c.rating, 0) + 1
        if c.issued: issued_month[strip(c.issued).strftime("%Y-%m")] = issued_month.get(strip(c.issued).strftime("%Y-%m"), 0) + 1
    decided = by_status.get("Certificate issued", 0) + by_status.get("Rejected", 0)
    return {"applications_by_status": by_status, "total_applications": len(apps), "open_applications": sum(by_status.get(s, 0) for s in OPEN),
            "days_submission_to_certificate": _stats(totals), "days_in_status": {k: _stats(v) for k, v in sorted(in_status.items())},
            "assessor_workload": dict(sorted(load.items(), key=lambda kv: -kv[1])), "unassigned_open": unassigned,
            "approval_rate_pct": round(100 * by_status.get("Certificate issued", 0) / decided, 1) if decided else None,
            "outcomes": {"issued": by_status.get("Certificate issued", 0), "rejected": by_status.get("Rejected", 0), "withdrawn": by_status.get("Withdrawn", 0), "appealed": by_status.get("Appealed", 0)},
            "ratings": ratings, "certificate_status": cert_status, "submissions_by_month": dict(sorted(submitted_month.items())), "certificates_by_month": dict(sorted(issued_month.items()))}
