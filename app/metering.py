"""Utility meter data: validation, calendar-month allocation, coverage, anomalies and annual indicators."""
import csv, datetime as dt, io, statistics
from . import finite

KINDS = {"electricity": "kWh", "solar": "kWh", "gas": "kWh", "water": "kL", "recycled_water": "kL"}
QUALITY = ("actual", "estimated")


class MeterError(ValueError): pass


def d(x):
    try: return dt.date.fromisoformat(str(x))
    except Exception: raise MeterError(f"invalid date {x!r}; use YYYY-MM-DD")


def check_reading(r):
    s, e = d(r.get("period_start")), d(r.get("period_end"))
    if e < s: raise MeterError("period_end is before period_start")
    if (e - s).days > 400: raise MeterError("a reading cannot span more than 400 days")
    if e > dt.date.today() + dt.timedelta(days=1): raise MeterError("period_end is in the future")
    try: v = float(r.get("value"))
    except Exception: raise MeterError("value must be a number")
    if not finite.ok(v) or v < 0: raise MeterError("value must be zero or more (and a finite number)")
    q = r.get("quality") or "actual"
    if q not in QUALITY: raise MeterError("quality must be actual or estimated")
    return dict(period_start=s.isoformat(), period_end=e.isoformat(), value=v, quality=q, note=(r.get("note") or None))


def parse_csv(text):
    rd = csv.DictReader(io.StringIO(text.strip()))
    need = {"period_start", "period_end", "value"}
    if not rd.fieldnames or not need <= {f.strip() for f in rd.fieldnames}: raise MeterError("CSV needs columns period_start, period_end, value (optional quality, note)")
    out = []
    for n, row in enumerate(rd, start=2):
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        try: out.append(check_reading(row))
        except MeterError as e: raise MeterError(f"line {n}: {e}")
    if not out: raise MeterError("CSV has no rows")
    return out


def overlaps(new, existing):
    """new: list of validated dicts, existing: list of (start,end) ISO strings. Returns a message or None."""
    spans = [(a, b) for a, b in existing]
    for r in new:
        for a, b in spans:
            if r["period_start"] <= b and r["period_end"] >= a: return f"{r['period_start']}..{r['period_end']} overlaps an existing reading {a}..{b}"
        spans.append((r["period_start"], r["period_end"]))
    return None


def _days(s, e): return (e - s).days + 1


def allocate(readings, start, end):
    """Spread each reading evenly over its days; return {(year,month): value} and the set of covered dates inside [start,end]."""
    months = {}; covered = set()
    for r in readings:
        s, e = d(r.period_start), d(r.period_end); per = r.value / _days(s, e); day = max(s, start)
        while day <= min(e, end):
            k = (day.year, day.month); months[k] = months.get(k, 0) + per; covered.add(day); day += dt.timedelta(days=1)
    return months, covered


def summarise(meters, readings_by_meter, months=12):
    """meters: Meter rows; returns the consumption summary for the 12 months ending at the latest reading."""
    latest = [max(d(r.period_end) for r in rs) for rs in readings_by_meter.values() if rs]
    if not latest: return dict(window=None, kinds={}, indicators={}, notes=["no readings yet"])
    end = max(latest)
    # window = the last `months` whole-or-partial calendar months ending at `end`
    y, m = end.year, end.month - (months - 1)
    while m < 1: m += 12; y -= 1
    start = dt.date(y, m, 1); span = (end - start).days + 1
    kinds = {}
    for k in KINDS:
        ms = [x for x in meters if x.kind == k and x.active]
        if not ms: continue
        total = {}; cov = []
        for mt in ms:
            alloc, covered = allocate(readings_by_meter.get(mt.id, []), start, end)
            for key, v in alloc.items(): total[key] = total.get(key, 0) + v
            cov.append(len(covered) / span)
        series = []; yy, mm = start.year, start.month
        while (yy, mm) <= (end.year, end.month):
            series.append(dict(month=f"{yy}-{mm:02d}", value=round(total.get((yy, mm), 0), 2)))
            mm += 1
            if mm > 12: mm = 1; yy += 1
        vals = [x["value"] for x in series if x["value"] > 0]
        anomalies = []
        if len(vals) >= 4:
            med = statistics.median(vals)
            for x in series[1:-1]:      # first and last months are usually partial
                if x["value"] > 2 * med: anomalies.append(dict(month=x["month"], kind="spike", value=x["value"], median=round(med, 2)))
                elif 0 < x["value"] < 0.3 * med: anomalies.append(dict(month=x["month"], kind="drop", value=x["value"], median=round(med, 2)))
        gaps = [x["month"] for x in series if x["value"] == 0]
        est = sum(1 for mt in ms for r in readings_by_meter.get(mt.id, []) if r.quality == "estimated")
        kinds[k] = dict(unit=KINDS[k], total=round(sum(total.values()), 2), coverage=round(sum(cov) / len(cov), 3), meters=len(ms), series=series,
                        gap_months=gaps, anomalies=anomalies, estimated_readings=est)
    notes = []
    for k, v in kinds.items():
        if v["coverage"] < 0.9: notes.append(f"{k}: only {round(v['coverage']*100)}% of the {span} days are covered")
        if v["anomalies"]: notes.append(f"{k}: {len(v['anomalies'])} unusual month(s)")
    return dict(window=dict(start=start.isoformat(), end=end.isoformat(), days=span), kinds=kinds, notes=notes)


def indicators(summary, area_m2, min_cov=0.9):
    """Annual measured indicators, only from kinds with enough coverage. Annualised to 365 days. Returns {name: (inputs dict)}."""
    out = {}
    if not summary.get("window") or not area_m2: return out
    days = summary["window"]["days"]; K = summary["kinds"]
    ann = lambda k: K[k]["total"] * 365 / days
    energy_kinds = [k for k in ("electricity", "solar", "gas") if k in K]
    if "electricity" in K and K["electricity"]["coverage"] >= min_cov and all(K[k]["coverage"] >= min_cov for k in energy_kinds):
        total = sum(ann(k) for k in energy_kinds)
        out["eui"] = dict(annual_kwh=round(total, 1), area_m2=area_m2)
        if "solar" in K and total > 0: out["renewable_share"] = dict(renewable_kwh=round(min(ann("solar"), total), 1), total_kwh=round(total, 1))
    if "water" in K and K["water"]["coverage"] >= min_cov:
        out["water_intensity"] = dict(annual_litres=round((ann("water") + (ann("recycled_water") if "recycled_water" in K else 0)) * 1000, 1), area_m2=area_m2)
    return out


# ---------------- BMS / IoT feeds ----------------
import hashlib
import secrets

MAX_BATCH = 5000


def utcnow(): return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def new_key():
    k = "gbk_" + secrets.token_urlsafe(32); return k, k[:10], hash_key(k)


def hash_key(k): return hashlib.sha256(k.encode()).hexdigest()


def parse_ts(x):
    """Accepts ISO 8601 with Z or offset; returns UTC naive string 'YYYY-MM-DDTHH:MM:SS'."""
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except Exception: raise MeterError(f"invalid timestamp {x!r}; use ISO 8601, e.g. 2026-01-31T10:15:00Z")
    if t.tzinfo: t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    if t > utcnow() + dt.timedelta(days=1): raise MeterError("timestamp is in the future")
    return t.replace(microsecond=0).isoformat()


def median_prev(days, day, n=14):
    prev = [v for k, v in days.items() if day - dt.timedelta(days=n) <= k < day and v > 0]
    return (statistics.median(prev), len(prev)) if prev else (None, 0)


# ---------------- monthly operations report ----------------
import calendar


def month_bounds(month):
    try: y, m = map(int, month.split("-")); first = dt.date(y, m, 1)
    except Exception: raise MeterError("month must be YYYY-MM")
    return first, dt.date(y, m, calendar.monthrange(y, m)[1])


def _shift(first, months):
    y, m = first.year, first.month + months
    while m < 1: m += 12; y -= 1
    while m > 12: m -= 12; y += 1
    return dt.date(y, m, 1)


def _kind_month(meters, rbm, kind, first, last):
    ms = [x for x in meters if x.kind == kind and x.active]
    if not ms: return None
    days = (last - first).days + 1; total = 0.0; cov = []; daily = {}
    for mt in ms:
        alloc, covered = allocate(rbm.get(mt.id, []), first, last); total += sum(alloc.values()); cov.append(len(covered) / days)
        for r in rbm.get(mt.id, []):
            s, e = d(r.period_start), d(r.period_end); per = r.value / _days(s, e); day = max(s, first)
            while day <= min(e, last): daily[day.isoformat()] = daily.get(day.isoformat(), 0) + per; day += dt.timedelta(days=1)
    return dict(total=total, coverage=sum(cov) / len(cov), daily=daily)


def infer_interval(tss):
    """Typical spacing of interval samples in minutes (median of consecutive gaps), 60 when unknown."""
    s = sorted(tss)
    gaps = [(dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)).total_seconds() / 60 for a, b in zip(s, s[1:])]
    gaps = [g for g in gaps if 0 < g <= 1440]
    return int(statistics.median(gaps)) if gaps else 60


def pct(a, b): return None if not b else round((a - b) / b * 100, 1)


def month_report(building, meters, rbm, alerts, month, tariffs=(), bills_by_meter=None, samples_by_meter=None):
    first, last = month_bounds(month); prev = _shift(first, -1); prev_last = first - dt.timedelta(days=1)
    ly = _shift(first, -12); ly_last = dt.date(ly.year, ly.month, calendar.monthrange(ly.year, ly.month)[1])
    area = building.built_up_area or 0; kinds = {}; notes = []
    for k in KINDS:
        cur = _kind_month(meters, rbm, k, first, last)
        if not cur: continue
        p = _kind_month(meters, rbm, k, prev, prev_last); y = _kind_month(meters, rbm, k, ly, ly_last)
        dv = [(day, v) for day, v in sorted(cur["daily"].items())]
        peak = max(dv, key=lambda x: x[1]) if dv else None
        kinds[k] = dict(unit=KINDS[k], total=round(cur["total"], 2), coverage=round(cur["coverage"], 3), previous_month=round(p["total"], 2) if p and p["coverage"] > 0 else None,
                        change_vs_previous_pct=pct(cur["total"], p["total"]) if p and p["coverage"] > 0.5 and cur["coverage"] > 0.5 else None,
                        same_month_last_year=round(y["total"], 2) if y and y["coverage"] > 0 else None,
                        change_vs_last_year_pct=pct(cur["total"], y["total"]) if y and y["coverage"] > 0.5 and cur["coverage"] > 0.5 else None,
                        peak_day=dict(day=peak[0], value=round(peak[1], 2)) if peak else None, daily=[dict(day=a, value=round(b, 2)) for a, b in dv])
        if cur["coverage"] < 0.9: notes.append(f"{k}: data covers only {round(cur['coverage']*100)}% of the month, so totals understate use")
    ind = {}
    en = [k for k in ("electricity", "solar", "gas") if k in kinds]
    if "electricity" in kinds and area and all(kinds[k]["coverage"] >= 0.9 for k in en):
        tot = sum(kinds[k]["total"] for k in en); ind["energy_use_kwh_per_m2"] = round(tot / area, 2)
        if "solar" in kinds and tot: ind["renewable_share_pct"] = round(min(kinds["solar"]["total"], tot) / tot * 100, 1)
    if "water" in kinds and area and kinds["water"]["coverage"] >= 0.9: ind["water_litres_per_m2"] = round((kinds["water"]["total"] + kinds.get("recycled_water", {}).get("total", 0)) * 1000 / area, 1)
    cost = {}
    from . import tariffs as TF
    bills_by_meter = bills_by_meter or {}
    for k, v in kinds.items():
        bills = [b for m in meters if m.kind == k for b in bills_by_meter.get(m.id, [])]
        billed = TF.bill_alloc(bills, first, last) if bills else None
        tf = TF.in_effect(tariffs, k, last); est_c = None; detail = None
        if tf and TF.uses_interval(tf):
            ms_k = [m for m in meters if m.kind == k and m.active]; sm = samples_by_meter or {}
            sums = {}
            for m in ms_k:
                for ts, val in sm.get(m.id, []): sums[ts] = sums.get(ts, 0) + val
            if sums:
                ivs = [x.interval_minutes or infer_interval([ts for ts, _ in sm.get(x.id, [])]) for x in ms_k if sm.get(x.id)]
                detail = TF.compute(tf, sorted(sums.items()), max(ivs) if ivs else 60, first, last)
            if detail: est_c = detail["total"]
            else: notes.append(f"{k}: tariff '{tf.name}' needs interval data covering 90% of the month (time-of-use / demand); no estimate made")
        elif tf and v["coverage"] >= 0.9: est_c = TF.month_cost(tf, v["total"])
        if billed is not None or est_c is not None:
            cost[k] = dict(billed=billed, estimated=est_c, currency=(tf.currency if tf else (bills[0].currency if bills else None)), tariff=tf.name if tf else None)
            if detail: cost[k].update(peak_kw=detail["peak_kw"], peak_at=detail["peak_at"], demand_charge=detail["demand"], energy_charge=detail["energy"], by_period=detail["by_period"])
            if billed and est_c and abs(billed - est_c) / billed > 0.15: notes.append(f"{k}: billed {billed} differs from tariff estimate {est_c} by more than 15% - check the tariff or the bill")
    est = sum(1 for m in meters for r in rbm.get(m.id, []) if r.quality == "estimated" and r.period_start <= last.isoformat() and r.period_end >= first.isoformat())
    if est: notes.append(f"{est} estimated reading(s) contribute to this month")
    al = [dict(message=a.message, raised=str(a.raised)[:16], status=a.status) for a in alerts if first.isoformat() <= str(a.raised)[:10] <= last.isoformat()]
    return dict(building=dict(id=building.id, code=building.code, name=building.name, area_m2=area), month=month, period=dict(start=first.isoformat(), end=last.isoformat()),
                kinds=kinds, indicators=ind, cost=cost, alerts=al, notes=notes, generated=utcnow().isoformat(timespec="seconds") + "Z")


def report_pdf(r):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.graphics.shapes import Drawing, Rect
    st = getSampleStyleSheet(); buf = io.BytesIO(); green = colors.HexColor("#1F6E4A")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36, title=f"Operations report {r['month']}", author="Green Building Certification Platform")
    P = lambda x, s="BodyText": Paragraph(str(x).replace("&", "&amp;").replace("<", "&lt;"), st[s])
    f = lambda v, suf="": "–" if v is None else f"{v}{suf}"
    b = r["building"]; el = [P(f"Monthly operations report · {r['month']}", "Title"), P(f"{b['name']} ({b['code']}) · {b['area_m2']} m² · generated {r['generated']}"), Spacer(1, 8)]
    rows = [["Utility", "This month", "Previous month", "Change", "Same month last year", "Change", "Coverage"]]
    for k, v in r["kinds"].items():
        rows.append([k, f"{v['total']} {v['unit']}", f(v["previous_month"]), f(v["change_vs_previous_pct"], "%"), f(v["same_month_last_year"]), f(v["change_vs_last_year_pct"], "%"), f"{round(v['coverage']*100)}%"])
    if len(rows) > 1:
        t = Table(rows, repeatRows=1); t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)])); el.append(t)
    else: el.append(P("No meter data for this month."))
    if r["indicators"]:
        names = {"energy_use_kwh_per_m2": "Energy use (kWh/m²)", "renewable_share_pct": "Renewable share (%)", "water_litres_per_m2": "Water use (L/m²)"}
        el += [Spacer(1, 8), P("Indicators", "Heading3"), P(" · ".join(f"{names[k]}: {v}" for k, v in r["indicators"].items()))]
    if r.get("cost"):
        el += [Spacer(1, 8), P("Cost", "Heading3")]
        t2 = Table([["Utility", "Billed", "Estimated from tariff", "Tariff", "Peak demand"]] + [[k, f(c["billed"]) + " " + (c["currency"] or ""), f(c["estimated"]), c["tariff"] or "–", (f"{c['peak_kw']} kW, {c['peak_at']}" if c.get("peak_kw") is not None else "–")] for k, c in r["cost"].items()])
        t2.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)])); el.append(t2)
    for k, v in r["kinds"].items():
        if not v["daily"]: continue
        mx = max(x["value"] for x in v["daily"]) or 1; W, H = 500, 50; dr = Drawing(W, H); bw = W / len(v["daily"])
        for i, x in enumerate(v["daily"]): dr.add(Rect(i * bw, 0, max(bw - 1, 1), max(1, x["value"] / mx * H), fillColor=green, strokeColor=None))
        el += [Spacer(1, 6), P(f"{k}: daily use (peak {v['peak_day']['value']} {v['unit']} on {v['peak_day']['day']})", "Heading4"), dr]
    el += [Spacer(1, 8), P("Alerts this month", "Heading3")] + ([P(f"{a['raised']} · {a['message']} [{a['status']}]") for a in r["alerts"]] or [P("None.")])
    if r["notes"]: el += [Spacer(1, 8), P("Data quality notes", "Heading3")] + [P("• " + n) for n in r["notes"]]
    doc.build(el); return buf.getvalue()
