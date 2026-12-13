#!/usr/bin/env python3
"""BACnet/IP gateway: reads the point list from the platform, polls the devices and posts the readings back.

  pip install BAC0 httpx
  PLATFORM_URL=https://gb.example INGEST_KEY=<per-building key> BACNET_IP=192.168.1.50/24 python scripts/bacnet_gateway.py

Points are defined in the portal (Connected building page / POST /buildings/{id}/bms-points). Each BACnet point needs the device's network
address in `address` (for example 192.168.1.10), the object type and instance. Present-value is read; the platform converts units and
rejects implausible values. THIS SCRIPT HAS NOT BEEN RUN AGAINST REAL BACnet DEVICES: the polling logic is tested with a fake reader only.
Run it first against a test device and compare the readings with the controller's own display."""
import os, sys, time, logging
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import bms

log = logging.getLogger("bacnet-gateway")


def bacnet_reader(ip):
    import BAC0                                   # optional dependency, only needed when run against a real network
    net = BAC0.lite(ip=ip)
    def read(p):
        if p["protocol"] != "bacnet": raise bms.BmsError(f"protocol {p['protocol']} is not handled by this gateway")
        if not p.get("address"): raise bms.BmsError("BACnet point has no device address")
        return net.read(f"{p['address']} {p['object_type']} {p['object_instance']} presentValue")
    return read


def cycle(points, read, post_meters, post_sensors, now=None):
    m, s, problems = bms.collect(points, read, now)
    ok_m = post_meters(m) if m else True; ok_s = post_sensors(s) if s else True
    for pr in problems: log.warning("point %s: %s", pr["point"], pr["error"])
    return {"meters": len(m), "sensors": len(s), "problems": problems, "posted": bool(ok_m and ok_s)}


def main():
    import httpx
    url, key, ip = os.environ["PLATFORM_URL"].rstrip("/"), os.environ["INGEST_KEY"], os.environ["BACNET_IP"]
    h = {"X-Ingest-Key": key}; read = bacnet_reader(ip); every = int(os.environ.get("POLL_SECONDS", "60"))
    def post(path, key_):
        def f(items):
            try: r = httpx.post(url + path, json={"samples": items}, headers=h, timeout=20)
            except httpx.HTTPError as e: log.warning("platform unreachable: %s", e); return False
            if r.status_code != 200: log.warning("platform rejected %s: %s", path, r.text[:300])
            return r.status_code in (200, 422)        # 422 = permanently bad data, do not resend forever
        return f
    while True:
        try: pts = httpx.get(url + "/ingest/config", headers=h, timeout=20).json()["points"]
        except Exception as e: log.warning("cannot fetch point list: %s", e); time.sleep(every); continue
        log.info("%s", cycle(pts, read, post("/ingest/samples", "meter"), post("/ingest/ieq", "sensor")))
        time.sleep(every)


if __name__ == "__main__": logging.basicConfig(level=logging.INFO); main()
