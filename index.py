import os
os.environ.setdefault("VERCEL", "1")
os.environ.setdefault("INSTANCE_PATH", "/tmp/donationdesk-instance")

from app import app, application  # noqa: F401
