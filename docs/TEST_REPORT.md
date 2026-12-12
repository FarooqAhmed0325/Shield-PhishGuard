# Verification report

Build verification date: 26 September 2026. This report distinguishes observed checks from deployment instructions. No zero-defect or production certification claim is made.

## Tested environment

- Linux execution environment; Python 3.12.14 in the Linux test environment. The Windows setup launcher prefers Python 3.14 and falls back to 3.12.
- Django 5.2.17, native mysqlclient 2.3.0.
- **Actual MySQL Community Server 8.4.6**, InnoDB, utf8mb4, strict SQL and ONLY_FULL_GROUP_BY; no SQLite substitution.
- Local Mailpit SMTP 127.0.0.1:1025 and web inbox 127.0.0.1:8025.
- Chromium browser automation through Playwright 1.51.0, desktop 1440px and mobile 390px views.
- A distinct MySQL test user/schema; no unrestricted root runtime connection.

## Observed results

| Check | Result |
| --- | --- |
| Django system checks | Passed |
| `makemigrations --check --dry-run` | Passed; no missing migrations |
| Included automated test suite | **55 tests passed** on actual MySQL (2.236 seconds in the final recorded run) |
| Fresh interactive configuration into new schema/accounts | Passed |
| Fresh migration from an empty MySQL database | Passed |
| Demo seed and repeated seed without credential overwrite | Passed |
| Worker bounded batch and readiness check | Passed; MySQL, migrations, Mailpit and heartbeat available |
| Production `check --deploy` with HTTPS/MFA settings | Passed; settings check only, not a public deployment |
| `collectstatic --noinput` | Passed |
| PowerShell launcher parsing | Both scripts parsed successfully with PowerShell 7.4.6 on Linux; checked-command argument passing also passed |
| Windows CPython 3.14/3.12 AMD64 dependency wheels | All runtime dependencies resolved/downloaded successfully for the tested CPython 3.12 wheel set; the setup launcher selects the matching 3.14 wheels when available |
| Browser campaign-to-training workflow | Passed, no JavaScript page errors |
| CSV/PDF report downloads and certificate | Passed; PDFs rendered and visually inspected |
| MySQL SQL backup/restore | Passed; representative company, membership, content, campaign, participant, assignment, attempt, outbox and invoice counts matched |
| Private upload archive round-trip | Passed; fixture bytes matched |

The browser run covered the landing page, company login, company screens, foreign-company denial, campaign creation/submission/approval/scheduling, worker delivery into Mailpit, simulation interaction, explicit reporting, scoped CSV/PDF downloads, employee lesson/quiz/certificate, employee staff-list denial, suspicious-message submission and platform-owner screens. The mobile dashboard was checked for page overflow. Screenshots are in `docs/screenshots/`.

Issues found and fixed included local HTTP form/referrer interaction with CSRF, development-log token redaction, preservation of numeric zero in CSV, saved report column restoration, original schedule preservation during draft edits, empty custom-field employee edits, and embedded font rendering in PDFs. These are fixes supported by checks, not evidence that every possible defect has been eliminated.

## Reproduce

After local setup, run from the project folder:

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test tests --keepdb --noinput
.\.venv\Scripts\python.exe manage.py check_readiness
```

Optional browser verification modifies only the fictional local demo workspaces and creates a new campaign each run. Keep Mailpit/web services running, then:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts/browser_smoke.py
```

Enter the platform-owner email/password when asked. Keep the generated `.demo-credentials.txt` from seeding. The optional browser runner creates `qa-artifacts/` with local results. Avoid concurrent background worker commands during fault-injection tests; the unit suite isolates its own test database.

## Not executed here

A real Windows 10/11 installation, Windows service permissions/antivirus behavior, Hostinger account deployment, public DNS verification propagation, SMTP provider delivery/reputation/bounce handling, real TLS issuance/renewal, Nginx/systemd on the target VPS and production-scale traffic were not available for end-to-end verification. Follow LOCAL_DEMO.md on Windows and DEPLOYMENT.md in staging. The provided application was tested on Linux with real MySQL and local email capture. No messages were sent to real staff and no payment gateway was contacted.

## Final recorded test output

```text
Ran 55 tests in 2.236s
OK
System check identified no issues (0 silenced).
```

Machine-readable command and browser results are included in `docs/verification/`.
