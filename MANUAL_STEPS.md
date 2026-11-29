# Local setup for pooka

## First run

1. Copy `backend/.env.example` to `backend/.env` if it does not exist.
2. Set `SECRET_KEY` and `API_KEY` to locally generated values. Generate each with
   `openssl rand -hex 32`.
3. Run `make db-upgrade` to initialize the SQLite file. Run `make create-admin`
   to create the local sign-in account.
4. Start the backend and UI using the [local operation guide](docs/deploy.md).

## Optional model configuration

`make run-demo` uses a scripted model. Chat uses the Claude Code or Codex CLI
signed in on this computer and needs no provider key
([chat runtime](ENV_VARS.md#llm--ai)). Optional document inference uses the
`DOCUMENT_*` settings in
[document proposal runtime](ENV_VARS.md#document-proposal-runtime).

## After updating

Run `make db-upgrade` and verify the [backend readiness endpoint](http://127.0.0.1:8000/api/v1/health/ready)
and login from the [local UI](http://127.0.0.1:3000).
