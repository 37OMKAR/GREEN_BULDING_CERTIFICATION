#!/usr/bin/env python
"""Create a SELF-SIGNED signing key and certificate for testing certificate-PDF signatures.

Usage: python scripts/make_signing_cert.py OUT_DIR [common name] [passphrase]
Production needs a certificate issued by a recognised CA (for India: a licensed Certifying Authority's class 3 organisation
document-signing certificate); keep its key outside the repository and set SIGNING_KEY_FILE / SIGNING_CERT_FILE (see docs/DEPLOY.md).
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.pki import make_self_signed
if len(sys.argv) < 2: sys.exit(__doc__)
k, c = make_self_signed(sys.argv[1], *(sys.argv[2:3] or ["Green Building Platform (TEST ONLY)"]), passphrase=sys.argv[3] if len(sys.argv) > 3 else None)
print(f"key  {k}\ncert {c}\n\nexport SIGNING_KEY_FILE={k} SIGNING_CERT_FILE={c}" + (" SIGNING_KEY_PASSPHRASE=..." if len(sys.argv) > 3 else ""))
