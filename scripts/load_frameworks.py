#!/usr/bin/env python3
"""Load the framework files in data/frameworks/ as DRAFT versions through the admin API (publish them after checking against the official documents).

  python scripts/load_frameworks.py http://127.0.0.1:8800 admin@platform 'password' [griha_v2019 igbc_nb_v4_owner ...]
"""
import json, pathlib, sys, httpx

def main():
    base, email, pw, *names = sys.argv[1:]
    d = pathlib.Path(__file__).parent.parent / "data" / "frameworks"
    files = [d / f"{n}.json" for n in names] or sorted(d.glob("*.json"))
    tok = httpx.post(f"{base}/login", json={"email": email, "password": pw}).json()["token"]; h = {"Authorization": f"Bearer {tok}"}
    for f in files:
        fw = json.loads(f.read_text()); body = {k: v for k, v in fw.items() if not k.startswith("_")}
        r = httpx.post(f"{base}/frameworks", json=body, headers=h, timeout=60)
        print(f.name, r.status_code, r.json())

if __name__ == "__main__": main()
