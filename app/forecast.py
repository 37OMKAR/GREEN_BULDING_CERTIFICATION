"""Consumption forecast from monthly history: seasonal pattern x recent trend, with an honest uncertainty band.

Method (deliberately simple and explainable): the same calendar month last year, scaled by the year-on-year ratio of the most recent months
(with 24+ months), otherwise the same month last year unscaled (lower confidence). The band comes from how far this method would have missed
on the months we can check; with too little history no band is claimed."""
from __future__ import annotations
import statistics


def _next_month(m: str):
    y, mm = int(m[:4]), int(m[5:7]); mm += 1
    if mm > 12: mm, y = 1, y + 1
    return f"{y}-{mm:02d}"


def forecast(series, horizon=6, recent=6):
    """series: [{'month','value'}] complete months, oldest first, no gaps expected (zeros are treated as missing). Returns dict."""
    s = [(x["month"], x["value"]) for x in series if x["value"] and x["value"] > 0]
    if len(s) < 12: return dict(ok=False, reason=f"need at least 12 months with readings (have {len(s)})")
    d = dict(s); months = [m for m, _ in s]; last = months[-1]
    def prev(m, n=1): return f"{int(m[:4]) - n}-{m[5:7]}"
    ratio = None
    if len(s) >= 24:
        pairs = [(d[m], d[prev(m)]) for m in months[-recent:] if prev(m) in d]
        if len(pairs) >= 3 and sum(b for _, b in pairs) > 0:
            ratio = sum(a for a, _ in pairs) / sum(b for _, b in pairs)
            ratio = max(0.5, min(1.5, ratio))           # a run of odd months should not extrapolate wildly
    def predict(m, rat): return d[prev(m)] * (rat or 1.0) if prev(m) in d else None
    # back-test: how far would the method have been off on the months we can check?
    errs = []
    for m in months:
        if prev(m) in d: errs.append(abs(d[m] - d[prev(m)]) / d[m])   # unscaled same-month-last-year miss: the conservative yardstick
    spread = statistics.median(errs) if len(errs) >= 6 else None
    out = []; m = last
    for _ in range(horizon):
        m = _next_month(m); p = predict(m, ratio)
        if p is None: out.append(dict(month=m, value=None)); continue
        row = dict(month=m, value=round(p, 1))
        if spread is not None: row.update(low=round(p * (1 - 1.5 * spread), 1), high=round(p * (1 + 1.5 * spread), 1))
        out.append(row)
    done = [x for x in out if x["value"] is not None]
    return dict(ok=True, method="same month last year" + (f" x recent trend ({round((ratio - 1) * 100, 1):+}%)" if ratio else ""), trend_ratio=round(ratio, 3) if ratio else None,
                typical_error_pct=round(spread * 100, 1) if spread is not None else None, confidence="medium" if ratio and spread is not None and spread < 0.15 else "low",
                months=out, next_total=round(sum(x["value"] for x in done), 1) if done else None)
