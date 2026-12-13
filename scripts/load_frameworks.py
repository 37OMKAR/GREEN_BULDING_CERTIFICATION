#!/usr/bin/env python3
"""Load the framework files in data/frameworks/ through the admin API. With --publish each version is published into the catalogue; the lifecycle recorded in the file (validated / under_validation) decides whether new applications are allowed.

  python scripts/load_frameworks.py http://127.0.0.1:8800 admin@platform 'password' [griha_v2019 igbc_nb_v4_owner ...]
"""
import json, pathlib, sys, httpx

def main():
    args = [a for a in sys.argv[1:] if a != "--publish"]; publish = "--publish" in sys.argv
    base, email, pw, *names = args
    d = pathlib.Path(__file__).parent.parent / "data" / "frameworks"
    files = [d / f"{n}.json" for n in names] or sorted(d.glob("*.json"))
    tok = httpx.post(f"{base}/login", json={"email": email, "password": pw}).json()["token"]; h = {"Authorization": f"Bearer {tok}"}
    for f in files:
        fw = json.loads(f.read_text()); body = {k: v for k, v in fw.items() if not k.startswith("_")}
        r = httpx.post(f"{base}/frameworks", json=body, headers=h, timeout=60)
        print(f.name, r.status_code, r.json())
        if publish and r.status_code == 200:      # published into the catalogue; new applications are enabled only when lifecycle is validated
            p = httpx.post(f"{base}/framework-versions/{r.json()['version_id']}/publish", headers=h, timeout=60); print("  publish", p.status_code, fw.get("lifecycle"))

if __name__ == "__main__": main()
