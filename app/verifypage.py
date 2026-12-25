"""The public certificate check as a readable page. It shows exactly the fields of the JSON answer and nothing more; every value is escaped."""
from __future__ import annotations
from html import escape

LABELS = [("status", "Status"), ("building", "Building"), ("building_id", "Building code"), ("rating", "Rating"), ("issued", "Issued"),
          ("valid_until", "Valid until"), ("superseded_by", "Replaced by certificate"), ("pdf_signing_certificate_sha256", "PDF signing certificate (SHA-256)")]


def render(number: str, result: dict) -> str:
    if "status" not in result: tone, title = "bad", "No certificate with this number"
    elif result["valid"]: tone, title = "good", "This certificate is active"
    else: tone, title = "bad", f"Not currently valid: {result['status']}"
    rows = [("Certificate number", number)] + [(label, "No expiry date" if k == "valid_until" and result.get(k) is None else str(result[k])[:10] if k in ("issued", "valid_until") else result[k])
                                                for k, label in LABELS if k in result]
    token = result.get("integrity_token_matches")
    if token is not None: rows.append(("Link from the certificate", "Matches our records" if token else "Does NOT match our records: treat the document with caution"))
    body = "".join(f"<tr><th>{escape(str(k))}</th><td>{escape(str(v))}</td></tr>" for k, v in rows)
    return ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>Certificate check · GreenBuild</title><link rel=\"stylesheet\" href=\"/static/verify.css\"></head><body><main class=\"{tone}\">"
            f"<p class=\"brand\">GreenBuild · certificate check</p><h1>{escape(title)}</h1><table>{body}</table>"
            "<p class=\"note\">Checked against this platform's records at the time you opened this page. It does not by itself show recognition by any rating body.</p></main></body></html>")
