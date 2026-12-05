# Security

## Reporting a vulnerability

Open a private security advisory on the repository (**Security → Report a vulnerability**). Please include:

- Affected version / commit
- Steps to reproduce
- Impact assessment (data exposure / privilege escalation / DoS / …)

We aim to acknowledge within 48h and ship a fix within 7 days for high-severity issues.

---

## Security model

### Authentication
- **JWT (`HS256`)** signed with `SECRET_KEY`. Access token TTL = `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30 min). Refresh token TTL = `REFRESH_TOKEN_EXPIRE_MINUTES` (default 7 days).
- **Password hashing:** `bcrypt` called directly. Plain passwords never persisted.
- **Stateless JWT** — no DB session table. `/auth/logout` is a no-op; clients drop their tokens.
- **API key** — `settings.API_KEY` is checked by the `ValidAPIKey` dependency through the `X-API-Key` header with `secrets.compare_digest()`. Only `PUT`/`DELETE /runtime/api-keys/{engine}` depend on it. The Electron main process holds the key; app screen requests never carry it.

### Authorization

- **Role-based** via `RoleChecker` dep (`UserRole.USER` / `UserRole.ADMIN`).

### Transport / network

- **Loopback** — the app UI and API listen on the device. The browser origin allowlist comes from `settings.CORS_ORIGINS`.
- **CSP** — frontend sets `frame-ancestors 'none'` by default to prevent click-jacking. See `frontend/next.config.ts` headers block.

### Data

- **Secrets** — read from environment via `pydantic-settings`. Never committed. See `.env.example` + `ENV_VARS.md`.
- **Admin actions are not audit-logged.** User updates, deletes and impersonation under `/admin/users` leave no separate audit record.

### Local runtime

- Use device-specific signing and API keys.
- Keep the SQLite file, uploaded originals and workspaces in the device data directory.
- Treat requests to model providers and websites as separate outbound transfers.

## Known limitations

- **No 2FA / MFA.**
- **No SSO (SAML / OIDC / OAuth providers).** Password login only.
- **No automatic PII redaction** in logs — be careful what you log.
- **No server-side session revocation** — JWTs valid until expiry. Compromised tokens require `SECRET_KEY` rotation, which invalidates all sessions.
