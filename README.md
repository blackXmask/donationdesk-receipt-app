# DonationDesk — Automated Donation Receipt Generation

A self-hosted web application for charitable trusts and non-profits to issue
80G donation receipts with unique, gap-free receipt numbers, manage donor
records, export registers to Excel and back up all data from one place.

Built with **Python / Flask**, **SQLite**, **WeasyPrint** (HTML/CSS → PDF) and
**openpyxl**. The interface is fully server-rendered and works on desktop,
tablet and mobile browsers.

---

## What is included

| Requirement | Implementation |
|---|---|
| Donor fields | Donor name, donation amount, donation date, address, PAN, mobile, email, received-in mode, nature of donation, optional transaction reference |
| Receipt number | `AB-DN-0001` style: payment-mode code + category code + a global serial that never restarts or repeats |
| Concurrency safety | `BEGIN IMMEDIATE` write lock in SQLite; each receipt takes the next serial and inserts atomically. Verified by a 16-thread test |
| PDF receipt | A4 single-page PDF generated automatically on save, stored under `instance/receipts/`. Includes organisation logo/name/address, receipt number and date, donor details, amount in figures and Indian-system words, mode, category, 80G declaration/approval, authorised signatory block and footer |
| Download / print / reprint | Download PDF (attachment), open PDF in browser, reprint via browser print view, or regenerate a PDF with current organisation settings |
| Dashboard | All-time, this-month and today's totals, totals by payment mode and by donation category, 6-month chart, recent receipts and recent activity |
| Search, filter, export | Search by receipt no., donor name, PAN, mobile, email or transaction reference; filter by mode, category and date range; sort and paginate; export the filtered results to a styled Excel workbook with a Summary sheet |
| Secure login | Hashed passwords, server-side sessions, login throttling, CSRF protection on every POST, security headers (CSP, X-Frame-Options, etc.), `admin` and `staff` roles |
| Account & profile | Personal profile page with profile photo (DP) upload, display-name editing, clickable account drawer from the sidebar/top bar and quick links to password, settings and backup |
| Modern interface | Collapsible navigation groups, sticky glass top bar, animated page/card entrances, count-up dashboard stats, growing chart bars, mobile slide-out sidebar, accessible drawer with focus trap, toast notifications, loading buttons and `prefers-reduced-motion` support |
| Admin settings | Organisation details, 80G details, logo upload, signatory, receipt title, declaration and footer text, primary/accent colours, Classic or Modern template |
| Scalability | Payment modes and donation categories are database-driven and can be added, renamed, reordered or deactivated in the UI. Existing receipts keep a snapshot of the codes and names used when they were issued |
| Backup & recovery | One-click ZIP backup (consistent DB snapshot + stored PDFs + logos + profile photos + manifest), validated restore, automatic pre-restore safety backup, CLI commands |
| Docs & tests | This README, [deployment guide](docs/DEPLOYMENT.md), [user guide](docs/USER_GUIDE.md) and 48 automated tests |

Sample outputs are in [`sample_output/`](sample_output/): four receipt PDFs
(`AB-DN-0001`, `IB-DN-0002`, `CH-CP-0003`, `AB-CP-0004`) and an Excel export
generated from the demo data.

---

## Project structure

```
donation-receipt-app/
├── app.py                 # Flask app factory, routes, auth, CSRF, error pages, CLI
├── db.py                  # SQLite schema, seed data, helpers
├── receipts.py            # Validation, money/words, atomic numbering, PDF rendering
├── exports.py             # Excel register + summary workbook
├── backup.py              # Backup ZIP creation, validation, restore
├── templates/             # Jinja2 templates (UI + receipt/print template)
├── static/                # Stylesheets, UI interactions JS and default SVG emblem
├── tests/                 # pytest suite (unit, HTTP, concurrency, backup/restore)
├── sample_output/         # Sample PDF receipts and Excel export
├── docs/
│   ├── DEPLOYMENT.md      # Production deployment, HTTPS, backups, upgrades
│   └── USER_GUIDE.md      # Day-to-day usage for staff and administrators
├── seed_demo.py           # Optional: load 8 demo receipts on a fresh instance
├── run.sh                 # Local start script
├── requirements.txt
├── PROPOSAL.md            # Draft Freelancer proposal answers
└── instance/              # Created at runtime (database, PDFs, logos, avatars, backups)
```

`instance/` is runtime data and is excluded from version control. A freshly
seeded copy is left in the folder so the app can be started immediately; delete
`instance/` to begin with an empty database.

---

## Quick start

**Requirements:** Python 3.10+ (developed and tested on Python 3.14), pip, and
the native libraries required by WeasyPrint (Pango, Cairo, GDK-Pixbuf).
On Debian/Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip \
  libpango-1.0-0 libpangoft2-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 \
  shared-mime-info fonts-dejavu-core
```

Install and run:

```bash
cd donation-receipt-app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
./run.sh
```

Open <http://127.0.0.1:5000> and sign in:

| Username | Password |
|---|---|
| `admin` | `Admin@12345` |

> **Change the admin password immediately after first login** (open the
> **Administrator** account chip at the bottom of the sidebar → *Change password*). The dashboard shows a reminder until you do. To avoid
> ever using the default, set `ADMIN_PASSWORD` before the very first start (see
> below) or create the first user with `flask --app app create-user`.

### Start with a clean database or demo data

```bash
# Stop the app first if it is running.
rm -rf instance          # deletes ALL local data in this folder
./run.sh                 # starts empty; default admin is recreated

# OR load 8 demo receipts, copy PDFs + Excel to sample_output/, create a backup:
python seed_demo.py
```

`seed_demo.py` only runs when the receipt table is empty. It signs in as the
default admin, so use it for demos/evaluation, not for a live database.

---

## Configuration

Environment variables (all optional):

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | auto-generated and stored in `instance/secret.key` | Signs session cookies. Set a long random value in production or keep `instance/secret.key` private |
| `SESSION_COOKIE_SECURE` | `0` | Set to `1` when served over HTTPS so session cookies are sent only over TLS |
| `ADMIN_USERNAME` | `admin` | Username used only when the database has no users yet |
| `ADMIN_PASSWORD` | `Admin@12345` | Password used only when the database has no users yet. Changing this later does not reset an existing admin password |
| `HOST` | `127.0.0.1` | Bind address for `python app.py` / `run.sh` |
| `PORT` | `5000` | Port for `python app.py` / `run.sh` |
| `FLASK_DEBUG` | `0` | Development only; never enable in production |

Example:

```bash
PORT=8080 ./run.sh
```

---

## Receipt numbering

Format: **`<mode-code>-<category-code>-<serial>`**, for example
`AB-DN-0001` (Axis Bank, General Donation, serial 1).

| Part | Default values | Notes |
|---|---|---|
| Mode code | `AB` Axis Bank, `IB` IDFC Bank, `CH` Cash | Editable/addable in *Modes & Categories* |
| Category code | `DN` General Donation, `CP` Corpus Donation | Editable/addable in *Modes & Categories* |
| Serial | `0001`, `0002`, … | One **global** sequence shared by all modes and categories; zero-padded to 4 digits and naturally grows to 5 digits after `9999` |

How uniqueness is guaranteed:

1. On submit, the server validates every field first; invalid submissions never
   consume a number.
2. `create_receipt()` opens `BEGIN IMMEDIATE`, which takes SQLite's write lock
   before reading `counters.last_serial`.
3. It computes `serial = last_serial + 1`, inserts the receipt and updates the
   counter inside the same transaction, then commits. Any failure rolls back
   both the insert and the counter.
4. `receipts.receipt_no` and `receipts.serial` both have `UNIQUE` constraints as
   a second line of defence.

There is no delete or void feature, so numbers are never reused. Restoring an
older backup restores the counter to the moment of that backup; any receipts
created after that backup are replaced by the restore (as expected).

Codes and names are stored on each receipt at creation time, so adding,
renaming or deactivating a mode/category later does not alter existing
receipts.

---

## Backups and recovery

* **Web UI** — *Backup & Restore* (admin): create a backup, download it, view
  stored backups, and restore from an uploaded ZIP.
* **CLI**:

  ```bash
  flask --app app backup
  flask --app app restore-backup /path/to/backup-YYYYMMDD-HHMMSS-manual.zip
  flask --app app create-user
  ```

A backup ZIP contains:

```
receipts.db          # consistent snapshot via SQLite Online Backup API (includes WAL changes)
manifest.json        # app name, format version, timestamp, label
receipts/*.pdf       # stored receipt PDFs
logos/*              # uploaded logo files
avatars/*            # uploaded profile photos
```

Restore validation rejects non-ZIP files, archives with absolute paths, `..`
traversal or symlinks, archives over 50,000 files or 2 GB uncompressed, missing
`receipts.db`, failed `PRAGMA integrity_check`, and databases missing required
tables. Before replacing anything, the app automatically creates a
`backup-…-pre-restore.zip` safety backup. After a restore all sessions are
cleared and users must sign in again. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
for scheduled backups.

---

## Testing

```bash
python3 -m pytest -q
```

The suite covers: Indian money formatting and words, amount parsing, login and
CSRF enforcement, numbering across modes/categories, validation without
serial consumption, PDF generation/download/print/regeneration, search,
filters, Excel export, staff vs admin permissions, login throttling, adding
modes/categories and continued numbering, organisation/logo/template settings,
backup download and restore, malicious archive rejection, and concurrent
receipt creation from 16 threads.

---

## Production deployment

Run behind Gunicorn and Nginx with HTTPS. Minimal steps:

```bash
pip install -r requirements.txt
# Set SECRET_KEY and SESSION_COOKIE_SECURE=1, then:
gunicorn -w 2 -b 127.0.0.1:8000 'app:create_app()'
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for a complete Ubuntu/Debian
walkthrough with a systemd service, Nginx reverse proxy, TLS, firewall,
scheduled backups, restore drill and upgrade procedure. Docker is not required.

---

## Ownership and third-party components

On delivery and full payment, the client receives the complete source code of
this application (`app.py`, `db.py`, `receipts.py`, `exports.py`, `backup.py`,
`templates/`, `static/`, `tests/`, scripts and documentation) with the right to
use, modify, deploy and maintain it without ongoing licence fees. Third-party
packages remain under their respective open-source licences: Flask (BSD-3),
WeasyPrint (BSD-3), openpyxl (MIT), Pillow (MIT-CMU), Gunicorn (MIT) and
pytest (MIT). The DejaVu fonts used for PDF rendering are under the DejaVu
Fonts licence. There are no paid or proprietary dependencies.

---

## Notes and limitations

* **Reference design:** No reference receipt image was available while
  building this package. The included receipt layout (Classic and Modern
  styles) was designed from the brief and can be adjusted to a client-supplied
  sample; most visual details are editable from *Organisation & Template*
  without code changes.
* **Single organisation:** The app manages one trust/organisation per
  installation. Run separate instances (separate folders/ports) for separate
  entities.
* **Stored PDFs vs. print view:** A PDF is generated when the receipt is saved
  and stored. If organisation details, logo, colours or template are changed
  later, use **Regenerate PDF** on a receipt to rebuild its stored PDF with the
  new settings; the browser print view always renders with current settings.
* **No email/WhatsApp delivery:** Receipts are downloaded or printed from the
  app; automated sending can be added as an extension.
* **Database scale:** SQLite in WAL mode with a single global lock is
  appropriate for a trust's typical volume (thousands of receipts per year).
  For multi-tenant or very high write concurrency, migrate the data layer to
  PostgreSQL — the SQL is mostly standard.
* **Browser support:** Current Chrome, Edge, Firefox and Safari. The PDF is
  produced server-side, so printing does not depend on browser CSS support.
