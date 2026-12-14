# Production readiness

**Status: NOT production-ready.** Do not use for official certification. Reasons: framework validation is incomplete (39 of 51 versions under validation (10 validated); see FRAMEWORK_VALIDATION_REPORT.md), the security review is incomplete, the Docker stack has not been built or run in a real environment, backups have not been demonstrated, and external services (SMTP, hosting, signing certificate) are not configured.
What is in place: PostgreSQL with RLS and a restricted application role (tested on a throwaway server), Alembic migrations (0036, round trip and drift check clean), MFA, OIDC, signed certificates with QR verification, ClamAV hook, append-only audit. Deployment steps: `docs/DEPLOY.md`.
