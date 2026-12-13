#!/usr/bin/env python3
"""Bridge an MQTT broker to the platform's /ingest/samples endpoint.

  pip install paho-mqtt httpx
  PLATFORM_URL=https://gb.example INGEST_KEY=<per-building key> MQTT_HOST=broker.local python scripts/mqtt_bridge.py

Subscribes to MQTT_TOPIC (default `gb/#`). Each message is `gb/<meter>` with a number or JSON (see app/protocols.py).
Failed posts are kept and retried; unreadable messages are logged and dropped. BACnet points reach this bridge through a BACnet-to-MQTT gateway.
"""
import os, sys, time, logging
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.protocols import parse_message, Batcher, ProtocolError

log = logging.getLogger("mqtt-bridge")


def flush(batcher, post):
    """post(list) -> True when accepted or permanently rejected (drop), False to retry later."""
    while batcher.due():
        chunk = batcher.take()
        if not post(chunk): batcher.items = chunk + batcher.items; return False
    return True


def http_poster(url, key):
    import httpx
    def post(samples):
        try: r = httpx.post(url.rstrip("/") + "/ingest/samples", json={"samples": samples}, headers={"X-Ingest-Key": key}, timeout=20)
        except httpx.HTTPError as e: log.warning("platform unreachable: %s", e); return False
        if r.status_code == 200: return True
        if r.status_code in (401, 403): log.error("ingest key rejected"); return False
        if r.status_code in (413, 422): log.error("batch rejected (%s): %s", r.status_code, r.text[:300]); return True   # retrying would never succeed
        log.warning("platform answered %s", r.status_code); return False
    return post


def main():
    import paho.mqtt.client as mqtt
    post = http_poster(os.environ["PLATFORM_URL"], os.environ["INGEST_KEY"]); b = Batcher(int(os.environ.get("BATCH_SIZE", "200")), float(os.environ.get("BATCH_SECONDS", "10")))
    prefix = os.environ.get("MQTT_PREFIX", "gb/")
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2) if hasattr(mqtt, "CallbackAPIVersion") else mqtt.Client()
    if os.environ.get("MQTT_USER"): cl.username_pw_set(os.environ["MQTT_USER"], os.environ.get("MQTT_PASSWORD"))
    if os.environ.get("MQTT_TLS") == "1": cl.tls_set()
    def on_message(_c, _u, msg):
        try: b.add(parse_message(msg.topic, msg.payload, prefix))
        except ProtocolError as e: log.warning("dropped %s: %s", msg.topic, e)
    cl.on_message = on_message
    cl.on_connect = lambda c, *a, **k: c.subscribe(os.environ.get("MQTT_TOPIC", prefix + "#"))
    cl.connect(os.environ["MQTT_HOST"], int(os.environ.get("MQTT_PORT", "1883"))); cl.loop_start()
    try:
        while True: flush(b, post); time.sleep(1)
    except KeyboardInterrupt: pass
    finally: cl.loop_stop(); flush(b, post)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO); main()
