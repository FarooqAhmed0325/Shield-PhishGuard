# Deploy to a Hostinger Linux VPS

Target: a fresh **Ubuntu 24.04 LTS VPS**, Python 3.12, **MySQL 8.4 LTS**, Nginx, Gunicorn and systemd. This is a deployment recipe, not a claim that a Hostinger account has been provisioned. The application/database/SMTP capture were exercised on Linux; real DNS, certificates, provider SMTP and Ubuntu services must be verified on your VPS.

Use a VPS where you have SSH/sudo access. If using Hostinger's preinstalled OpenLiteSpeed template, do not install this Nginx configuration over a running web stack without adapting the ports and service ownership. A clean Ubuntu image is the intended target. Hostinger documents its Django VPS offering at https://www.hostinger.com/vps/django-hosting.

## 1. Prepare the host

Set your actual hostname's DNS A/AAAA records to the VPS. Keep an SSH session open while configuring the firewall. In the VPS shell:

```bash
sudo apt update
sudo apt install python3.12-venv python3-dev build-essential pkg-config default-libmysqlclient-dev nginx certbot unzip
sudo adduser --system --group --home /opt/phishguard phishguard
sudo mkdir -p /opt/phishguard/app /opt/phishguard/app/private_media /var/www/certbot
```

Install **Oracle MySQL Community Server 8.4 LTS** using Oracle's Ubuntu APT repository and select the 8.4 LTS series. Follow https://dev.mysql.com/doc/mysql-apt-repo-quick-guide/en/ rather than assuming the distribution's `mysql-server` default is 8.4. Verify `mysql --version` and `SELECT VERSION();`. Configure `bind-address=127.0.0.1`; do not expose port 3306. Set an administrator password/appropriate local administrative authentication.

Upload/extract this project's source into `/opt/phishguard/app` (so that `manage.py` is directly inside it). Omit the Windows `tools/mailpit.exe`, demo credentials, development `.env` and any old database dump. Create a clean production database; do not promote seeded demo data.

```bash
sudo chown -R phishguard:phishguard /opt/phishguard
sudo -u phishguard python3.12 -m venv /opt/phishguard/venv
sudo -u phishguard /opt/phishguard/venv/bin/pip install -r /opt/phishguard/app/requirements-production.txt
```

## 2. Database and secrets

Review `deploy/mysql-provision.sql`, replace its three password placeholders, then execute it in the MySQL administrator client. It creates a separate migration account, restricted runtime DML account and backup account. It never drops an existing database.

Copy `deploy/.env.production.example` to `/opt/phishguard/app/.env`. Configure the real origin, hostname, database and an approved SMTP provider. Generate independent random application and encryption secrets:

```bash
/opt/phishguard/venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(64))'
/opt/phishguard/venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
sudo chown phishguard:phishguard /opt/phishguard/app/.env
sudo chmod 600 /opt/phishguard/app/.env
```

Run migrations using the migration account through temporary protected environment variables or temporarily configured `.env` credentials, then restore the runtime account before starting services. Do not expose passwords in shell history or process arguments. Example using an interactive shell as the application user:

```bash
cd /opt/phishguard/app
# After temporarily selecting the migration account in the private .env:
/opt/phishguard/venv/bin/python manage.py migrate --noinput
# Restore the runtime account in .env before continuing.
/opt/phishguard/venv/bin/python manage.py seed_content
/opt/phishguard/venv/bin/python manage.py createplatformadmin
/opt/phishguard/venv/bin/python manage.py collectstatic --noinput
/opt/phishguard/venv/bin/python manage.py check --deploy
```

`seed_content` installs the original lesson/template catalog only. `seed_demo` is blocked in production. Production also refuses DEBUG, non-HTTPS application origins, absent/placeholder secrets and disabled privileged MFA. Preserve the encryption key: losing it invalidates encrypted TOTP secrets and active simulation links. Do not rotate it casually; recover accounts and expire/reissue links under a maintenance plan.

Nginx needs read-only access to collected public static assets. For example, use `find /opt/phishguard/app/staticfiles -type d -exec chmod 755 {} +` and corresponding `644` permissions on those public files. Keep `.env` and `private_media` private.

## 3. HTTPS and proxy

Before installing the final HTTPS configuration, obtain a certificate with Certbot. If port 80 is unused, temporarily stop Nginx and run `sudo certbot certonly --standalone -d YOUR_REAL_HOSTNAME`; then install the supplied Nginx configuration. Alternatively, use an HTTP-only temporary server with the supplied ACME webroot. Never enable the final certificate paths before they exist.

Replace all `phishguard.example.com` occurrences in `deploy/nginx.conf`, copy it to `/etc/nginx/sites-available/phishguard` and symlink it into `sites-enabled`. Disable the distribution default site if it conflicts. This configuration is loaded inside Nginx's `http` context. Test before reloading:

```bash
sudo nginx -t
sudo systemctl restart nginx
```

Gunicorn binds only `127.0.0.1:8000`. Firewall rules should permit SSH, 80 and 443 only; use your provider's console/SSH port policy before changing rules. Do not expose MySQL, Mailpit or Gunicorn publicly. Nginx overwrites the trusted proxy headers; `TRUST_PROXY_HEADERS=true` is safe only behind that configuration. The production session/CSRF cookies require HTTPS.

The supplied access log omits URLs, query strings, referrers and IP addresses, preserving method/status/timing. Gunicorn request access logging is disabled. Request-sensitive Nginx error logging is disabled in this server block; monitor redacted Django exceptions, service health and HTTP statuses. Do not enable full URL logs on simulation, invite or reset routes. There is no public `media` mapping: tenant logos are served through authenticated Django views.

Arrange certificate renewal using Certbot's timer/webroot plugin appropriate to your initial issuance method. Test `sudo certbot renew --dry-run`; configure a deploy hook to reload Nginx after successful renewal. For certificates issued standalone, use a webroot renewal configuration or controlled stop/start hooks so port 80 does not conflict. Do not rely on an untested renewal path.

## 4. Supervised services and SMTP

```bash
sudo cp /opt/phishguard/app/deploy/phishguard-web.service /etc/systemd/system/
sudo cp /opt/phishguard/app/deploy/phishguard-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now phishguard-web phishguard-worker
sudo systemctl status phishguard-web phishguard-worker
sudo journalctl -u phishguard-web -u phishguard-worker --since '10 minutes ago'
```

Check your VPS SMTP egress policy. Use provider TLS on 587 (STARTTLS) or 465 (implicit TLS) and an approved sender identity. Set SPF, DKIM and DMARC according to that provider; these are sender-domain records, separate from each company's `_phishguard` recipient-domain ownership challenge. Company administrators cannot change SMTP hosts. There is no bounce webhook: accepted means the configured SMTP server accepted the message, not that it reached an inbox.

Create real organizations and contracted plans in the platform portal. Add a DNS challenge for the company domain, verify it, then invite the first company administrator. Record written authorization and recipient scope before a live exercise. Test provider delivery with a small authorized internal staging cohort before a larger campaign.

Run `manage.py check_readiness` as the app user. `/healthz/` is process liveness; `/readyz/` checks DB and worker recency. Monitor failed jobs, unknown outbox states, worker heartbeat, disk capacity, backup age, MySQL connectivity and HTTPS expiry. Schedule `manage.py clearsessions` daily. A single supervised worker is the default; tune workload before adding workers or changing pacing.

## 5. Backup and restoration

Use a dedicated protected MySQL option file, for example `/etc/phishguard/backup.cnf`, readable only by the backup operator:

```ini
[client]
host=127.0.0.1
port=3306
user=phishguard_backup
password=YOUR_BACKUP_PASSWORD
```

Run from the project directory:

```bash
/opt/phishguard/venv/bin/python scripts/backup.py --output /var/backups/phishguard --defaults-file /etc/phishguard/backup.cnf
```

On Windows, provide the actual executable path using `--mysqldump 'C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe'`. Each backup creates an InnoDB consistent SQL snapshot and an archive of private uploads. Pause application writes while taking both if you need cross-database/upload point-in-time consistency. Use your organization's retention period, encrypt backups before off-host transfer and protect keys separately. The script does not upload, encrypt or rotate backups automatically; configure those operations in your backup system.

**Restore drill into an isolated database first:** create a new utf8mb4 schema with a distinct name (for example `phishguard_restore`), provision a restricted account, and load the SQL using the MySQL client:

```bash
mysql --defaults-extra-file=/path/to/private-restore.cnf phishguard_restore < /path/to/backup.sql
```

Restore the paired `private_media` archive into a separate restore directory after inspecting its entries. Configure a separate project copy with the restored database and the matching backed-up encryption key, keep external email disabled and use loopback Mailpit. Run migrations/readiness checks; verify company counts, representative rows, a protected logo download, login/MFA and report/certificate access. Never start a restored worker against live SMTP until queued jobs and token validity have been reviewed. The build verification includes a SQL dump/restore and upload round-trip; repeat the complete drill on your own storage and accounts.

For production recovery, schedule downtime, stop web/worker services, preserve the failed state, restore the verified matching DB/media/secret set, run checks, and start the web service first. Review queued jobs before starting the worker. Do not simply delete a database after a failed upgrade.

## 6. Updates and rollback

Back up before every schema change. Deploy a reviewed release into a separate directory or keep the preceding source/venv. Stop the worker during migration, run migrations with the migration account, collect static assets and check readiness. Run staging acceptance for permissions, invoices, sending and reports before changing production traffic. A code rollback is safe only when compatible with the migrated schema; otherwise use a tested database restore plan. Recheck supported dependency patches before each deployment.

Primary references: https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/ · https://docs.djangoproject.com/en/5.2/ref/databases/#mysql-notes · https://docs.gunicorn.org/en/stable/deploy.html · https://nginx.org/en/docs/http/ngx_http_proxy_module.html · https://mailpit.axllent.org/docs/install/ .
