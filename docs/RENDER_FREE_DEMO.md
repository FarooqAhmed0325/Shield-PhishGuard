# Shield PhishGuard Render Free Demo

This profile is a limited, read-only demonstration. It is isolated behind `PUBLIC_DEMO_MODE=true`; normal deployments continue using the existing MySQL configuration. Render Free has ephemeral storage and may sleep or restart, so SQLite demo data can be lost and is recreated by the startup bootstrap. Do not enter real personal, organizational, or confidential data.

## Render service commands

Use the existing `render.yaml` Blueprint or configure a Render web service with these commands:

**Build command**

```text
pip install -r requirements-production.txt
```

**Start command**

```text
python manage.py migrate --noinput && python manage.py bootstrap_public_demo && python manage.py collectstatic --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120
```

The order matters: migrate the ephemeral SQLite database, idempotently seed the fictional content and manager, collect assets into `STATIC_ROOT`, then start one Gunicorn worker. No worker service or persistent disk is required. Public-demo seeding does not schedule campaigns or create Outbox/email records.

## Environment variables

Set these in Render's environment settings. The Blueprint provides the same values for fixed hostname `shield-phishguard-demo.onrender.com`.

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `PUBLIC_DEMO_MODE` | `true` |
| `DEBUG` | `false` |
| `APP_BASE_URL` | `https://<your-service>.onrender.com` |
| `ALLOWED_HOSTS` | `<your-service>.onrender.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://<your-service>.onrender.com` |
| `DJANGO_SECRET_KEY` | Strong unique secret; use Render's generate-value feature. |
| `ENCRYPTION_KEY` | A valid Fernet key; keep private. Generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. |
| `DEMO_LOGIN_EMAIL` | The dedicated demo manager's email address. |
| `DEMO_LOGIN_PASSWORD` | Unique password, at least 12 characters and not based on the email. |
| `TRUST_PROXY_HEADERS` | `true` |
| `MFA_REQUIRED` | `false` for this limited demo manager. |
| `EXTERNAL_EMAIL_ENABLED` | `false`; public-demo settings force it false regardless of environment input. |

Render provides `PORT` and `RENDER_EXTERNAL_HOSTNAME`. Public-demo settings add the Render hostname to allowed hosts. For a custom domain or changed service name, update `APP_BASE_URL`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` to match. Do not configure production MySQL variables for this service; public demo mode selects its local SQLite database. `PUBLIC_DEMO_SQLITE_PATH` is optional and defaults to `public-demo.sqlite3` in the application directory.

## Demo login and limits

Open `https://<your-service>.onrender.com/login/` and sign in with `DEMO_LOGIN_EMAIL` and `DEMO_LOGIN_PASSWORD`. The manager belongs to the fictional Demo Bank workspace and is not a staff user or superuser. Bootstrap creates the account only if absent; reruns never replace an existing password. To rotate credentials on an ephemeral instance, change the environment values and recreate the instance/database; do not make the instance persistent to retain demo data.

Read-only middleware permits safe GET, HEAD, and OPTIONS requests plus POST to `/login/` and `/logout/`. Every other state-changing request is rejected across the application, including account, organization, employee, campaign, invitation, billing, and report endpoints. Email uses Django's dummy backend, external email is disabled in settings, the worker command refuses public-demo mode, and seeded demo campaigns are not scheduled. `/readyz/` reports ready only when the database responds and all migrations are applied; it does not wait for a worker heartbeat.

This setup guidance does not imply a successful Render deployment. Verify the Blueprint, environment values, build/start logs, `/healthz/`, `/readyz/`, login, and static assets in Render before sharing the demo.
