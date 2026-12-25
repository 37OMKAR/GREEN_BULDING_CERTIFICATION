"""Checks that run before the web server starts in production: `python -m app.preflight` (see scripts/start.sh).

app.main.production_checks() looks at environment variables only. This also looks at what they lead to: the database role (row-level security
does nothing for a superuser or the table owner), whether the schema is migrated and protected, whether files can be stored and signed, and
placeholder secrets. It changes nothing and never prints a secret. Exit status 1 means: do not start; the reasons are on standard error.
Outside APP_ENV=production it does nothing unless given --strict."""
import json, os, pathlib, re, sys, tempfile, time
from urllib.parse import urlsplit

from .config import env

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLACEHOLDER = re.compile(r"change[-_ ]?(me|this)|your[-_ ]?(secret|password|token)|replace[-_ ]?me|example|placeholder|^<.*>$|^(secret|password|admin|test)$", re.I)
INTEGERS = ("RATE_LIMIT_PER_MIN", "TOKEN_TTL_SECONDS", "SESSION_MAX_SECONDS", "LOGIN_MAX_FAILURES", "LOGIN_LOCK_MINUTES", "MIN_PASSWORD_LENGTH",
            "MAX_BODY_BYTES", "MAX_UPLOAD_BYTES", "EXPORT_MAX_FILE_BYTES", "SURVEY_MAX_PER_HOUR", "TENANT_MAX_PER_HOUR", "ENQUIRIES_PER_DAY",
            "APPEAL_WINDOW_DAYS", "SCAN_RESCAN_DAYS", "SMTP_PORT", "CLAMD_PORT", "WEB_CONCURRENCY")
CONNECTIONS_PER_WORKER = 15          # SQLAlchemy's default pool (5) plus overflow (10); app/models.py does not change it


def weak(value, minimum):
    """Why this value is not acceptable as a secret, or None."""
    if len(value) < minimum: return f"is shorter than {minimum} characters"
    if PLACEHOLDER.search(value): return "looks like a placeholder"
    if len(set(value)) < 8: return "has too few different characters to be random"
    return None


def check_settings():
    """(errors, warnings) from the environment alone."""
    errors, warnings = [], []
    why = weak(os.environ.get("APP_SECRET", ""), 32)
    if why: errors.append(f"APP_SECRET {why} (generate one with: openssl rand -base64 36)")
    token = env("BOOTSTRAP_TOKEN")
    if token and weak(token, 16): errors.append(f"BOOTSTRAP_TOKEN {weak(token, 16)}")
    for name in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
        url = env(name)
        if not url or url.startswith("sqlite"): continue
        try:
            from sqlalchemy.engine import make_url
            password = make_url(url).password
        except Exception:
            errors.append(f"{name} cannot be parsed (a password with @ or % in it must be percent-encoded; use: openssl rand -hex 32)"); continue
        if password is None: continue
        if PLACEHOLDER.search(password): errors.append(f"the database password in {name} looks like a placeholder")
        elif len(password) < 16: warnings.append(f"the database password in {name} is shorter than 16 characters")
    host = (urlsplit(os.environ.get("PUBLIC_BASE_URL", "")).hostname or "").lower()
    if host.endswith((".example", ".example.com", ".example.org", ".example.net")) or host in ("example.com", "example.org", "example.net"):
        errors.append("PUBLIC_BASE_URL still has the example domain: set DOMAIN to your own")
    if host == "localhost": warnings.append("PUBLIC_BASE_URL is localhost: browsers will not trust the certificate, and links sent to users will not work")
    if env("MFA_ENC_KEY"):
        try:
            from cryptography.fernet import Fernet
            Fernet(os.environ["MFA_ENC_KEY"].encode())
        except Exception: errors.append("MFA_ENC_KEY is not a valid Fernet key, so enrolling in two-factor authentication would fail (leave it empty to derive one from APP_SECRET)")
    for name in INTEGERS:
        if env(name) is None: continue
        try: int(os.environ[name])
        except ValueError: errors.append(f"{name} must be a whole number")
    if env("SLA_DAYS_JSON"):
        try: ok = isinstance(json.loads(os.environ["SLA_DAYS_JSON"]), dict)
        except ValueError: ok = False
        if not ok: errors.append("SLA_DAYS_JSON must be a JSON object")
    if os.environ.get("SSO_ALLOW_HTTP") == "1": errors.append("SSO_ALLOW_HTTP=1 sends sign-in data in clear text: remove it")
    if os.environ.get("SSO_ALLOW_PRIVATE") == "1": warnings.append("SSO_ALLOW_PRIVATE=1: an identity provider may be on a private address")
    mfa = os.environ.get("REQUIRE_MFA_ROLES")
    if mfa is not None and "admin" not in [r.strip() for r in mfa.split(",")]: warnings.append("REQUIRE_MFA_ROLES does not include admin: administrators can sign in with a password alone")
    if os.environ.get("RATE_LIMIT_PER_MIN") == "0": warnings.append("RATE_LIMIT_PER_MIN=0: the request limiter is off")
    if os.environ.get("SCAN_REQUIRED") != "1": warnings.append("SCAN_REQUIRED is not 1: nothing stops the app running without a virus scanner")
    if os.environ.get("SCAN_FAIL_OPEN") == "1": warnings.append("SCAN_FAIL_OPEN=1: uploads are accepted unscanned while the scanner is down")
    if not env("SMTP_HOST"): warnings.append("SMTP_HOST is empty: no e-mail is sent (invite links must be passed on by hand; password reset does not work)")
    return errors, warnings


def check_app():
    """The application's own start-up refusals, reported once instead of by every worker in a restart loop."""
    try:
        from . import main  # noqa: F401  (importing runs production_checks() and builds the routes)
    except Exception as e:
        return [str(e) if isinstance(e, RuntimeError) else f"the application cannot be loaded: {type(e).__name__}: {e}"], []
    return [], []


def check_files():
    """Upload folder (or bucket), signing key and virus scanner."""
    errors, warnings = [], []
    if env("STORAGE_BACKEND", "local").lower() == "s3":
        try:
            from . import storage
            storage.backend().check()
        except Exception as e: warnings.append(f"the storage bucket cannot be reached ({type(e).__name__}): uploads will fail")
    else:
        folder = pathlib.Path(env("UPLOAD_DIR", "uploads"))
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".preflight-"): pass
        except OSError as e: errors.append(f"the upload folder {folder} is not writable ({type(e).__name__}): it must belong to the app user (uid {os.getuid()})")
    from . import pki, scan
    if pki.configured():
        st = pki.status()
        if not st.get("ok"):
            errors.append(f"signing is configured but the key or certificate cannot be loaded ({st.get('error', 'unknown')}). "
                          f"The files in ./secrets must be readable by the app user: sudo chown {os.getuid()} secrets/*.pem && sudo chmod 400 secrets/*.pem")
        elif st["days_left"] < 30: warnings.append(f"the signing certificate expires in {st['days_left']} days")
    else: warnings.append("no signing key is configured: certificate PDFs are unsigned")
    if scan.engine() == "clamav" and not scan.ping(): warnings.append("the virus scanner does not answer yet (ClamAV needs a few minutes on first start); uploads are refused until it does")
    return errors, warnings


def head_revision():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    cfg = Config(); cfg.set_main_option("script_location", str(ROOT / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


TABLES = "from pg_class c join pg_namespace n on n.oid = c.relnamespace where n.nspname = 'public' and c.relkind in ('r', 'p')"


def check_database(url, wait=60):
    """(errors, warnings) from the database the application will use."""
    from sqlalchemy import create_engine, text
    from .models import normalise_url
    errors, warnings = [], []
    engine = create_engine(normalise_url(url))
    deadline = time.monotonic() + wait
    while True:
        try: cx = engine.connect(); break
        except Exception as e:
            if time.monotonic() >= deadline: return [f"cannot connect to the database: {type(e).__name__}: {str(getattr(e, 'orig', e)).strip().splitlines()[0]}"], []
            time.sleep(2)
    try:
        if cx.dialect.name != "postgresql": return ["DATABASE_URL must point to PostgreSQL"], []
        q = lambda sql: cx.execute(text(sql)).fetchall()
        role, superuser, bypass = q("select current_user, rolsuper, rolbypassrls from pg_roles where rolname = current_user")[0]
        if superuser or bypass: errors.append(f"the application connects as '{role}', a superuser or BYPASSRLS role: row-level security would not apply. Use the restricted gb_app role")
        owned = q(f"select count(*) {TABLES} and pg_has_role(current_user, c.relowner, 'MEMBER')")[0][0]
        if owned and not (superuser or bypass): errors.append(f"the application role '{role}' owns (or can become the owner of) {owned} tables and could switch their protection off. Use the restricted gb_app role")
        if not q("select to_regclass('public.alembic_version')")[0][0]: return errors + ["the database has no schema: run 'alembic upgrade head' as the owner (the 'migrate' service does this)"], warnings
        if not q("select has_table_privilege('public.alembic_version', 'SELECT')")[0][0]:
            return errors + [f"the application role '{role}' has no access to the tables: apply the grants in scripts/db_roles.sql"], warnings
        have, want = (q("select version_num from alembic_version") or [(None,)])[0][0], head_revision()
        if have != want: errors.append(f"the database schema is at revision {have}, this code needs {want}: run 'alembic upgrade head' (or deploy the matching code)")
        unprotected = [r[0] for r in q(f"select c.relname {TABLES} and not c.relrowsecurity and c.relname <> 'alembic_version' order by 1")]
        if unprotected: errors.append(f"row-level security is off on {len(unprotected)} table(s): {', '.join(unprotected[:5])}")
        unusable = [r[0] for r in q(f"select c.relname {TABLES} and c.relname <> 'alembic_version' and not (has_table_privilege(c.oid, 'SELECT') and has_table_privilege(c.oid, 'INSERT')) order by 1")]
        if unusable: errors.append(f"the application role cannot read and write {len(unusable)} table(s), for example {unusable[0]}: apply the grants in scripts/db_roles.sql")
        if q("select count(*) from pg_trigger where tgname in ('audit_immutable', 'audit_no_truncate') and not tgisinternal")[0][0] < 2: errors.append("the audit log's append-only triggers are missing")
        q("select set_config('app.role', 'system', true)")
        users = q("select count(*) from users")[0][0] if not unprotected else None
        if users == 0 and not env("BOOTSTRAP_TOKEN"): warnings.append("there is no user yet and BOOTSTRAP_TOKEN is empty: the first administrator cannot be created")
        if users and env("BOOTSTRAP_TOKEN"): warnings.append("the first administrator exists: remove BOOTSTRAP_TOKEN from .env")
        limit = int(q("select current_setting('max_connections')")[0][0]); workers = int(env("WEB_CONCURRENCY", "1") or 1)
        if workers * CONNECTIONS_PER_WORKER > limit - 10: warnings.append(f"WEB_CONCURRENCY={workers} can open {workers * CONNECTIONS_PER_WORKER} connections; the database allows {limit}")
    except Exception as e:
        errors.append(f"the database check failed: {type(e).__name__}: {str(getattr(e, 'orig', e)).strip().splitlines()[0]}")
    finally:
        cx.close(); engine.dispose()
    return errors, warnings


def run():
    errors, warnings = check_settings()
    for check in (check_app, check_files):
        e, w = check(); errors += e; warnings += w
        if e and check is check_app: break
    url = env("DATABASE_URL")
    if url and not url.startswith("sqlite"):
        e, w = check_database(url, int(env("PREFLIGHT_DB_WAIT", "60"))); errors += e; warnings += w
    return errors, warnings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if os.environ.get("APP_ENV") != "production" and "--strict" not in argv:
        print("preflight: skipped (APP_ENV is not production)", file=sys.stderr); return 0
    errors, warnings = run()
    for w in warnings: print("preflight: WARNING  " + w, file=sys.stderr)
    for e in errors: print("preflight: ERROR    " + e, file=sys.stderr)
    print(f"preflight: {'REFUSING TO START' if errors else 'ok'} ({len(errors)} error(s), {len(warnings)} warning(s))", file=sys.stderr, flush=True)
    return 1 if errors else 0


if __name__ == "__main__": sys.exit(main())
