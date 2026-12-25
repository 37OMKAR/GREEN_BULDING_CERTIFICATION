"""Keeps secrets and personal data out of the server logs. Wired in by deploy/logging.json (uvicorn --log-config).

Access log: query-string values are replaced (the sign-in callback carries an OAuth code and state), and the public survey and tenant-portal
tokens in /s/... and /t/... paths are hidden. Successful health checks from inside the container are not logged.
Error log: database errors quote the statement's bound values and key values (e-mail addresses, password or token hashes); those are removed."""
import logging, re

_TOKEN_PATH = re.compile(r"^/(s|t)/[^/]+")
_PARAMETERS = re.compile(r"\[parameters: .*")                       # SQLAlchemy appends the bound values on one line
_KEY_VALUE = re.compile(r"(Key \([^)\n]*\)=)\(.*\)")                 # PostgreSQL DETAIL: Key (email)=(a@b.c) already exists
_ROW = re.compile(r"(Failing row contains )\(.*\)")


def redact_path(full_path):
    """'/sso/callback?code=abc&state=x' -> '/sso/callback?code=*&state=*'; '/s/TOKEN/info' -> '/s/***/info'."""
    path, sep, query = full_path.partition("?")
    path = _TOKEN_PATH.sub(r"/\1/***", path)
    if sep: path += "?" + "&".join((part.split("=", 1)[0] + "=*") if "=" in part else "*" for part in query.split("&"))
    return path


def redact_text(text):
    text = _PARAMETERS.sub("[parameters: redacted]", text)
    text = _KEY_VALUE.sub(r"\1(redacted)", text)
    return _ROW.sub(r"\1(redacted)", text)


class RedactFilter(logging.Filter):
    """For the uvicorn access logger, whose records carry (client, method, path, http_version, status)."""
    def filter(self, record):
        a = record.args
        if isinstance(a, tuple) and len(a) == 5 and isinstance(a[2], str):
            if a[2] == "/healthz" and a[4] == 200 and str(a[0]).startswith("127."): return False
            record.args = (a[0], a[1], redact_path(a[2]), a[3], a[4])
        return True


class SafeFormatter(logging.Formatter):
    def format(self, record):
        return redact_text(super().format(record))
