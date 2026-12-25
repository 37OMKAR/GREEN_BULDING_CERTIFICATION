"""Protocol adapters for building-automation feeds.

The platform's HTTP ingest (`POST /ingest/samples`) is the single entry point. Brokers and field buses are bridged to it by `scripts/mqtt_bridge.py`,
which uses `parse_message` / `Batcher` from here (pure functions, tested without a broker). BACnet is reached through a BACnet-to-MQTT gateway
(e.g. bacnet2mqtt, Node-RED, a vendor gateway): publish each point's present-value as an MQTT message and this adapter takes it from there.
"""
from __future__ import annotations
import datetime as dt
import json
import time


class ProtocolError(ValueError): pass


def _iso(ts) -> str:
    if ts is None: return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if isinstance(ts, (int, float)):
        if ts > 1e12: ts = ts / 1000.0          # milliseconds
        return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if isinstance(ts, str):
        try: return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError: raise ProtocolError(f"unreadable timestamp {ts!r}")
    raise ProtocolError(f"unreadable timestamp {ts!r}")


def meter_from_topic(topic: str, prefix: str = "gb/") -> str:
    """`gb/<meter>` or `gb/<anything>/<meter>`: the last topic level names the meter."""
    if not topic.startswith(prefix): raise ProtocolError(f"topic {topic!r} is outside {prefix!r}")
    last = topic[len(prefix):].split("/")[-1].strip()
    if not last or last in ("+", "#"): raise ProtocolError("topic has no meter name")
    return last


def parse_message(topic: str, payload: bytes | str, prefix: str = "gb/") -> list[dict]:
    """One MQTT message -> list of `{meter, ts, value}` samples. Accepts:
      * a bare number               `12.5`                           (meter from topic, timestamp = now)
      * an object                   `{"value": 12.5, "ts": "..."}`   (also `v`, `t`, `meter`)
      * a list of the above objects (batches).
    Values must be finite and not negative (matching the HTTP endpoint)."""
    if isinstance(payload, (bytes, bytearray)):
        try: payload = payload.decode("utf-8")
        except UnicodeDecodeError: raise ProtocolError("payload is not UTF-8")
    text = payload.strip()
    if not text: raise ProtocolError("empty payload")
    default_meter = None
    try: default_meter = meter_from_topic(topic, prefix)
    except ProtocolError: pass
    try: data = json.loads(text)
    except ValueError: raise ProtocolError("payload is neither a number nor JSON")
    items = data if isinstance(data, list) else [data]
    if len(items) > 1000: raise ProtocolError("at most 1000 samples per message")
    out = []
    for it in items:
        if isinstance(it, bool): raise ProtocolError("boolean is not a reading")
        if isinstance(it, (int, float)): meter, ts, val = default_meter, None, it
        elif isinstance(it, dict):
            meter = it.get("meter", default_meter); ts = it.get("ts", it.get("t")); val = it.get("value", it.get("v"))
        else: raise ProtocolError("unsupported payload shape")
        if meter is None or str(meter).strip() == "": raise ProtocolError("no meter name (topic or payload)")
        if isinstance(val, bool) or not isinstance(val, (int, float)): raise ProtocolError("value must be a number")
        if val != val or val in (float("inf"), float("-inf")) or val < 0: raise ProtocolError("value must be zero or more")
        out.append({"meter": meter if isinstance(meter, int) else str(meter), "ts": _iso(ts), "value": float(val)})
    return out


class Batcher:
    """Collects samples and says when to flush (size or age), so a chatty broker becomes few HTTP calls."""
    def __init__(self, max_size: int = 200, max_age: float = 10.0, clock=time.monotonic):
        self.max_size, self.max_age, self.clock = max_size, max_age, clock; self.items: list[dict] = []; self.since = None

    def add(self, samples: list[dict]):
        if not self.items: self.since = self.clock()
        self.items.extend(samples)

    def due(self) -> bool:
        return bool(self.items) and (len(self.items) >= self.max_size or self.clock() - self.since >= self.max_age)

    def take(self) -> list[dict]:
        out, self.items, self.since = self.items[:self.max_size * 5], self.items[self.max_size * 5:], None
        if self.items: self.since = self.clock()
        return out
