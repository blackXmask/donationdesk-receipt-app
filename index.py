import os
os.environ.setdefault("VERCEL", "1")
os.environ.setdefault("INSTANCE_PATH", "/tmp/donationdesk-instance")

try:
    from app import create_app
    app = create_app()
    application = app
except Exception:
    import traceback
    from flask import Flask

    _err = traceback.format_exc()
    app = Flask(__name__)
    application = app

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def _startup_error(path):
        return (
            "<h1>DonationDesk startup error (Vercel demo)</h1>"
            "<pre style='white-space:pre-wrap'>" + _err + "</pre>",
            500,
        )
