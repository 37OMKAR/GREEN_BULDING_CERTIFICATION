"""Operational digital twin: a live, schematic model of one building built from data the platform already holds.

It is NOT a 3D/BIM model. It stacks the floors, places each sensor on its floor, shows the latest reading against its comfort band, and rolls up
open alerts, daily energy against the recent norm, and open non-conformances. Pure functions; the endpoint gathers the rows."""
from __future__ import annotations
import datetime as dt

FRESH_HOURS = 6
RANK = {"alert": 3, "stale": 2, "ok": 1, "no_data": 0}


def sensor_state(kind, value, ts, band, now, fresh_hours=FRESH_HOURS):
    if value is None or ts is None: return "no_data"
    age = (now - dt.datetime.fromisoformat(ts)).total_seconds() / 3600
    if age > fresh_hours: return "stale"
    lo, hi = band
    return "ok" if (lo is None or value >= lo) and (hi is None or value <= hi) else "alert"


def build(floors, sensors, latest, bands, now, alerts=(), energy=(), open_ncs=0):
    """floors: [{level,label,area,use}]; sensors: [{id,name,kind,zone,floor,unit}]; latest: {sensor_id: (ts, value)};
    bands: {kind: (lo, hi)}; alerts: [{id,message,raised}]; energy: [{kind,unit,latest_day,value,typical}]."""
    levels = {f["level"]: dict(level=f["level"], label=f["label"], area=f.get("area"), use=f.get("use"), sensors=[]) for f in floors}
    unplaced = []
    for s in sensors:
        ts, v = latest.get(s["id"], (None, None)); st = sensor_state(s["kind"], v, ts, bands[s["kind"]], now)
        item = dict(id=s["id"], name=s["name"], kind=s["kind"], unit=s["unit"], zone=s.get("zone"), value=v, at=ts, state=st, band=list(bands[s["kind"]]))
        lv = s.get("floor")
        if lv is None: unplaced.append(item); continue
        levels.setdefault(lv, dict(level=lv, label=f"Level {lv}", area=None, use=None, sensors=[]))["sensors"].append(item)
    out = []
    for lv in sorted(levels, reverse=True):          # top floor first, as a stack
        f = levels[lv]; st = max((x["state"] for x in f["sensors"]), key=lambda k: RANK[k], default="no_data"); f["state"] = st
        f["counts"] = {k: sum(1 for x in f["sensors"] if x["state"] == k) for k in RANK}; out.append(f)
    en = []
    for e in energy:
        ratio = (e["value"] / e["typical"]) if e.get("typical") else None
        en.append(dict(e, ratio=round(ratio, 2) if ratio else None, state=None if ratio is None else ("alert" if ratio > 1.5 else "ok")))
    all_states = [x["state"] for f in out for x in f["sensors"]] + [x["state"] for x in unplaced]
    health = "alert" if (any(s == "alert" for s in all_states) or alerts or any(e["state"] == "alert" for e in en)) else "ok" if all_states or en else "no_data"
    return dict(generated=now.isoformat(timespec="seconds"), health=health, floors=out, unplaced_sensors=unplaced, open_alerts=list(alerts), energy=en, open_non_conformances=open_ncs,
                note="Schematic live view built from your sensors, meters and records. It is not a 3D or BIM model.")
