# Shield PhishGuard

**A working, self-hosted SaaS for authorized staff phishing exercises and security-awareness training.** DigitalPortalOfficial · DPO-058.

Python 3.14 or 3.12, Django 5.2, MySQL 8.4, HTML/CSS and small vanilla JavaScript files. One deployment serves multiple isolated companies. The browser is the interface to this SaaS; there is no separate frontend server or build step.

## Start here on Windows

Initial installation needs internet. After installation, the local demo works offline.

1. Install **Python 3.14, 64-bit** with the Python launcher (Python 3.14 or 3.12 is also supported) from https://www.python.org/downloads/windows/.
2. Install **MySQL Community Server 8.4 LTS** for Windows from https://dev.mysql.com/downloads/mysql/8.4.html. Start its service and keep the administrator password you choose. Workbench is optional. The application does not run as MySQL root.
3. Extract this ZIP into a normal writable folder, such as `C:\Projects\shield-phishguard`. Open that folder in PowerShell. It contains `manage.py`.
4. Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup_local.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\start_local.ps1
```

The bypass applies only to that process; your global execution policy is unchanged. Alternatively, double-click `setup_local.cmd`, then `start_local.cmd`.

Setup creates `.venv`, installs pinned dependencies, creates a new MySQL database and a separate test database/account, generates private secrets, applies migrations, loads fictional demo companies, and asks you to create your platform-owner account. It refuses to overwrite existing databases/accounts. If a DBA already provisioned both databases and accounts, use `setup_local.ps1 -ExistingDatabase` and enter their credentials.

Mailpit 1.31.2 for Windows AMD64 is included in `tools/`. Its upstream archive was SHA-256 verified. The fetch script can restore it from the official release if omitted. No real mail is sent locally. Mailpit has no forwarding/relay configuration in the supplied launcher.

Open **http://localhost:8000** for PhishGuard and **http://localhost:8025** for captured mail. Leave the launcher open; Ctrl+C stops the processes it started. MySQL remains a separately managed Windows service. Demo account passwords are generated in `.demo-credentials.txt`; open that local file. There is **no default platform-owner password**.

Follow [LOCAL_DEMO.md](LOCAL_DEMO.md) for the complete exercise.

## Included functionality

- Company workspaces, role-based access, platform management, invitations and CSV staff import/export.
- Company branding, typed custom fields, departments, DNS recipient-domain verification and workflow policies.
- Six fictional simulation templates and six complete lessons with quizzes; tenant content, immutable versions and safe previews.
- Campaign authorization, approvals, schedules, pause/resume/cancel, MySQL jobs and per-recipient delivery outcomes.
- Benign simulation pages, separate fetch/action/report metrics, automatic learning assignments and authenticated certificates.
- Suspicious-message review tickets; scoped dashboards, saved report views, CSV and PDF downloads.
- Configurable subscriptions and quotas, setup installments, monthly invoices, manual reconciled payments and reversals.
- TOTP MFA, recovery codes, password recovery, persistent throttles, audit records and retention tools.

Billing is manual: no payment gateway or automatic bank reconciliation. The product teaches and measures awareness; it is not an inbox antivirus or automatic phishing detector. Simulation pages never collect passwords or OTPs.

## Direct commands (PowerShell)

Run these from the folder containing `manage.py`. Use a separate PowerShell window for each long-running process if you do not use the launcher.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py createplatformadmin
.\tools\mailpit.exe --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025 --disable-version-check
# Separate terminal:
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
# Separate terminal:
.\.venv\Scripts\python.exe manage.py runworker
# Another terminal, while services are running:
.\.venv\Scripts\python.exe manage.py check_readiness
.\.venv\Scripts\python.exe manage.py test tests --keepdb
```

`runworker --once` processes one bounded batch; scheduled jobs may remain pending until their start time. Do not run `makemigrations` during installation; migrations are included. Demo seeding is idempotent and blocked outside development/Mailpit mode.

## Linux development

Install Python 3.14 or 3.12, MySQL 8.4, development headers and Mailpit for your architecture. Then:

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/configure.py
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo
.venv/bin/python manage.py createplatformadmin
```

Run Mailpit with the same loopback flags, then run the development server and worker in separate terminals. Do not use the Windows Mailpit binary on Linux.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `py -3.14` not found | Install Python 3.14 64-bit and the Python launcher. Python 3.12 is the fallback. Restart PowerShell. |
| mysqlclient installation fails | Use 64-bit CPython 3.14 or 3.12. Pip should select the wheel matching your Python and architecture. If a wheel is unavailable, use Python 3.12 or follow the driver’s official build prerequisites. If building another Python/architecture, follow the driver's official build prerequisites: https://github.com/PyMySQL/mysqlclient. |
| MySQL access denied | Check the service, host `127.0.0.1`, account and password. Admin credentials are used only during bootstrap. Existing databases require `-ExistingDatabase`. |
| MySQL client not on PATH | The app uses its Python driver. For manual SQL use `& 'C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe' -u root -p` in PowerShell, then SQL at the `mysql>` prompt. |
| Port 8000 is busy | Close the previous PhishGuard terminal or identify the process with `Get-NetTCPConnection -LocalPort 8000`. Keep the required app port 8000. |
| Pending migrations | Run `.\.venv\Scripts\python.exe manage.py migrate`. |
| No captured emails | Start Mailpit and the worker. Confirm the campaign is approved, scheduled, due and within its sending window. Review Platform → System jobs. |
| Mail state is unknown | Inspect the provider/Mailpit record before manually reconciling it in System jobs. It is deliberately not retried automatically. |
| Blank or wrong host in links | Keep `APP_BASE_URL=http://localhost:8000` in local `.env` and restart web/worker processes. |
| Trial expired | DPO opens the company subscription, extends `valid_until` and sets trial/active. Then the company administrator explicitly resumes paused campaigns. |
| Setup was interrupted after schema creation | Existing data is never deleted. Use `-ExistingDatabase` with valid app/test credentials or have the DBA finish provisioning; do not drop a real installation. |

## Deployment and verification

[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) explains a Hostinger Ubuntu VPS deployment with Nginx, Gunicorn, HTTPS and systemd. [docs/SECURITY.md](docs/SECURITY.md) covers operational boundaries. [docs/TEST_REPORT.md](docs/TEST_REPORT.md) records what was actually checked and what remains environment-specific. [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) maps the implementation.

The ZIP contains source and configuration, not your database or secrets. MySQL and Python must be installed separately. Windows and a real Hostinger VPS were not available in the build environment; see the test report for that verification boundary. This release still requires your own staging acceptance and security review before real staff data and live email are enabled.
