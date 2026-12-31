"""
PythonAnywhere WSGI configuration for DonationDesk.

In the PythonAnywhere Web tab:
- set Source code / working directory to your project folder
- point WSGI config file to this file (or paste its contents)
- set virtualenv to your venv path
- add environment variables as needed (SECRET_KEY, ADMIN_PASSWORD, etc.)
"""
import os
import sys

# UPDATE this to your PythonAnywhere project path, e.g.
# /home/yourusername/donationdesk-receipt-app
PROJECT_DIR = os.path.expanduser("~/donationdesk-receipt-app")
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

# Recommended: set these in the PythonAnywhere WSGI file or Web tab env vars.
os.environ.setdefault("INSTANCE_PATH", os.path.join(PROJECT_DIR, "instance"))
os.environ.setdefault("SESSION_COOKIE_SECURE", "1")
# Set before first run:
# os.environ.setdefault("SECRET_KEY", "change-me")
# os.environ.setdefault("ADMIN_PASSWORD", "a-strong-password")

from app import create_app
application = create_app()
