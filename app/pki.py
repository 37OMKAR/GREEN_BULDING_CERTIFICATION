"""Digital signature of certificate PDFs (PAdES, via pyHanko) and verification of signed PDFs.

The platform signs with one organisation key that you supply (a certificate issued by a recognised CA is what makes the
signature trusted by Adobe Reader and similar; a self-signed one is for testing only). Configuration, all optional:

  SIGNING_KEY_FILE + SIGNING_CERT_FILE [+ SIGNING_CHAIN_FILE] [+ SIGNING_KEY_PASSPHRASE]   PEM files
  or SIGNING_P12_FILE [+ SIGNING_P12_PASSPHRASE]                                           PKCS#12 bundle
  SIGNING_TRUST_FILE   PEM bundle of roots/old signing certificates the platform itself trusts when verifying (default: the chain + signing certificate)
  SIGNING_TSA_URL      RFC 3161 time-stamp server; adds a trusted signing time that outlives the certificate
  SIGNING_REQUIRED=1   refuse to hand out certificate PDFs that cannot be signed
"""
import datetime as dt
import functools
import hashlib
import io
import os
import re
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization


class PkiError(Exception): pass


def _cfg():
    e = os.environ.get
    return tuple(e(k) for k in ("SIGNING_KEY_FILE", "SIGNING_CERT_FILE", "SIGNING_CHAIN_FILE", "SIGNING_KEY_PASSPHRASE", "SIGNING_P12_FILE", "SIGNING_P12_PASSPHRASE", "SIGNING_TRUST_FILE", "SIGNING_TSA_URL"))


def configured(): c = _cfg(); return bool((c[0] and c[1]) or c[4])


def required(): return os.environ.get("SIGNING_REQUIRED") == "1"


@functools.lru_cache(maxsize=4)
def _load(cfg):
    from pyhanko.sign import signers
    key, cert, chain, kp, p12, p12p, trust, tsa = cfg
    try:
        if p12: signer = signers.SimpleSigner.load_pkcs12(p12, passphrase=p12p.encode() if p12p else None)
        else: signer = signers.SimpleSigner.load(key, cert, ca_chain_files=(chain,) if chain else (), key_passphrase=kp.encode() if kp else None)
    except Exception as ex: raise PkiError(f"cannot load the signing key/certificate: {type(ex).__name__}: {ex}")
    if signer is None: raise PkiError("cannot load the signing key/certificate")
    roots = [signer.signing_cert, *signer.cert_registry]
    if trust:
        try: roots = list(_pem_certs(open(trust, "rb").read()))
        except Exception as ex: raise PkiError(f"cannot read SIGNING_TRUST_FILE: {ex}")
    return signer, roots


def _pem_certs(data):
    from asn1crypto import pem, x509 as ax
    for t, _, der in pem.unarmor(data, multiple=True):
        if t == "CERTIFICATE": yield ax.Certificate.load(der)


def signer():
    if not configured(): raise PkiError("signing is not configured")
    return _load(_cfg())


def fingerprint(c): return hashlib.sha256(c.dump()).hexdigest()


def _name(n):
    try: return n.human_friendly
    except Exception: return str(n)


def status():
    if not configured(): return {"configured": False, "required": required()}
    try: sg, roots = signer()
    except PkiError as e: return {"configured": True, "ok": False, "error": str(e), "required": required()}
    c = sg.signing_cert; nb = c["tbs_certificate"]["validity"]["not_before"].native; na = c["tbs_certificate"]["validity"]["not_after"].native
    now = dt.datetime.now(dt.timezone.utc); self_signed = c.subject == c.issuer
    warn = []
    if na < now: warn.append("the signing certificate has expired: new signatures will not validate")
    elif (na - now).days < 60: warn.append(f"the signing certificate expires in {(na - now).days} days: order a replacement")
    if self_signed: warn.append("self-signed certificate: signatures are intact but not trusted by Adobe Reader or other third parties")
    if not _cfg()[7]: warn.append("no time-stamp server (SIGNING_TSA_URL): the signing time is not independently proven")
    return {"configured": True, "ok": True, "required": required(), "subject": _name(c.subject), "issuer": _name(c.issuer), "self_signed": self_signed, "not_before": nb.isoformat(), "not_after": na.isoformat(),
            "days_left": (na - now).days, "sha256": fingerprint(c), "timestamping": bool(_cfg()[7]), "warnings": warn}


def certificate_pem():
    sg, _ = signer(); out = [sg.signing_cert.dump()] + [c.dump() for c in sg.cert_registry if c.dump() != sg.signing_cert.dump()]
    from asn1crypto import pem
    return "".join(pem.armor("CERTIFICATE", d).decode() for d in out)


def sign_pdf(data, reason="Green building certificate issued by the certification platform", location=None, name=None):
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers, timestamps
    sg, _ = signer(); tsa = _cfg()[7]
    try:
        meta = signers.PdfSignatureMetadata(field_name="PlatformSignature", reason=reason, location=location, name=name, md_algorithm="sha256")
        w = IncrementalPdfFileWriter(io.BytesIO(data))
        return signers.sign_pdf(w, meta, signer=sg, timestamper=timestamps.HTTPTimeStamper(tsa) if tsa else None).getvalue()
    except Exception as ex: raise PkiError(f"signing failed: {type(ex).__name__}: {ex}")


def verify_pdf(data):
    """Report on every signature in a PDF. 'trusted' means the chain ends at a certificate this platform trusts (SIGNING_TRUST_FILE / its own)."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext
    try: r = PdfFileReader(io.BytesIO(data)); sigs = list(r.embedded_regular_signatures)
    except Exception: raise PkiError("this is not a readable PDF")
    if not sigs: return {"signed": False, "signatures": []}
    roots = signer()[1] if configured() else []
    out = []
    for sg in sigs:
        try:
            vc = ValidationContext(trust_roots=roots, allow_fetching=False, revocation_mode="soft-fail") if roots else ValidationContext(allow_fetching=False, revocation_mode="soft-fail")
            st = validate_pdf_signature(sg, signer_validation_context=vc)
            c = st.signing_cert
            out.append({"field": sg.field_name, "intact": bool(st.intact), "valid": bool(st.valid), "trusted": bool(st.trusted), "covers_whole_file": st.modification_level is not None and st.modification_level.name == "NONE",
                        "modification": st.modification_level.name if st.modification_level is not None else None, "signer": _name(c.subject) if c is not None else None, "sha256": fingerprint(c) if c is not None else None,
                        "signed_at": (st.timestamp_validity.timestamp.isoformat() if getattr(st, "timestamp_validity", None) is not None else (sg.self_reported_timestamp.isoformat() if sg.self_reported_timestamp else None)),
                        "time_source": "trusted time-stamp" if getattr(st, "timestamp_validity", None) is not None else "claimed by the signer", "ok": bool(st.bottom_line)})
        except Exception as ex:
            out.append({"field": sg.field_name, "intact": False, "valid": False, "trusted": False, "ok": False, "error": f"{type(ex).__name__}: {ex}"[:200]})
    return {"signed": True, "signatures": out, "ok": all(x.get("ok") for x in out)}


def certificate_numbers(data):
    try:
        from pypdf import PdfReader
        t = " ".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    except Exception: return []
    return sorted(set(re.findall(r"CERT-\d{4}-\d{5}", t)))


def make_self_signed(directory, common_name="Green Building Platform (TEST ONLY)", days=730, passphrase=None):
    """Create key.pem + cert.pem for testing. Never use for production."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    n = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, common_name), x509.NameAttribute(x509.NameOID.ORGANIZATION_NAME, "Self-signed test")])
    now = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=days))
         .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False, data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).sign(k, hashes.SHA256()))
    enc = serialization.BestAvailableEncryption(passphrase.encode()) if passphrase else serialization.NoEncryption()
    os.makedirs(directory, exist_ok=True); kp, cp = os.path.join(directory, "key.pem"), os.path.join(directory, "cert.pem")
    fd = os.open(kp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, enc))
    open(cp, "wb").write(c.public_bytes(serialization.Encoding.PEM)); return kp, cp
