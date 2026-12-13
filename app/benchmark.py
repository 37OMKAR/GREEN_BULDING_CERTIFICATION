"""Peer benchmarking: where one building's latest result sits among comparable buildings. Only aggregates leave this module, and only for groups of MIN_PEERS or more."""
MIN_PEERS = 5
INDICATORS = {"eui": ("kWh/m²/yr", "lower"), "water_intensity": ("L/m²/yr", "lower"), "operational_carbon": ("kgCO2e/m²/yr", "lower"),
              "waste_diversion": ("%", "higher"), "renewable_share": ("%", "higher"), "occupant_satisfaction": ("%", "higher")}


def pct(vals, p):
    s = sorted(vals); k = (len(s) - 1) * p; f = int(k); c = min(f + 1, len(s) - 1); return s[f] + (s[c] - s[f]) * (k - f)


def position(value, peers, better):
    """Share of peers this value beats (0-100, higher is better whichever direction counts as good)."""
    beat = sum(1 for v in peers if (value < v if better == "lower" else value > v)); tie = sum(1 for v in peers if v == value)
    return round(100 * (beat + tie / 2) / len(peers), 0)


def build(own, peer_values, peer_label):
    """own: {indicator: value}; peer_values: {indicator: [values of OTHER buildings]}."""
    out = {}
    for k, (unit, better) in INDICATORS.items():
        if k not in own: continue
        peers = peer_values.get(k, [])
        if len(peers) < MIN_PEERS: out[k] = {"value": round(own[k], 2), "unit": unit, "peers": len(peers), "available": False, "note": f"needs at least {MIN_PEERS} comparable buildings with a recorded result (have {len(peers)})"}; continue
        out[k] = {"value": round(own[k], 2), "unit": unit, "better": better, "available": True, "peers": len(peers), "median": round(pct(peers, .5), 2), "p25": round(pct(peers, .25), 2), "p75": round(pct(peers, .75), 2),
                  "better_than_pct": position(own[k], peers, better)}
    return {"peer_group": peer_label, "indicators": out}
