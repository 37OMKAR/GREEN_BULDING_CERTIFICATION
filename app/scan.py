"""Malware scanning of uploaded files.

Two layers. The built-in check always runs: it finds the EICAR test file and flags PDFs that carry active content
(JavaScript, launch actions, embedded files). Optionally ClamAV (clamd) runs too. Settings:

  CLAMD_HOST / CLAMD_PORT (default 3310)  or  CLAMD_SOCKET   where clamd listens (SCAN_ENGINE is then 'clamav')
  SCAN_FAIL_OPEN=1        accept uploads, marked 'unscanned', when clamd cannot be reached (default: refuse them)
  SCAN_BLOCK_SUSPICIOUS=1 refuse PDFs with active content (default: accept and flag)
  SCAN_REQUIRED=1         production start-up fails unless ClamAV is configured
  SCAN_RESCAN_DAYS        how often stored files are scanned again with fresh signatures (default 7)
"""
import os, re, socket, struct
from .config import env


class ScanUnavailable(Exception): pass


EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
ACTIVE = [(re.compile(rb"/(JavaScript|JS)\b"), "JavaScript"), (re.compile(rb"/Launch\b"), "launch action"), (re.compile(rb"/EmbeddedFile\b"), "embedded file"), (re.compile(rb"/OpenAction\b"), "automatic action on open")]


def engine(): return "clamav" if (os.environ.get("CLAMD_HOST") or os.environ.get("CLAMD_SOCKET")) else "builtin"
def fail_open(): return os.environ.get("SCAN_FAIL_OPEN") == "1"
def block_suspicious(): return os.environ.get("SCAN_BLOCK_SUSPICIOUS") == "1"
def required(): return os.environ.get("SCAN_REQUIRED") == "1"


def builtin(data):
    if EICAR in data: return "infected", "EICAR test signature"
    if data.startswith(b"%PDF-"):
        found = sorted({label for rx, label in ACTIVE if rx.search(data)})
        if found: return "suspicious", "PDF contains " + ", ".join(found)
    return "clean", ""


def _conn():
    t = float(env("CLAMD_TIMEOUT", "30"))
    try:
        if os.environ.get("CLAMD_SOCKET"):
            s = socket.socket(socket.AF_UNIX); s.settimeout(t); s.connect(os.environ["CLAMD_SOCKET"]); return s
        return socket.create_connection((os.environ["CLAMD_HOST"], int(env("CLAMD_PORT", "3310"))), timeout=t)
    except OSError as e: raise ScanUnavailable(f"cannot reach the virus scanner ({type(e).__name__})")


def _ask(cmd, payload=None):
    s = _conn()
    try:
        s.sendall(cmd)
        if payload is not None:
            for i in range(0, len(payload), 65536):
                chunk = payload[i:i + 65536]; s.sendall(struct.pack("!I", len(chunk)) + chunk)
            s.sendall(struct.pack("!I", 0))
        buf = b""
        while not buf.endswith(b"\0") and not buf.endswith(b"\n"):
            d = s.recv(4096)
            if not d: break
            buf += d
        return buf.strip(b"\0\n ").decode("utf-8", "replace")
    except OSError as e: raise ScanUnavailable(f"virus scanner connection failed ({type(e).__name__})")
    finally: s.close()


def clamav(data):
    r = _ask(b"zINSTREAM\0", data)
    if r.endswith("OK"): return "clean", ""
    m = re.match(r"stream: (.+) FOUND$", r)
    if m: return "infected", m.group(1)[:200]
    raise ScanUnavailable("virus scanner error: " + r[:120])


def ping():
    try: return _ask(b"zPING\0") == "PONG"
    except ScanUnavailable: return False


def version():
    try: return _ask(b"zVERSION\0")[:120]
    except ScanUnavailable: return None


def scan(data):
    """Returns {status: clean|infected|suspicious|unscanned, detail, engine}. Raises ScanUnavailable when ClamAV is configured but unreachable and failing open is off."""
    st, d = builtin(data)
    if st == "infected": return {"status": st, "detail": d, "engine": "builtin"}
    if engine() == "clamav":
        try: cs, cd = clamav(data)
        except ScanUnavailable:
            if not fail_open(): raise
            return {"status": "unscanned", "detail": "virus scanner unreachable; accepted because SCAN_FAIL_OPEN=1", "engine": "clamav"}
        if cs == "infected": return {"status": cs, "detail": cd, "engine": "clamav"}
        return {"status": "suspicious" if st == "suspicious" else "clean", "detail": d, "engine": "clamav+builtin"}
    return {"status": st, "detail": d, "engine": "builtin"}
