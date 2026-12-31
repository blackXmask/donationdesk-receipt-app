# Deploy DonationDesk on PythonAnywhere (Free)

This is the recommended **free full-backend** host for DonationDesk because it
provides a persistent filesystem (SQLite DB + receipt PDFs + logos + avatars).

## 1. Create account
- Sign up at https://www.pythonanywhere.com/ (Beginner/free plan).
- Note your username; your app URL will be `https://<username>.pythonanywhere.com`.

## 2. Get the code
Open a **Bash** console on PythonAnywhere:

```bash
git clone https://github.com/blackXmask/donationdesk-receipt-app.git
cd donationdesk-receipt-app
python3.10 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

> If WeasyPrint system packages are missing on your image, PDF download may fail;
> the app still supports **Print / Save as PDF** from the receipt page. Use a
> paid plan/custom image only if you need server-side WeasyPrint rendering.

## 3. Configure the web app
PythonAnywhere Web tab → **Add a new web app**:
- Manual configuration (not the Flask wizard)
- Python 3.10 (or the version matching your venv)

Set:
- **Source code**: `/home/<username>/donationdesk-receipt-app`
- **Working directory**: `/home/<username>/donationdesk-receipt-app`
- **Virtualenv**: `/home/<username>/donationdesk-receipt-app/.venv`

Edit the WSGI config file (Web tab link) and replace its contents with
`deploy/pythonanywhere_wsgi.py` (update `PROJECT_DIR`/username).

## 4. Environment variables (recommended)
In the WSGI file (or your environment), set before first run:

```python
os.environ["SECRET_KEY"] = "a-long-random-secret"
os.environ["ADMIN_PASSWORD"] = "a-strong-admin-password"
os.environ["SESSION_COOKIE_SECURE"] = "1"
```

## 5. First run
- Click **Reload** in the Web tab.
- Open `https://<username>.pythonanywhere.com`.
- Sign in (default admin username: `admin`, password: the one you set; if you did
  not set `ADMIN_PASSWORD` before first start, it defaults to `Admin@12345` — change it immediately).
- Go to **Organisation & Template** and set your real details.

## 6. Backups
Use the app’s **Backup & Restore** page (Admin) to download ZIP backups regularly.
Store backups off the server too.

## 7. Updating
```bash
cd ~/donationdesk-receipt-app
git pull
source .venv/bin/activate
pip install -r requirements.txt
# then Reload from Web tab
```
