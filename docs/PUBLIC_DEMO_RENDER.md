# Limited public demo on Render Free

This separate deployment profile leaves the normal MySQL 8.4 and Windows setup unchanged. It is intentionally ephemeral: Render Free has no persistent disk configured, so a restart or redeploy recreates the SQLite database from the fictional demo fixtures.

## Render setup

Create a Render Blueprint from `render.yaml` and use the service name `shield-phishguard-demo`, which matches the configured `onrender.com` hostname. Set the three Blueprint values marked `sync: false` in Render's environment settings:

- `ENCRYPTION_KEY`: generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
- `DEMO_LOGIN_EMAIL`: the public demo manager's login email.
- `DEMO_LOGIN_PASSWORD`: a unique password of at least 12 characters; share it only through the intended demo channel.

Render generates `DJANGO_SECRET_KEY`. Keep all secrets in Render's environment settings, not in this repository. For a different Render hostname, update `APP_BASE_URL`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` together.

The build collects static assets with WhiteNoise. Each start migrates the ephemeral SQLite database, idempotently seeds the fictional organizations, campaigns, lessons, and historical report fixture, then starts one Gunicorn worker with two request threads. The background worker is never started and explicitly refuses to run in public demo mode. Email uses Django's dummy backend and cannot reach an SMTP server.

All public-demo accounts can sign in and sign out. The middleware rejects every other `POST`, `PUT`, `PATCH`, and `DELETE` request with HTTP 405, so this is a view-only demonstration rather than an interactive product trial. Do not put real personal, organizational, or confidential data in it. The free instance may sleep, restart, or lose all demo-session data at any time.

## Local verification

Use the Render environment values locally only in a disposable shell, set `PUBLIC_DEMO_MODE=true`, `APP_ENV=production`, `DEBUG=false`, and an HTTPS `APP_BASE_URL`, then run:

```powershell
python manage.py migrate --noinput
python manage.py seed_public_demo
python manage.py check --deploy
python manage.py collectstatic --noinput
python manage.py runserver
```

No deployment is implied by these instructions. Verify the configured Render hostname, secrets, Blueprint build, health check, and demo login in the Render dashboard before sharing access.