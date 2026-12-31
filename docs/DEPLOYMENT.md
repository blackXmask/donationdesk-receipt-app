# Deployment Guide — DonationDesk

This guide describes a single-server production deployment on Ubuntu/Debian
using **Gunicorn + Nginx + systemd**, with HTTPS, backups and a safe upgrade
procedure. The same steps work on any Linux VPS (AWS Lightsail/EC2, DigitalOcean,
Hetzner, Linode, Contabo, etc.). A 1 GB RAM / 1 vCPU instance is sufficient for
typical trust workloads.

---

## 1. Server preparation

```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y python3 python3-venv python3-pip rsync \
  libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
  shared-mime-info fonts-dejavu-core nginx
```

Optional for PDF inspection/diagnostics: `poppler-utils` (`pdfinfo`, `pdftoppm`).

Create a dedicated system user (no login shell) and directories:

```bash
sudo useradd --system --create-home --home-dir /opt/donationdesk --shell /usr/sbin/nologin donationdesk
sudo mkdir -p /opt/donationdesk/app
sudo chown -R donationdesk:donationdesk /opt/donationdesk
```

Copy the project files to `/opt/donationdesk/app` (for example with `rsync`
from your workstation, excluding local runtime data):

```bash
rsync -av --exclude instance --exclude .venv --exclude __pycache__ \
  donation-receipt-app/ donationdesk@SERVER_IP:/opt/donationdesk/app/
```

Then on the server:

```bash
sudo chown -R donationdesk:donationdesk /opt/donationdesk/app
sudo -u donationdesk bash -c '
  cd /opt/donationdesk/app
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
'
```

`requirements.txt` installs Gunicorn on Linux.

---

## 2. Environment file and first start

Create `/opt/donationdesk/app/.env` (read by systemd, **not** by the app
automatically; do not commit it):

```ini
SECRET_KEY=REPLACE_WITH_LONG_RANDOM_VALUE
SESSION_COOKIE_SECURE=1
ADMIN_USERNAME=admin
ADMIN_PASSWORD=REPLACE_WITH_STRONG_FIRST_PASSWORD
```

Generate a secret key with `python3 -c "import secrets; print(secrets.token_hex(32))"`.
`ADMIN_USERNAME` and `ADMIN_PASSWORD` are used only when the database has no
users. If you leave them unset, the default `admin` / `Admin@12345` is created
and you must change it after first login. After the first login you may remove
`ADMIN_PASSWORD` from the file.

Permissions:

```bash
sudo chown donationdesk:donationdesk /opt/donationdesk/app/.env
sudo chmod 600 /opt/donationdesk/app/.env
```

The app keeps runtime data in `/opt/donationdesk/app/instance/`:

```
instance/
├── receipts.db     # SQLite database (WAL files appear beside it while running)
├── secret.key      # auto-generated session secret if SECRET_KEY is not set
├── receipts/       # stored PDFs named by receipt number
├── logos/          # uploaded logos
├── avatars/        # uploaded profile photos
└── backups/        # backup ZIPs
```

Back up the whole `instance/` directory or, preferably, use the app's backup
feature (described below). Make sure the `donationdesk` user owns `instance/`.

---

## 3. Gunicorn with systemd

Create `/etc/systemd/system/donationdesk.service`:

```ini
[Unit]
Description=DonationDesk - Automated Donation Receipt Generation
After=network.target

[Service]
Type=simple
User=donationdesk
Group=donationdesk
WorkingDirectory=/opt/donationdesk/app
EnvironmentFile=/opt/donationdesk/app/.env
ExecStart=/opt/donationdesk/app/.venv/bin/gunicorn \
  --workers 2 \
  --bind 127.0.0.1:8000 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile - \
  'app:create_app()'
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/opt/donationdesk/app/instance

[Install]
WantedBy=multi-user.target
```

Notes:

* `--workers 2` is a sensible default. Receipt numbering is safe across
  multiple workers because SQLite serialises writers with `BEGIN IMMEDIATE`.
  PDF rendering is CPU-bound; increase workers only with more CPU/RAM.
* `--timeout 120` allows large Excel exports or backup creation/restore.
* `ProtectSystem=full` makes `/usr`, `/boot` and `/etc` read-only; the app only
  writes under `instance/`, which is allowed by `ReadWritePaths`. If your
  distribution's systemd version rejects a directive, remove that line.
* The upload limit is 128 MB in the app (`MAX_CONTENT_LENGTH`).

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now donationdesk
sudo systemctl status donationdesk --no-pager
journalctl -u donationdesk -f     # live logs
curl -I http://127.0.0.1:8000/login   # should return 200
```

---

## 4. Nginx reverse proxy

Create `/etc/nginx/sites-available/donationdesk`:

```nginx
server {
    listen 80;
    server_name receipts.example.org;

    client_max_body_size 128M;

    access_log /var/log/nginx/donationdesk.access.log;
    error_log  /var/log/nginx/donationdesk.error.log;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
    }
}
```

Enable it and reload Nginx:

```bash
sudo ln -s /etc/nginx/sites-available/donationdesk /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

### HTTPS (recommended)

Use Certbot:

```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d receipts.example.org
```

Certbot updates the Nginx config and schedules certificate renewal. Keep
`SESSION_COOKIE_SECURE=1` in `.env` so cookies are HTTPS-only. If you terminate
TLS at a cloud load balancer instead, keep that setting and forward
`X-Forwarded-Proto https`.

### Firewall

Allow SSH, HTTP and HTTPS only; Gunicorn listens on localhost and is not exposed:

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

---

## 5. Backups

### From the app (recommended)

Administrators can create and download a backup from **Backup & Restore**.
Backups are stored in `instance/backups/` as
`backup-YYYYMMDD-HHMMSS-manual.zip`. Download them off-server regularly.

### Scheduled command-line backups

The app exposes `flask --app app backup`, which prints the path of the created
ZIP. Example cron entry running nightly at 02:15 as the `donationdesk` user:

```cron
15 2 * * * cd /opt/donationdesk/app && .venv/bin/flask --app app backup >> /var/log/donationdesk-backup.log 2>&1
```

Add the cron entry with `sudo crontab -u donationdesk -e`.

Then copy backups off the server, for example with `rclone`, `rsync`, or an
object-storage CLI, and prune old files. Example retention: keep 30 daily and
12 monthly copies. A simple approach is to sync `instance/backups/` to remote
storage and delete local files older than 30 days:

```bash
# Example only; adjust remote and paths before use.
0 3 * * * rsync -a /opt/donationdesk/app/instance/backups/ backup@backup-host:/srv/donationdesk/ && find /opt/donationdesk/app/instance/backups -name 'backup-*.zip' -mtime +30 -delete
```

Test a restore at least once (see next section). A backup that has never been
restored is only a hope.

### Manual snapshot of the whole instance

Before upgrades you can also stop the service and copy `instance/`:

```bash
sudo systemctl stop donationdesk
sudo tar -czf /root/donationdesk-instance-$(date +%F).tar.gz -C /opt/donationdesk/app instance
sudo systemctl start donationdesk
```

This is a full disaster-recovery snapshot including `.env`-independent data,
backups and secret key. Store it securely — it contains donor personal data and
password hashes.

---

## 6. Restoring a backup

### Web UI

Sign in as an administrator, open **Backup & Restore**, upload the ZIP and
confirm. The app validates the archive, creates an automatic pre-restore
backup (`backup-…-pre-restore.zip`), replaces the database/PDFs/logos/avatars and signs
everyone out. Then sign in again and verify a few receipts and the dashboard
totals.

### Command line

```bash
cd /opt/donationdesk/app
sudo -u donationdesk .venv/bin/flask --app app restore-backup /path/to/backup-YYYYMMDD-HHMMSS-manual.zip
sudo systemctl restart donationdesk
```

The CLI also creates a pre-restore backup first and validates the archive
before replacing anything. Restart the service so worker processes reopen the
restored database.

### Disaster recovery on a new server

1. Install the app and dependencies as in sections 1–3.
2. Stop the service.
3. Place the backup ZIP on the server.
4. Run `restore-backup` or use the web UI after starting.
5. If you had a custom `SECRET_KEY` in `.env`, restore the same value (or leave
   it unset and keep `instance/secret.key` from the snapshot). Changing it
   simply invalidates existing sessions.
6. Start the service, sign in and verify receipts, settings and dashboard
   totals.

---

## 7. Upgrades

1. Create a backup and download it (or take a full snapshot as in section 5).
2. Copy the new code over `/opt/donationdesk/app` **without** deleting
   `instance/` or `.env`.
3. Activate the virtualenv, install any new requirements and run the tests:

   ```bash
   sudo -u donationdesk bash -c '
     cd /opt/donationdesk/app
     .venv/bin/pip install -r requirements.txt
     .venv/bin/python -m pytest -q
   '
   ```

   Note: tests use temporary instance folders and do not touch production data.
4. Restart the service:

   ```bash
   sudo systemctl restart donationdesk
   sudo systemctl status donationdesk --no-pager
   ```

5. Sign in, create or inspect a receipt, generate a PDF and check the log
   (`journalctl -u donationdesk -n 100 --no-pager`).

Database schema changes in future versions should be additive migrations; for
this version the tables are created automatically if missing.

---

## 8. Security checklist

* [ ] Changed the default admin password (and removed `ADMIN_PASSWORD` from
      `.env` after first start).
* [ ] `SECRET_KEY` is a long random value; `.env` is `chmod 600`.
* [ ] HTTPS enabled; `SESSION_COOKIE_SECURE=1`.
* [ ] Gunicorn binds to `127.0.0.1` only; firewall allows only SSH/HTTP/HTTPS.
* [ ] Each staff member has their own account; staff use the `staff` role.
* [ ] OS security updates enabled (`unattended-upgrades`).
* [ ] Backups run daily, copied off-server and restore tested.
* [ ] SSH uses key-based login; root/password login disabled.
* [ ] Database and backups treated as confidential (they contain donor PAN,
      mobile, email and address).
* [ ] Nginx `server_tokens off;` and TLS certificate auto-renewal verified
      (`sudo certbot renew --dry-run`).

The app sends these security headers on every response: Content-Security-Policy,
X-Content-Type-Options, X-Frame-Options, Referrer-Policy and
Permissions-Policy. CSRF tokens are required on every POST form.

---

## 9. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `OSError: cannot load library 'libpango-1.0-0'` or similar on start | WeasyPrint native libraries missing. Install the packages from section 1. Check with `.venv/bin/python -c "import weasyprint; print(weasyprint.__version__)"` |
| PDF generation fails, receipt still saved | Check `journalctl -u donationdesk` for WeasyPrint errors; ensure `instance/receipts/` is writable by `donationdesk`; click **Regenerate PDF** after fixing |
| `502 Bad Gateway` from Nginx | Gunicorn not running or wrong port; check `systemctl status donationdesk` and `journalctl -u donationdesk` |
| `413 Request Entity Too Large` | Nginx `client_max_body_size` too small for the restore ZIP; raise it (the app allows up to 128 MB) |
| Upload/restore ZIP rejected | Only ZIPs created by this app are accepted; archive must contain a valid `receipts.db`, no unsafe paths, no symlinks, and stay under 2 GB uncompressed / 50,000 files |
| `database is locked` | Should be rare due to the 30-second busy timeout. Check for long-running external processes holding the SQLite file, or run restore during a quiet period |
| Login says "Too many failed attempts" | Wait 5 minutes, or restart the service to clear in-memory throttle records |
| Old receipt shows old logo/colours | Stored PDFs are historical. Use **Regenerate PDF** on that receipt or rely on the print view |
| Period after `.` shows wrong time | The app uses the server's local timezone; set the OS timezone (`sudo timedatectl set-timezone Asia/Kolkata`) and restart |

---

## 10. Optional: running without a domain

For internal LAN use, skip Certbot and set `SESSION_COOKIE_SECURE=0` (plain
HTTP). Bind Nginx to the LAN interface or use an SSH tunnel. Do not expose the
app over plain HTTP on the public internet because credentials and donor data
would travel unencrypted.
