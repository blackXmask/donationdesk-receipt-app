import os

# Vercel serverless runtime: writable storage is only /tmp (ephemeral).
os.environ.setdefault("VERCEL", "1")
os.environ.setdefault("INSTANCE_PATH", "/tmp/donationdesk-instance")

from app import create_app

app = create_app()
