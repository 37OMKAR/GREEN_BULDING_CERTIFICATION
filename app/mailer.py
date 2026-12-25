"""E-mail delivery. Backends: 'smtp' (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM) or 'memory' (tests).
With nothing configured, no e-mail is queued at all and the platform behaves as before (in-app notifications only)."""
import os, smtplib, ssl
from .config import env
from email.message import EmailMessage

SENT: list[dict] = []          # the 'memory' backend keeps what it "sent" here
FAIL_NEXT = {"n": 0}           # tests: make the next n deliveries fail

class MailError(Exception): pass

def backend():
    b = os.environ.get("MAIL_BACKEND", "").strip().lower()
    if b: return b
    return "smtp" if os.environ.get("SMTP_HOST") else ""

def enabled(): return backend() in ("smtp", "memory")

def sender(): return env("SMTP_FROM", "no-reply@greenbuilding.local")

def build(to, subject, body):
    m = EmailMessage()          # rejects header values containing newlines
    m["From"], m["To"], m["Subject"] = sender(), to, subject
    m.set_content(body); return m

def send(to, subject, body):
    b = backend(); m = build(to, subject, body)
    if b == "memory":
        if FAIL_NEXT["n"] > 0: FAIL_NEXT["n"] -= 1; raise MailError("simulated delivery failure")
        SENT.append({"to": to, "subject": subject, "body": body}); return
    if b != "smtp": raise MailError("no mail backend configured")
    host = os.environ.get("SMTP_HOST"); port = int(env("SMTP_PORT", "587"))
    try:
        if port == 465:
            srv = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context())
        else:
            srv = smtplib.SMTP(host, port, timeout=15)
        with srv:
            if port != 465 and os.environ.get("SMTP_STARTTLS", "1") != "0": srv.starttls(context=ssl.create_default_context())
            if os.environ.get("SMTP_USER"): srv.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
            srv.send_message(m)
    except (OSError, smtplib.SMTPException) as e:
        raise MailError(str(e)[:300])
