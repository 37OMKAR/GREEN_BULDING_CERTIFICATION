"""Data export and retention.

Export: a ZIP per organisation (JSON lines per table, a manifest with SHA-256 of every member, optionally the stored
files) and a JSON export of one person's own data. Retention: admin-set periods for operational data that grows without
bound (raw interval samples, read notifications, resolved alerts). Legal holds suspend purging for an organisation.
Never purged: audit log, certificates, applications, evidence records, score history (append-only by design).
"""
import datetime as dt, hashlib, io, json, zipfile
from sqlalchemy import delete, select
from . import models as M

# key -> (label, default days, minimum days)
CLASSES = {
    "notifications_read": ("Read in-app notifications", 180, 30),
    "alerts_resolved": ("Resolved monitoring alerts", 365, 90),
    "meter_samples": ("Raw meter interval samples (monthly readings already rolled up are kept)", 1095, 365),
    "sensor_samples": ("Raw indoor-environment sensor samples", 1095, 365),
}
SKIP = {"audit", "auth_sessions", "auth_tokens", "login_attempts", "job_runs", "email_outbox", "sso_providers", "sso_states", "sso_identities",
        "frameworks", "framework_versions", "credits", "framework_addenda", "emission_factors", "orgs", "users", "retention_policies", "legal_holds"}
USER_FIELDS = ("id", "email", "role", "org_id", "is_active", "mfa_enabled")


def effective(s):
    rows = {p.key: p for p in s.query(M.RetentionPolicy)}
    out = {}
    for k, (label, d, mn) in CLASSES.items():
        p = rows.get(k)
        out[k] = {"key": k, "label": label, "days": p.days if p else d, "enabled": bool(p.enabled) if p else False, "minimum_days": mn, "default_days": d}
    return out


def held_orgs(s): return {h.org_id for h in s.query(M.LegalHold).filter(M.LegalHold.released_at.is_(None))}


def _cut(days, nw): return nw - dt.timedelta(days=days)


def _targets(s, key, days, nw):
    """Select ids to purge for one class, leaving out organisations under legal hold."""
    held = held_orgs(s); cut = _cut(days, nw); iso = cut.strftime("%Y-%m-%dT%H:%M:%S")
    hb = {b.id for b in s.query(M.Building.id).filter(M.Building.org_id.in_(held))} if held else set()
    if key == "notifications_read":
        hu = {u.id for u in s.query(M.User.id).filter(M.User.org_id.in_(held))} if held else set()
        q = s.query(M.Notification.id).filter(M.Notification.read == True, M.Notification.created < cut)
        if hu: q = q.filter(~M.Notification.user_id.in_(hu))
        return M.Notification, [i for (i,) in q]
    if key == "alerts_resolved":
        q = s.query(M.Alert.id).filter(M.Alert.status == "resolved", M.Alert.raised < cut)
        if hb: q = q.filter(~M.Alert.building_id.in_(hb))
        return M.Alert, [i for (i,) in q]
    if key == "meter_samples":
        q = s.query(M.MeterSample.id).filter(M.MeterSample.ts < iso)
        if hb: q = q.filter(~M.MeterSample.meter_id.in_(s.query(M.Meter.id).filter(M.Meter.building_id.in_(hb))))
        return M.MeterSample, [i for (i,) in q]
    if key == "sensor_samples":
        q = s.query(M.SensorSample.id).filter(M.SensorSample.ts < iso)
        if hb: q = q.filter(~M.SensorSample.sensor_id.in_(s.query(M.Sensor.id).filter(M.Sensor.building_id.in_(hb))))
        return M.SensorSample, [i for (i,) in q]
    raise KeyError(key)


def run(s, dry_run=True, only=None, nw=None):
    """Apply the enabled policies. Dry run reports what each would remove."""
    nw = nw or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None); out = {}
    for k, p in effective(s).items():
        if only and k != only: continue
        if not p["enabled"] and not dry_run: out[k] = {"skipped": "policy off"}; continue
        model, ids = _targets(s, k, p["days"], nw); out[k] = {"days": p["days"], "enabled": p["enabled"], "eligible": len(ids)}
        if not dry_run and ids:
            n = 0
            for i in range(0, len(ids), 500): n += s.query(model).filter(model.id.in_(ids[i:i + 500])).delete(synchronize_session=False)
            out[k]["deleted"] = n
    if not dry_run: s.commit()
    return out


# ---------------------------------------------------------------- export
def _val(v):
    if isinstance(v, (dt.datetime, dt.date)): return v.isoformat()
    if isinstance(v, bytes): return None
    return v


def _row(o, cols): return {c: _val(getattr(o, c)) for c in cols}


def org_tables(s, org_id):
    """(table name, rows as dicts) for everything the organisation owns, following the foreign keys from its buildings."""
    scope = {"orgs": {org_id}}; tables = {}
    models = {m.__table__.name: m for m in M.Base.__subclasses__()}
    order = ["campuses", "materials", "buildings"]
    for t in M.Base.metadata.sorted_tables:
        if t.name not in order and t.name not in SKIP: order.append(t.name)
    for name in order:
        m = models.get(name)
        if m is None: continue
        t = m.__table__; q = None
        if name in ("campuses", "materials", "buildings"): q = s.query(m).filter(m.org_id == org_id)
        else:
            for c in t.columns:
                if not c.foreign_keys: continue
                parent = list(c.foreign_keys)[0].column.table.name
                if parent in scope and parent != "orgs":
                    q = s.query(m).filter(getattr(m, c.name).in_(scope[parent])); break
            if q is None: continue
        cols = [c.name for c in t.columns]; rows = [_row(o, cols) for o in q.order_by(m.id)]
        tables[name] = rows; scope[name] = {r["id"] for r in rows}
    # records tied to the organisation by something other than a foreign key from one of its buildings
    whole = lambda m, q: [_row(o, [c.name for c in m.__table__.columns]) for o in q.order_by(m.id)]
    numbers = [r["number"] for r in tables.get("certificates", [])]
    tables["cert_status_history"] = whole(M.CertStatusHistory, s.query(M.CertStatusHistory).filter(M.CertStatusHistory.certificate_number.in_(numbers)))
    tables["listings"] = whole(M.Listing, s.query(M.Listing).filter_by(org_id=org_id))
    mine = [r["id"] for r in tables["listings"]]
    tables["enquiries"] = whole(M.Enquiry, s.query(M.Enquiry).filter((M.Enquiry.from_org_id == org_id) | M.Enquiry.listing_id.in_(mine)))     # sent and received
    # people: no credentials, secrets, or session data
    tables["users"] = [_row(u, USER_FIELDS) for u in s.query(M.User).filter_by(org_id=org_id).order_by(M.User.id)]
    emails = [u["email"] for u in tables["users"]]
    tables["audit_by_org_users"] = [{"at": _val(a.at), "actor": a.actor, "action": a.action, "entity": a.entity, "detail": a.detail} for a in s.query(M.Audit).filter(M.Audit.actor.in_(emails)).order_by(M.Audit.id)] if emails else []
    return tables


def org_export(s, org, include_files=False, max_files_bytes=200 * 1024 * 1024, file_loader=None, max_rows=500000):
    from . import storage
    t = org_tables(s, org.id); buf = io.BytesIO(); members = {}; counts = {}; notes = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name, data):
            if isinstance(data, str): data = data.encode()
            z.writestr(name, data); members[name] = hashlib.sha256(data).hexdigest()
        for name, rows in t.items():
            if len(rows) > max_rows: notes.append(f"{name}: truncated to {max_rows} of {len(rows)} rows"); rows = rows[:max_rows]
            counts[name] = len(rows); put(f"data/{name}.jsonl", "".join(json.dumps(r, default=str, ensure_ascii=False) + "\n" for r in rows))
        if include_files:
            names = {}
            for tab, fn in (("evidence_versions", "filename"), ("attachments", "original_name"), ("utility_bills", "filename")):
                for r in t.get(tab, []):
                    if r.get("sha256"): names.setdefault(r["sha256"], r.get(fn))
            total = 0; got = 0
            flagged = {h for (h,) in s.query(M.FileScan.sha256).filter(M.FileScan.status == "infected")}
            for h, fnm in names.items():
                if h in flagged: notes.append(f"file {h[:12]} is quarantined by the virus scan and not included"); continue      # as for downloads
                try: data = (file_loader or storage.load)(h)
                except Exception: notes.append(f"file {h[:12]} missing from storage"); continue
                if total + len(data) > max_files_bytes: notes.append(f"files stopped at {max_files_bytes} bytes; {len(names) - got} not included"); break
                total += len(data); got += 1; put(f"files/{h}", data)
            put("files/index.json", json.dumps({h: n for h, n in names.items()}, indent=1))
        man = {"format": 1, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "organisation": {"id": org.id, "name": org.name, "type": org.type},
               "tables": counts, "files_included": bool(include_files), "notes": notes, "sha256": members,
               "not_included": ["credentials, secrets and sessions", "global framework definitions", "other organisations' records you can see through project teams",
                                "in-app notifications (personal to each user, who can download them with their own data export)",
                                "malware-scan verdicts (platform-wide, keyed by file content; quarantined files are listed in the notes)"]}
        z.writestr("manifest.json", json.dumps(man, indent=1))
    return buf.getvalue(), man


def person_export(s, u):
    nots = [_row(n, ("kind", "message", "ref", "read", "created")) for n in s.query(M.Notification).filter_by(user_id=u.id).order_by(M.Notification.id)]
    return {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "profile": {**_row(u, USER_FIELDS), "email_notifications": u.email_notifications, "email_muted": u.email_muted or [], "password_changed_at": _val(u.password_changed_at)},
            "sign_in_links": [{"provider_id": i.provider_id, "linked": _val(i.linked), "last_login": _val(i.last_login)} for i in s.query(M.SsoIdentity).filter_by(user_id=u.id)],
            "sessions": [{"created": _val(x.created), "last_seen": _val(x.last_seen), "ip": x.ip, "user_agent": x.user_agent, "revoked": x.revoked} for x in s.query(M.AuthSession).filter_by(user_id=u.id).order_by(M.AuthSession.id.desc()).limit(200)],
            "project_memberships": [_row(m, ("building_id", "access", "added_at")) for m in s.query(M.ProjectMember).filter_by(user_id=u.id)],
            "notifications": nots,
            "activity": [{"at": _val(a.at), "action": a.action, "entity": a.entity} for a in s.query(M.Audit).filter(M.Audit.actor == u.email).order_by(M.Audit.id.desc()).limit(5000)]}


def anonymise(s, x, nw=None):
    """Erase what identifies a person while keeping the records they took part in. The audit log is append-only and keeps the old address."""
    nw = nw or dt.datetime.now(dt.timezone.utc); pseudo = f"erased-{x.id}@invalid.example"
    n = {"sessions": s.query(M.AuthSession).filter_by(user_id=x.id).delete(), "tokens": s.query(M.AuthToken).filter_by(user_id=x.id).delete(),
         "sign_in_links": s.query(M.SsoIdentity).filter_by(user_id=x.id).delete(), "notifications": s.query(M.Notification).filter_by(user_id=x.id).delete(),
         "queued_mail": s.query(M.EmailOutbox).filter_by(user_id=x.id).delete(), "team_memberships": s.query(M.ProjectMember).filter_by(user_id=x.id).delete()}
    x.email = pseudo; x.password_hash = None; x.is_active = False; x.mfa_enabled = False; x.mfa_secret_enc = None; x.mfa_pending_enc = None; x.recovery_hashes = None
    x.email_notifications = False; x.email_muted = None; x.sessions_valid_after = int(nw.timestamp()) + 1
    return n
