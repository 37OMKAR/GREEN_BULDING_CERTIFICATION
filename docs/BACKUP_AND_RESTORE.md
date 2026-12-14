# Backup and restore

**Status: the mechanism was demonstrated once on a small PostgreSQL test database in a development sandbox. It has NOT been run on a production host, on real data, or on a schedule.**

## What was demonstrated (2026-12-14)

`scripts/backup_restore_check.sh <database>` takes a custom-format `pg_dump`, restores it into a scratch database, then compares every table's row count, the number of tables with row-level security and the number of policies, and prints the Alembic revision.

Run on the test database after a full test run (87 tables, 15 non-empty, about 0.5 MB):

- dump 0.18 s, restore 0.91 s; row counts identical in all 87 tables; 86 tables with RLS and 314 policies in both copies; restored revision 0047.
- Separately checked on the restored copy: `alembic check` reported no differences; the restricted application role `gb_app` kept its privileges and, with no request context, saw 0 users (row-level security still applies).
- These timings say nothing about production: the data was tiny. Measure the real recovery time (RTO) and data-loss window (RPO) on the target host with real volumes.

## Still to do on the target host

- A scheduled `pg_dump` (or continuous archiving) with encryption, retained off-host; keep several generations.
- Backup of uploaded files: the S3-compatible bucket (enable versioning) or the `UPLOAD_DIR` volume. Evidence files are content-addressed, so a restored database needs the matching files.
- Back up secrets separately and securely: `APP_SECRET`, `MFA_ENC_KEY` (without them stored TOTP secrets and SSO client secrets cannot be decrypted) and the signing key and certificate.
- A restore rehearsal into an isolated environment on a schedule, with the result recorded.
- Roles are not part of a database dump: recreate `gb_app` (see `scripts/db_roles.sql`) before restoring.
