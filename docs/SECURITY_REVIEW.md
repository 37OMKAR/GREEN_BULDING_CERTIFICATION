# Security review

**Status: partial.** Done in earlier sessions and covered by tests: PostgreSQL RLS with a restricted role, cross-organisation isolation tests, MFA, token handling, rate limits on public forms, upload hashing and malware-scan hook, append-only audit, custom-role enforcement on the server. **Not yet done:** a systematic route-by-route review (IDOR, SSRF, path traversal, CSRF), security-event dashboard completion, dependency audit, penetration testing. No claim of "no critical issues" is made.
