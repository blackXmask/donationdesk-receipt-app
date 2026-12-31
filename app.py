"""Automated Donation Receipt Generation — Flask application.

Run locally:  python app.py
Production:   gunicorn -w 2 -b 127.0.0.1:8000 'app:create_app()'
"""
from __future__ import annotations

import hmac
import io
import math
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

import click
from flask import (
    Flask, abort, current_app, flash, g, redirect, render_template, request,
    send_file, send_from_directory, session, url_for,
)
from PIL import Image
from werkzeug.security import check_password_hash, generate_password_hash

from backup import (
    BACKUP_NAME_RE, apply_restore, backup_info, create_backup, prepare_restore,
)
from db import (
    DEFAULT_CATEGORIES, DEFAULT_MODES, close_db, connect_db, ensure_schema_at,
    get_db, get_settings, init_db, log_action, now_str,
)
from exports import build_excel
from receipts import (
    CODE_RE, EMAIL_RE, PAN_RE, amount_in_words, build_receipt_context,
    create_receipt, format_date_display, format_indian_rupees,
    generate_receipt_pdf, logo_file_uri, validate_receipt_form,
)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_ADMIN_PASSWORD = "Admin@12345"
MAX_LOGO_BYTES = 2 * 1024 * 1024
PASSWORD_MIN_LEN = 8
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MODE_CODE_RE = re.compile(r"^[A-Z0-9]{1,6}$")

_login_attempts: dict[str, list] = {}
_login_lock = threading.Lock()


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def _load_or_create_secret(instance_path: str) -> str:
    key_path = Path(instance_path) / "secret.key"
    if key_path.is_file():
        value = key_path.read_text(encoding="utf-8").strip()
        if value:
            return value
    value = secrets.token_hex(32)
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(value, encoding="utf-8")
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return value


def create_app(test_config: dict | None = None,
               instance_path: str | None = None) -> Flask:
    if not instance_path and not os.environ.get("INSTANCE_PATH") and os.environ.get("VERCEL"):
        instance_path = os.path.join("/tmp", "donationdesk-instance")
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=instance_path,
    )
    os.makedirs(app.instance_path, exist_ok=True)

    is_vercel = bool(os.environ.get("VERCEL"))
    app.config.from_mapping(
        DATABASE=os.path.join(app.instance_path, "receipts.db"),
        RECEIPTS_DIR=os.path.join(app.instance_path, "receipts"),
        LOGOS_DIR=os.path.join(app.instance_path, "logos"),
        AVATARS_DIR=os.path.join(app.instance_path, "avatars"),
        BACKUP_DIR=os.path.join(app.instance_path, "backups"),
        SECRET_KEY=os.environ.get("SECRET_KEY") or _load_or_create_secret(app.instance_path),
        MAX_CONTENT_LENGTH=128 * 1024 * 1024,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "1" if is_vercel else "0") == "1",
        ADMIN_USERNAME=os.environ.get("ADMIN_USERNAME", "admin"),
        ADMIN_PASSWORD=os.environ.get("ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD),
        JSON_SORT_KEYS=False,
        DEMO_MODE=is_vercel or os.environ.get("DEMO_MODE") == "1",
    )
    if test_config:
        app.config.update(test_config)

    for key in ("RECEIPTS_DIR", "LOGOS_DIR", "AVATARS_DIR", "BACKUP_DIR"):
        os.makedirs(app.config[key], exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(app.config["DATABASE"])), exist_ok=True)

    init_db(app.config["DATABASE"], app.config["ADMIN_USERNAME"],
            app.config["ADMIN_PASSWORD"])
    if app.config["ADMIN_PASSWORD"] == DEFAULT_ADMIN_PASSWORD:
        app.logger.warning(
            "Default admin login is active (%s). Change the password after first login.",
            app.config["ADMIN_USERNAME"],
        )

    app.teardown_appcontext(close_db)
    _register_hooks(app)
    _register_template_helpers(app)
    _register_routes(app)
    _register_cli(app)
    return app


# ---------------------------------------------------------------------------
# Request hooks, decorators and helpers
# ---------------------------------------------------------------------------

def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _attempt_key(username: str) -> str:
    return f"{_client_ip()}|{username.lower()}"


def _is_login_locked(key: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        entry = _login_attempts.get(key)
        if not entry:
            return False
        if entry[2] > now:
            return True
        return False


def _register_failed_login(key: str) -> None:
    now = time.monotonic()
    with _login_lock:
        entry = _login_attempts.get(key)
        if not entry or now - entry[1] > 600:
            _login_attempts[key] = [1, now, 0.0]
            return
        entry[0] += 1
        if entry[0] >= 5:
            entry[2] = now + 300
            entry[0] = 0
            entry[1] = now


def _clear_failed_logins(key: str) -> None:
    with _login_lock:
        _login_attempts.pop(key, None)


def _is_safe_next(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") \
        and not target.startswith("//")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.method == "GET":
                return redirect(url_for("login", next=request.full_path.rstrip("?")))
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _register_hooks(app: Flask) -> None:
    @app.before_request
    def load_user_and_settings():
        g.user = None
        g.settings = get_settings()
        user_id = session.get("user_id")
        if user_id is not None:
            row = get_db().execute(
                "SELECT * FROM users WHERE id = ? AND active = 1", (user_id,)
            ).fetchone()
            if row is not None:
                g.user = row
            else:
                session.clear()

    @app.before_request
    def csrf_protect():
        if request.method == "POST":
            sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token", "")
            expected = session.get("_csrf", "")
            if not sent or not expected or not hmac.compare_digest(sent, expected):
                abort(400, description="Invalid or missing CSRF token. Reload the page and try again.")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; frame-ancestors 'self'",
        )
        if request.path.startswith("/receipts") or request.path.startswith("/settings"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _register_template_helpers(app: Flask) -> None:
    def csrf_token() -> str:
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_urlsafe(32)
        return session["_csrf"]

    @app.context_processor
    def inject_globals():
        return {
            "current_user": g.get("user"),
            "org": g.get("settings") or {},
            "csrf_token": csrf_token,
            "today_iso": date.today().isoformat(),
            "demo_mode": current_app.config.get("DEMO_MODE", False),
        }

    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.filters["inr"] = format_indian_rupees
    app.jinja_env.filters["in_words"] = amount_in_words
    app.jinja_env.filters["date_display"] = format_date_display


# ---------------------------------------------------------------------------
# Receipt querying helpers
# ---------------------------------------------------------------------------

SORT_OPTIONS = {
    "newest": "r.id DESC",
    "oldest": "r.id ASC",
    "date_desc": "r.donation_date DESC, r.id DESC",
    "date_asc": "r.donation_date ASC, r.id ASC",
    "amount_desc": "r.amount_paise DESC, r.id DESC",
    "amount_asc": "r.amount_paise ASC, r.id ASC",
}


def _parse_filters(args) -> dict:
    def iso_or_empty(value: str) -> str:
        value = (value or "").strip()
        try:
            datetime.strptime(value, "%Y-%m-%d")
            return value
        except ValueError:
            return ""

    def int_or_empty(value: str) -> str:
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return ""

    sort = (args.get("sort") or "newest").strip()
    if sort not in SORT_OPTIONS:
        sort = "newest"
    return {
        "q": (args.get("q") or "").strip()[:100],
        "mode": int_or_empty(args.get("mode")),
        "category": int_or_empty(args.get("category")),
        "date_from": iso_or_empty(args.get("date_from")),
        "date_to": iso_or_empty(args.get("date_to")),
        "sort": sort,
    }


def _build_where(filters: dict) -> tuple[str, list]:
    clauses: list[str] = []
    params: list = []
    if filters.get("q"):
        like = f"%{filters['q']}%"
        clauses.append(
            "(r.receipt_no LIKE ? OR r.donor_name LIKE ? OR r.pan LIKE ? "
            "OR r.mobile LIKE ? OR r.email LIKE ? OR r.txn_ref LIKE ?)"
        )
        params.extend([like] * 6)
    if filters.get("mode"):
        clauses.append("r.mode_id = ?")
        params.append(int(filters["mode"]))
    if filters.get("category"):
        clauses.append("r.category_id = ?")
        params.append(int(filters["category"]))
    if filters.get("date_from"):
        clauses.append("r.donation_date >= ?")
        params.append(filters["date_from"])
    if filters.get("date_to"):
        clauses.append("r.donation_date <= ?")
        params.append(filters["date_to"])
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def _filter_summary(filters: dict) -> str:
    parts = []
    if filters.get("q"):
        parts.append(f"search '{filters['q']}'")
    if filters.get("mode"):
        parts.append(f"mode_id={filters['mode']}")
    if filters.get("category"):
        parts.append(f"category_id={filters['category']}")
    if filters.get("date_from") or filters.get("date_to"):
        parts.append(
            f"date {filters.get('date_from') or 'start'} to {filters.get('date_to') or 'today'}"
        )
    return "; ".join(parts)


# ---------------------------------------------------------------------------
# Logo handling
# ---------------------------------------------------------------------------

def _save_image_upload(file_storage, target_dir: str, prefix: str,
                       max_dimension: int, label: str) -> str:
    """Validate, resize and normalise an uploaded image to an optimised PNG."""
    data = file_storage.read(MAX_LOGO_BYTES + 1)
    if not data:
        raise ValueError(f"The uploaded {label.lower()} file is empty.")
    if len(data) > MAX_LOGO_BYTES:
        raise ValueError(f"{label} must be 2 MB or smaller.")
    try:
        probe = Image.open(io.BytesIO(data))
        probe.verify()
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception:
        raise ValueError(f"{label} must be a valid PNG, JPG or WebP image.") from None
    if image.format not in ("PNG", "JPEG", "WEBP"):
        raise ValueError(f"{label} must be a PNG, JPG or WebP image.")
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
    else:
        image = image.convert("RGB")
    image.thumbnail((max_dimension, max_dimension))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    filename = f"{prefix}_{int(time.time())}_{secrets.token_hex(3)}.png"
    Path(target_dir).mkdir(parents=True, exist_ok=True)
    (Path(target_dir) / filename).write_bytes(buffer.getvalue())
    return filename


def _process_logo_upload(file_storage) -> str:
    return _save_image_upload(
        file_storage, current_app.config["LOGOS_DIR"], "logo", 1200, "Logo"
    )


def _process_avatar_upload(file_storage, user_id: int) -> str:
    return _save_image_upload(
        file_storage, current_app.config["AVATARS_DIR"], f"avatar{user_id}", 512,
        "Profile photo",
    )


def _remove_uploaded_file(folder: str, filename: str | None) -> None:
    if not filename:
        return
    try:
        candidate = (Path(folder) / filename).resolve()
        if Path(folder).resolve() in candidate.parents:
            candidate.unlink(missing_ok=True)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _register_routes(app: Flask) -> None:
    app_current = current_app

    # ---------------------------- Authentication ---------------------------

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(url_for("dashboard"))
        next_url = request.values.get("next", "")
        username_value = ""
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            username_value = username[:80]
            password = request.form.get("password") or ""
            key = _attempt_key(username)
            if _is_login_locked(key):
                flash("Too many failed attempts. Please try again in 5 minutes.", "error")
            else:
                user = get_db().execute(
                    "SELECT * FROM users WHERE username = ? AND active = 1",
                    (username,),
                ).fetchone()
                if user is not None and check_password_hash(user["password_hash"], password):
                    _clear_failed_logins(key)
                    session.clear()
                    session["user_id"] = user["id"]
                    session["_csrf"] = secrets.token_urlsafe(32)
                    session.permanent = True
                    db = get_db()
                    db.execute(
                        "UPDATE users SET last_login = ? WHERE id = ?",
                        (now_str(), user["id"]),
                    )
                    log_action(db, "login", f"{username} signed in", user["id"])
                    if username == app_current.config["ADMIN_USERNAME"] and \
                            check_password_hash(user["password_hash"], DEFAULT_ADMIN_PASSWORD):
                        session["pw_warning"] = True
                    if _is_safe_next(next_url):
                        return redirect(next_url)
                    return redirect(url_for("dashboard"))
                _register_failed_login(key)
                flash("Invalid username or password.", "error")
        return render_template(
            "login.html", next_url=next_url, username_value=username_value
        )

    @app.route("/logout", methods=["POST"])
    def logout():
        if g.user is not None:
            log_action(get_db(), "logout", f"{g.user['username']} signed out", g.user["id"])
        session.clear()
        flash("You have been signed out.", "success")
        return redirect(url_for("login"))

    @app.route("/change-password", methods=["GET", "POST"])
    @login_required
    def change_password():
        if request.method == "POST":
            current = request.form.get("current_password") or ""
            new = request.form.get("new_password") or ""
            confirm = request.form.get("confirm_password") or ""
            errors = []
            if not check_password_hash(g.user["password_hash"], current):
                errors.append("Current password is incorrect.")
            if len(new) < PASSWORD_MIN_LEN:
                errors.append(f"New password must be at least {PASSWORD_MIN_LEN} characters.")
            if new != confirm:
                errors.append("New password and confirmation do not match.")
            if errors:
                for message in errors:
                    flash(message, "error")
            else:
                db = get_db()
                db.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (generate_password_hash(new), g.user["id"]),
                )
                log_action(db, "change_password", f"{g.user['username']} changed own password",
                           g.user["id"])
                flash("Password updated successfully.", "success")
                return redirect(url_for("dashboard"))
        return render_template("change_password.html")

    @app.route("/account", methods=["GET", "POST"])
    @login_required
    def profile_page():
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE id = ?", (g.user["id"],)).fetchone()
        if user is None:
            session.clear()
            return redirect(url_for("login"))
        values = {
            "display_name": user["display_name"],
            "avatar_filename": user["avatar_filename"] or "",
        }
        errors: dict[str, str] = {}
        if request.method == "POST":
            display_name = " ".join((request.form.get("display_name") or "").split())
            values["display_name"] = display_name
            if len(display_name) < 2 or len(display_name) > 80:
                errors["display_name"] = "Display name must be between 2 and 80 characters."
            if not errors:
                avatar_filename = user["avatar_filename"] or ""
                old_to_remove = None
                remove_requested = request.form.get("remove_avatar") == "1"
                upload = request.files.get("avatar")
                has_upload = bool(upload and upload.filename)
                try:
                    if has_upload:
                        new_name = _process_avatar_upload(upload, user["id"])
                        old_to_remove = avatar_filename
                        avatar_filename = new_name
                    elif remove_requested:
                        old_to_remove = avatar_filename
                        avatar_filename = ""
                except ValueError as exc:
                    errors["avatar"] = str(exc)
                if not errors:
                    db.execute(
                        "UPDATE users SET display_name = ?, avatar_filename = ? WHERE id = ?",
                        (display_name, avatar_filename, user["id"]),
                    )
                    if old_to_remove and old_to_remove != avatar_filename:
                        _remove_uploaded_file(app_current.config["AVATARS_DIR"], old_to_remove)
                    detail = f"{user['username']} updated profile"
                    if has_upload:
                        detail += " and profile photo"
                    elif remove_requested:
                        detail += " and removed profile photo"
                    log_action(db, "update_profile", detail, user["id"])
                    flash("Your profile has been updated.", "success")
                    return redirect(url_for("profile_page"))
        return render_template(
            "profile.html", profile=user, values=values, errors=errors
        )

    @app.route("/users/<int:user_id>/avatar")
    @login_required
    def user_avatar(user_id: int):
        row = get_db().execute(
            "SELECT avatar_filename FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None or not row["avatar_filename"]:
            abort(404)
        folder = Path(app_current.config["AVATARS_DIR"]).resolve()
        candidate = (folder / row["avatar_filename"]).resolve()
        if folder not in candidate.parents or not candidate.is_file():
            abort(404)
        response = send_file(candidate, mimetype="image/png", max_age=600)
        response.headers["Cache-Control"] = "private, max-age=600"
        return response

    # ------------------------------ Dashboard ------------------------------

    @app.route("/")
    @login_required
    def dashboard():
        db = get_db()
        today = date.today()
        month_prefix = today.strftime("%Y-%m")
        totals = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount_paise), 0) AS total FROM receipts"
        ).fetchone()
        month = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount_paise), 0) AS total "
            "FROM receipts WHERE substr(donation_date, 1, 7) = ?",
            (month_prefix,),
        ).fetchone()
        today_stats = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount_paise), 0) AS total "
            "FROM receipts WHERE donation_date = ?",
            (today.isoformat(),),
        ).fetchone()
        by_mode = db.execute(
            "SELECT mode_name, COUNT(*) AS count, COALESCE(SUM(amount_paise), 0) AS total "
            "FROM receipts GROUP BY mode_id, mode_name ORDER BY total DESC, mode_name"
        ).fetchall()
        by_category = db.execute(
            "SELECT category_name, COUNT(*) AS count, COALESCE(SUM(amount_paise), 0) AS total "
            "FROM receipts GROUP BY category_id, category_name ORDER BY total DESC, category_name"
        ).fetchall()
        recent = db.execute(
            "SELECT r.*, u.display_name AS created_by_name FROM receipts r "
            "LEFT JOIN users u ON u.id = r.created_by ORDER BY r.id DESC LIMIT 8"
        ).fetchall()
        audit = db.execute(
            "SELECT a.*, u.username FROM audit_log a LEFT JOIN users u ON u.id = a.user_id "
            "ORDER BY a.id DESC LIMIT 8"
        ).fetchall()

        # Last 6 months chart
        months = []
        year, month_num = today.year, today.month
        for _ in range(6):
            months.append(f"{year:04d}-{month_num:02d}")
            month_num -= 1
            if month_num == 0:
                month_num = 12
                year -= 1
        months.reverse()
        month_rows = db.execute(
            "SELECT substr(donation_date, 1, 7) AS ym, COALESCE(SUM(amount_paise), 0) AS total "
            "FROM receipts WHERE substr(donation_date, 1, 7) >= ? GROUP BY ym",
            (months[0],),
        ).fetchall()
        month_totals = {row["ym"]: row["total"] for row in month_rows}
        max_month = max([month_totals.get(m, 0) for m in months] + [1])
        chart = []
        for ym in months:
            total = month_totals.get(ym, 0)
            label = datetime.strptime(ym, "%Y-%m").strftime("%b %Y")
            chart.append({
                "ym": ym, "label": label, "total": total,
                "height": round(total * 100 / max_month) if total else 0,
            })

        show_pw_warning = bool(session.pop("pw_warning", False))
        return render_template(
            "dashboard.html",
            total_count=totals["count"], total_amount=totals["total"],
            month_count=month["count"], month_amount=month["total"],
            today_count=today_stats["count"], today_amount=today_stats["total"],
            by_mode=by_mode, by_category=by_category,
            recent=recent, audit=audit, chart=chart,
            show_pw_warning=show_pw_warning,
        )

    # ------------------------------ Receipts -------------------------------

    @app.route("/receipts/new", methods=["GET", "POST"])
    @login_required
    def new_receipt():
        db = get_db()
        modes = db.execute(
            "SELECT * FROM receipt_modes WHERE active = 1 ORDER BY sort_order, code"
        ).fetchall()
        categories = db.execute(
            "SELECT * FROM donation_categories WHERE active = 1 ORDER BY sort_order, code"
        ).fetchall()
        if not modes or not categories:
            flash("At least one active payment mode and donation category are required. "
                  "Ask an administrator to configure them in Settings → Codes.", "error")
            return redirect(url_for("dashboard"))

        form_data = {
            "donor_name": "", "amount": "", "donation_date": date.today().isoformat(),
            "donor_address": "", "pan": "", "mobile": "", "email": "", "txn_ref": "",
            "mode_id": str(modes[0]["id"]), "category_id": str(categories[0]["id"]),
        }
        errors: dict[str, str] = {}
        if request.method == "POST":
            form_data = {key: (request.form.get(key) or "") for key in form_data}
            data, errors = validate_receipt_form(request.form, db)
            if not errors:
                try:
                    receipt_id, receipt_no = create_receipt(db, data, g.user["id"])
                except ValueError as exc:
                    flash(str(exc), "error")
                except sqlite3.IntegrityError:
                    app_current.logger.exception("Receipt number conflict")
                    flash("A receipt number conflict occurred. Please submit again.", "error")
                else:
                    log_action(db, "create_receipt",
                               f"Generated {receipt_no} for {data['donor_name']} "
                               f"({format_indian_rupees(data['amount_paise'])})", g.user["id"])
                    try:
                        generate_receipt_pdf(app_current, db, receipt_id)
                    except Exception as exc:  # PDF can be regenerated from detail page
                        app_current.logger.exception("PDF generation failed for %s", receipt_no)
                        flash(
                            f"Receipt {receipt_no} was saved, but PDF generation failed. "
                            "Open the receipt and use 'Regenerate PDF' to try again.",
                            "warning",
                        )
                    else:
                        flash(f"Receipt {receipt_no} generated successfully.", "success")
                    return redirect(url_for("receipt_detail", receipt_id=receipt_id, created=1))
        return render_template(
            "receipt_form.html", modes=modes, categories=categories,
            form_data=form_data, errors=errors,
        )

    @app.route("/receipts")
    @login_required
    def receipts_list():
        db = get_db()
        filters = _parse_filters(request.args)
        try:
            page = max(1, int(request.args.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        per_page = 20
        where, params = _build_where(filters)
        total_count = db.execute(f"SELECT COUNT(*) FROM receipts r {where}", params).fetchone()[0]
        total_amount = db.execute(
            f"SELECT COALESCE(SUM(r.amount_paise), 0) FROM receipts r {where}", params
        ).fetchone()[0]
        total_pages = max(1, math.ceil(total_count / per_page))
        page = min(page, total_pages)
        order = SORT_OPTIONS[filters["sort"]]
        rows = db.execute(
            f"SELECT r.*, u.display_name AS created_by_name FROM receipts r "
            f"LEFT JOIN users u ON u.id = r.created_by {where} "
            f"ORDER BY {order} LIMIT ? OFFSET ?",
            params + [per_page, (page - 1) * per_page],
        ).fetchall()

        def page_url(target_page: int) -> str:
            args = {k: v for k, v in filters.items() if v and not (k == "sort" and v == "newest")}
            args["page"] = target_page
            return url_for("receipts_list", **args)

        export_args = {k: v for k, v in filters.items() if v and not (k == "sort" and v == "newest")}
        modes = db.execute("SELECT * FROM receipt_modes ORDER BY sort_order, code").fetchall()
        categories = db.execute(
            "SELECT * FROM donation_categories ORDER BY sort_order, code"
        ).fetchall()
        page_numbers = list(range(max(1, page - 2), min(total_pages, page + 2) + 1))
        return render_template(
            "receipts_list.html", receipts=rows, filters=filters,
            modes=modes, categories=categories, total_count=total_count,
            total_amount=total_amount, page=page, total_pages=total_pages,
            page_numbers=page_numbers, prev_url=page_url(page - 1) if page > 1 else None,
            next_url=page_url(page + 1) if page < total_pages else None,
            page_url=page_url, export_url=url_for("export_excel", **export_args),
            sort_options=SORT_OPTIONS,
        )

    @app.route("/receipts/export.xlsx")
    @login_required
    def export_excel():
        db = get_db()
        filters = _parse_filters(request.args)
        where, params = _build_where(filters)
        order = SORT_OPTIONS[filters["sort"]]
        rows = db.execute(
            f"SELECT r.*, u.display_name AS created_by_name FROM receipts r "
            f"LEFT JOIN users u ON u.id = r.created_by {where} "
            f"ORDER BY {order}",
            params,
        ).fetchall()
        summary_parts = []
        if filters["q"]:
            summary_parts.append(f"search '{filters['q']}'")
        if filters["mode"]:
            mode = db.execute("SELECT name FROM receipt_modes WHERE id = ?",
                              (filters["mode"],)).fetchone()
            summary_parts.append("mode: " + (mode["name"] if mode else filters["mode"]))
        if filters["category"]:
            category = db.execute(
                "SELECT name FROM donation_categories WHERE id = ?",
                (filters["category"],),
            ).fetchone()
            summary_parts.append("category: " + (category["name"] if category else filters["category"]))
        if filters["date_from"] or filters["date_to"]:
            summary_parts.append(
                f"date {filters['date_from'] or 'start'} to {filters['date_to'] or 'today'}"
            )
        content = build_excel(rows, "; ".join(summary_parts))
        log_action(db, "export_excel", f"Exported {len(rows)} receipt(s)", g.user["id"])
        filename = "donation-receipts-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".xlsx"
        return send_file(
            io.BytesIO(content), as_attachment=True, download_name=filename,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.route("/receipts/<int:receipt_id>")
    @login_required
    def receipt_detail(receipt_id: int):
        db = get_db()
        receipt = db.execute(
            "SELECT r.*, u.display_name AS created_by_name FROM receipts r "
            "LEFT JOIN users u ON u.id = r.created_by WHERE r.id = ?",
            (receipt_id,),
        ).fetchone()
        if receipt is None:
            abort(404)
        pdf_path = Path(app_current.config["RECEIPTS_DIR"]) / f"{receipt['receipt_no']}.pdf"
        return render_template(
            "receipt_detail.html", receipt=receipt,
            pdf_exists=pdf_path.is_file(), created=request.args.get("created") == "1",
        )

    @app.route("/receipts/<int:receipt_id>/pdf")
    @login_required
    def receipt_pdf(receipt_id: int):
        db = get_db()
        receipt = db.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        if receipt is None:
            abort(404)
        try:
            path = generate_receipt_pdf(app_current, db, receipt_id)
        except Exception:
            app_current.logger.exception("PDF generation failed for receipt %s", receipt_id)
            flash("PDF generation is unavailable on this deployment. Use Print / Save as PDF from the receipt page.", "warning")
            return redirect(url_for("receipt_detail", receipt_id=receipt_id))
        download = request.args.get("download", "1") != "0"
        return send_file(
            path, mimetype="application/pdf", as_attachment=download,
            download_name=f"{receipt['receipt_no']}.pdf",
        )

    @app.route("/receipts/<int:receipt_id>/regenerate", methods=["POST"])
    @login_required
    def regenerate_receipt_pdf(receipt_id: int):
        db = get_db()
        receipt = db.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        if receipt is None:
            abort(404)
        try:
            generate_receipt_pdf(app_current, db, receipt_id, force=True)
        except Exception:
            app_current.logger.exception("PDF regeneration failed for %s", receipt["receipt_no"])
            flash("PDF generation is unavailable on this deployment. Use Print / Save as PDF from the receipt page.", "warning")
        else:
            log_action(db, "regenerate_pdf", f"Regenerated PDF for {receipt['receipt_no']}",
                       g.user["id"])
            flash(f"PDF for {receipt['receipt_no']} regenerated with current settings.", "success")
        return redirect(url_for("receipt_detail", receipt_id=receipt_id))

    @app.route("/receipts/<int:receipt_id>/print")
    @login_required
    def print_receipt(receipt_id: int):
        db = get_db()
        receipt = db.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        if receipt is None:
            abort(404)
        settings = get_settings(db)
        context = build_receipt_context(
            receipt, settings, logo_src=url_for("branding_logo"),
            print_mode=True, auto_print=request.args.get("auto") == "1",
        )
        return render_template("receipt_pdf.html", **context)

    @app.route("/branding/logo")
    def branding_logo():
        settings = get_settings(get_db())
        filename = settings.get("logo_filename") or ""
        if filename:
            candidate = Path(app_current.config["LOGOS_DIR"]) / filename
            if candidate.is_file():
                return send_file(candidate, mimetype="image/png")
        return send_from_directory(
            str(Path(app_current.static_folder) / "img"), "default_logo.svg",
            mimetype="image/svg+xml",
        )

    # ------------------------------ Settings -------------------------------

    @app.route("/settings", methods=["GET", "POST"])
    @admin_required
    def settings_page():
        db = get_db()
        values = get_settings(db)
        errors: dict[str, str] = {}
        if request.method == "POST":
            form = request.form
            new_values = dict(values)
            text_fields = {
                "org_name": (2, 150, "Organisation name is required."),
                "org_address": (5, 400, "Organisation address is required."),
                "org_pan": (0, 20, ""),
                "org_email": (0, 120, ""),
                "org_phone": (0, 40, ""),
                "org_80g_number": (0, 80, ""),
                "org_80g_valid_until": (0, 40, ""),
                "signatory_name": (0, 80, ""),
                "signatory_designation": (0, 80, ""),
                "receipt_title": (2, 60, "Receipt title is required."),
                "declaration_text": (5, 1200, "80G declaration text is required."),
                "footer_note": (0, 500, ""),
                "template_style": (1, 20, ""),
                "primary_color": (4, 7, ""),
                "accent_color": (4, 7, ""),
            }
            for field, (min_len, max_len, required_msg) in text_fields.items():
                value = (form.get(field) or "").strip()
                if field in ("primary_color", "accent_color"):
                    if not HEX_COLOR_RE.match(value):
                        errors[field] = "Use a 6-digit hex colour such as #0f5c5a."
                    value = value.lower()
                elif field in ("org_pan",):
                    value = re.sub(r"\s+", "", value).upper()
                    if value and not PAN_RE.match(value):
                        errors[field] = "Organisation PAN must look like ABCDE1234F (optional)."
                elif field == "org_email":
                    value = value.lower()
                    if value and (len(value) > 120 or not EMAIL_RE.match(value)):
                        errors[field] = "Enter a valid organisation email or leave it blank."
                elif field == "template_style":
                    if value not in ("classic", "modern"):
                        errors[field] = "Choose a valid receipt template style."
                else:
                    if len(value) < min_len:
                        errors[field] = required_msg or "This field is required."
                    elif len(value) > max_len:
                        errors[field] = f"Keep this under {max_len} characters."
                new_values[field] = value

            logo_file = request.files.get("logo")
            if form.get("remove_logo") == "1" and (not logo_file or not logo_file.filename):
                old = values.get("logo_filename")
                if old:
                    try:
                        (Path(app_current.config["LOGOS_DIR"]) / old).unlink(missing_ok=True)
                    except OSError:
                        pass
                new_values["logo_filename"] = ""
            elif logo_file and logo_file.filename:
                try:
                    new_filename = _process_logo_upload(logo_file)
                except ValueError as exc:
                    errors["logo"] = str(exc)
                else:
                    old = values.get("logo_filename")
                    if old and old != new_filename:
                        try:
                            (Path(app_current.config["LOGOS_DIR"]) / old).unlink(missing_ok=True)
                        except OSError:
                            pass
                    new_values["logo_filename"] = new_filename

            if errors:
                for message in errors.values():
                    flash(message, "error")
                values = new_values
            else:
                for key, value in new_values.items():
                    db.execute(
                        "INSERT INTO settings(key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (key, value),
                    )
                log_action(db, "update_settings", "Updated organisation settings / template",
                           g.user["id"])
                flash("Organisation settings saved. New and regenerated PDFs will use them.", "success")
                return redirect(url_for("settings_page"))
        return render_template("settings.html", values=values, errors=errors)

    @app.route("/settings/codes")
    @admin_required
    def settings_codes():
        db = get_db()
        modes = db.execute(
            "SELECT * FROM receipt_modes ORDER BY sort_order, code"
        ).fetchall()
        categories = db.execute(
            "SELECT * FROM donation_categories ORDER BY sort_order, code"
        ).fetchall()
        return render_template("codes.html", modes=modes, categories=categories)

    def _validate_code_form(form) -> tuple[dict, dict]:
        errors: dict[str, str] = {}
        code = (form.get("code") or "").strip().upper()
        name = " ".join((form.get("name") or "").split())
        try:
            sort_order = int(form.get("sort_order") or 0)
        except ValueError:
            sort_order = 0
        active = 1 if form.get("active") in ("1", "on", "true") else 0
        if not MODE_CODE_RE.match(code):
            errors["code"] = "Code must be 1–6 uppercase letters/digits (e.g. AB, HDFC, DN)."
        if len(name) < 2 or len(name) > 40:
            errors["name"] = "Name must be 2–40 characters."
        return {"code": code, "name": name, "sort_order": sort_order, "active": active}, errors

    @app.route("/settings/modes/add", methods=["POST"])
    @admin_required
    def add_mode():
        db = get_db()
        data, errors = _validate_code_form(request.form)
        if errors:
            for message in errors.values():
                flash(message, "error")
        else:
            try:
                db.execute(
                    "INSERT INTO receipt_modes(code, name, active, sort_order, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (data["code"], data["name"], data["active"], data["sort_order"], now_str()),
                )
            except sqlite3.IntegrityError:
                flash(f"Mode code '{data['code']}' already exists.", "error")
            else:
                log_action(db, "add_mode", f"Added payment mode {data['code']} - {data['name']}",
                           g.user["id"])
                flash(f"Payment mode {data['code']} added.", "success")
        return redirect(url_for("settings_codes") + "#modes")

    @app.route("/settings/modes/<int:mode_id>/update", methods=["POST"])
    @admin_required
    def update_mode(mode_id: int):
        db = get_db()
        row = db.execute("SELECT * FROM receipt_modes WHERE id = ?", (mode_id,)).fetchone()
        if row is None:
            abort(404)
        data, errors = _validate_code_form(request.form)
        if errors:
            for message in errors.values():
                flash(message, "error")
        else:
            if row["active"] == 1 and data["active"] == 0:
                active_count = db.execute(
                    "SELECT COUNT(*) FROM receipt_modes WHERE active = 1"
                ).fetchone()[0]
                if active_count <= 1:
                    flash("At least one payment mode must stay active.", "error")
                    return redirect(url_for("settings_codes") + "#modes")
            try:
                db.execute(
                    "UPDATE receipt_modes SET code = ?, name = ?, active = ?, sort_order = ? "
                    "WHERE id = ?",
                    (data["code"], data["name"], data["active"], data["sort_order"], mode_id),
                )
            except sqlite3.IntegrityError:
                flash(f"Mode code '{data['code']}' already exists.", "error")
            else:
                log_action(db, "update_mode", f"Updated payment mode {mode_id} -> "
                           f"{data['code']} - {data['name']} (active={data['active']})",
                           g.user["id"])
                flash("Payment mode updated. Existing receipts keep their original numbers.",
                      "success")
        return redirect(url_for("settings_codes") + "#modes")

    @app.route("/settings/categories/add", methods=["POST"])
    @admin_required
    def add_category():
        db = get_db()
        data, errors = _validate_code_form(request.form)
        if errors:
            for message in errors.values():
                flash(message, "error")
        else:
            try:
                db.execute(
                    "INSERT INTO donation_categories(code, name, active, sort_order, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (data["code"], data["name"], data["active"], data["sort_order"], now_str()),
                )
            except sqlite3.IntegrityError:
                flash(f"Category code '{data['code']}' already exists.", "error")
            else:
                log_action(db, "add_category",
                           f"Added donation category {data['code']} - {data['name']}",
                           g.user["id"])
                flash(f"Donation category {data['code']} added.", "success")
        return redirect(url_for("settings_codes") + "#categories")

    @app.route("/settings/categories/<int:category_id>/update", methods=["POST"])
    @admin_required
    def update_category(category_id: int):
        db = get_db()
        row = db.execute(
            "SELECT * FROM donation_categories WHERE id = ?", (category_id,)
        ).fetchone()
        if row is None:
            abort(404)
        data, errors = _validate_code_form(request.form)
        if errors:
            for message in errors.values():
                flash(message, "error")
        else:
            if row["active"] == 1 and data["active"] == 0:
                active_count = db.execute(
                    "SELECT COUNT(*) FROM donation_categories WHERE active = 1"
                ).fetchone()[0]
                if active_count <= 1:
                    flash("At least one donation category must stay active.", "error")
                    return redirect(url_for("settings_codes") + "#categories")
            try:
                db.execute(
                    "UPDATE donation_categories SET code = ?, name = ?, active = ?, sort_order = ? "
                    "WHERE id = ?",
                    (data["code"], data["name"], data["active"], data["sort_order"],
                     category_id),
                )
            except sqlite3.IntegrityError:
                flash(f"Category code '{data['code']}' already exists.", "error")
            else:
                log_action(db, "update_category",
                           f"Updated donation category {category_id} -> "
                           f"{data['code']} - {data['name']} (active={data['active']})",
                           g.user["id"])
                flash("Donation category updated. Existing receipts keep their original numbers.",
                      "success")
        return redirect(url_for("settings_codes") + "#categories")

    # ------------------------------- Users ---------------------------------

    @app.route("/users", methods=["GET", "POST"])
    @admin_required
    def users_page():
        db = get_db()
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            display_name = " ".join((request.form.get("display_name") or "").split())
            role = request.form.get("role") or "staff"
            password = request.form.get("password") or ""
            errors = []
            if not USERNAME_RE.match(username):
                errors.append("Username must be 3–32 letters, digits, dots, dashes or underscores.")
            if len(display_name) < 2 or len(display_name) > 80:
                errors.append("Display name must be 2–80 characters.")
            if role not in ("admin", "staff"):
                errors.append("Choose a valid role.")
            if len(password) < PASSWORD_MIN_LEN:
                errors.append(f"Password must be at least {PASSWORD_MIN_LEN} characters.")
            if not errors:
                try:
                    db.execute(
                        "INSERT INTO users(username, display_name, password_hash, role, active, "
                        "created_at) VALUES (?, ?, ?, ?, 1, ?)",
                        (username, display_name, generate_password_hash(password), role, now_str()),
                    )
                except sqlite3.IntegrityError:
                    errors.append(f"Username '{username}' is already taken.")
                else:
                    log_action(db, "add_user", f"Added user {username} ({role})", g.user["id"])
                    flash(f"User '{username}' created.", "success")
                    return redirect(url_for("users_page"))
            for message in errors:
                flash(message, "error")
        users = db.execute(
            "SELECT u.*, (SELECT COUNT(*) FROM receipts r WHERE r.created_by = u.id) AS "
            "receipt_count FROM users u ORDER BY u.id"
        ).fetchall()
        return render_template("users.html", users=users)

    @app.route("/users/<int:user_id>/toggle", methods=["POST"])
    @admin_required
    def toggle_user(user_id: int):
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            abort(404)
        if user["id"] == g.user["id"]:
            flash("You cannot deactivate your own account.", "error")
            return redirect(url_for("users_page"))
        new_active = 0 if user["active"] else 1
        if new_active == 0 and user["role"] == "admin":
            admin_count = db.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1"
            ).fetchone()[0]
            if admin_count <= 1:
                flash("At least one active administrator must remain.", "error")
                return redirect(url_for("users_page"))
        db.execute("UPDATE users SET active = ? WHERE id = ?", (new_active, user_id))
        log_action(db, "toggle_user", f"{'Activated' if new_active else 'Deactivated'} "
                   f"user {user['username']}", g.user["id"])
        flash(f"User '{user['username']}' {'activated' if new_active else 'deactivated'}.", "success")
        return redirect(url_for("users_page"))

    @app.route("/users/<int:user_id>/reset-password", methods=["POST"])
    @admin_required
    def reset_user_password(user_id: int):
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            abort(404)
        password = request.form.get("new_password") or ""
        if len(password) < PASSWORD_MIN_LEN:
            flash(f"New password must be at least {PASSWORD_MIN_LEN} characters.", "error")
        else:
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(password), user_id),
            )
            log_action(db, "reset_password", f"Reset password for {user['username']}",
                       g.user["id"])
            flash(f"Password reset for '{user['username']}'.", "success")
        return redirect(url_for("users_page"))

    # ------------------------------- Backup --------------------------------

    @app.route("/backup")
    @admin_required
    def backup_page():
        backup_dir = Path(app_current.config["BACKUP_DIR"])
        backups = []
        if backup_dir.is_dir():
            backups = sorted(
                (backup_info(p) for p in backup_dir.glob("backup-*.zip") if p.is_file()),
                key=lambda item: item["created"], reverse=True,
            )
        db_path = Path(app_current.config["DATABASE"])
        return render_template(
            "backup.html", backups=backups,
            db_size=db_path.stat().st_size if db_path.exists() else 0,
            receipts_count=len(list(Path(app_current.config["RECEIPTS_DIR"]).glob("*.pdf"))),
        )

    @app.route("/backup/create", methods=["POST"])
    @admin_required
    def backup_create():
        try:
            path = create_backup(app_current, label="manual")
        except Exception:
            app_current.logger.exception("Backup creation failed")
            flash("Backup could not be created. Check the server log.", "error")
        else:
            log_action(get_db(), "create_backup", path.name, g.user["id"])
            flash(f"Backup created: {path.name}", "success")
        return redirect(url_for("backup_page"))

    @app.route("/backup/download/<path:filename>")
    @admin_required
    def backup_download(filename: str):
        if not BACKUP_NAME_RE.match(filename):
            abort(404)
        backup_dir = Path(app_current.config["BACKUP_DIR"])
        target = (backup_dir / filename).resolve()
        if backup_dir.resolve() not in target.parents or not target.is_file():
            abort(404)
        return send_file(target, as_attachment=True, download_name=filename,
                         mimetype="application/zip")

    @app.route("/backup/restore", methods=["POST"])
    @admin_required
    def backup_restore():
        upload = request.files.get("backup_file")
        if upload is None or not upload.filename:
            flash("Choose a backup ZIP file to restore.", "error")
            return redirect(url_for("backup_page"))
        if not upload.filename.lower().endswith(".zip"):
            flash("Backup must be a .zip file created by this application.", "error")
            return redirect(url_for("backup_page"))
        backup_dir = Path(app_current.config["BACKUP_DIR"])
        backup_dir.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".upload-", suffix=".zip", dir=str(backup_dir))
        os.close(fd)
        extract_dir = None
        try:
            upload.save(temp_name)
            pre_backup = create_backup(app_current, label="pre-restore")
            app_current.logger.info("Pre-restore backup saved as %s", pre_backup.name)
            extract_dir = prepare_restore(Path(temp_name), backup_dir)
            db = g.get("db")
            if db is not None:
                db.close()
                g.pop("db", None)
            apply_restore(app_current, extract_dir)
            ensure_schema_at(app_current.config["DATABASE"])
            session.clear()
            flash("Backup restored successfully. Please sign in again.", "success")
            return redirect(url_for("login"))
        except (ValueError, zipfile.BadZipFile) as exc:
            app_current.logger.warning("Restore rejected: %s", exc)
            flash(f"Restore failed: {exc}", "error")
        except Exception:
            app_current.logger.exception("Restore failed")
            flash("Restore failed due to an unexpected error. Your previous data is backed up "
                  "as a pre-restore archive.", "error")
        finally:
            Path(temp_name).unlink(missing_ok=True)
            if extract_dir is not None:
                shutil.rmtree(extract_dir, ignore_errors=True)
        return redirect(url_for("backup_page"))

    # ------------------------------ Error handlers -------------------------

    def _register_error_pages():
        @app.errorhandler(400)
        def bad_request(error):
            return render_template("error.html", code=400, title="Bad request",
                                   message=getattr(error, "description", "Bad request.")), 400

        @app.errorhandler(403)
        def forbidden(_error):
            return render_template("error.html", code=403, title="Access denied",
                                   message="You do not have permission to open this page."), 403

        @app.errorhandler(404)
        def not_found(_error):
            return render_template("error.html", code=404, title="Page not found",
                                   message="The page or record you requested does not exist."), 404

        @app.errorhandler(413)
        def too_large(_error):
            return render_template("error.html", code=413, title="File too large",
                                   message="The uploaded file is too large."), 413

    _register_error_pages()


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def _register_cli(app: Flask) -> None:
    @app.cli.command("backup")
    def backup_command():
        """Create a backup ZIP and print its path."""
        path = create_backup(app, label="cli")
        click.echo(str(path))

    @app.cli.command("restore-backup")
    @click.argument("zip_path", type=click.Path(exists=True, dir_okay=False))
    def restore_backup_command(zip_path):
        """Restore the database, receipts and logos from a backup ZIP."""
        with app.app_context():
            db_dir = Path(app.config["BACKUP_DIR"])
            db_dir.mkdir(parents=True, exist_ok=True)
            pre = create_backup(app, label="pre-restore")
            click.echo(f"Pre-restore backup: {pre}")
            extract_dir = prepare_restore(Path(zip_path), db_dir)
            try:
                apply_restore(app, extract_dir)
            finally:
                shutil.rmtree(extract_dir, ignore_errors=True)
            ensure_schema_at(app.config["DATABASE"])
            click.echo("Restore complete. Restart the application if it is running.")

    @app.cli.command("create-user")
    @click.option("--username", prompt=True)
    @click.option("--display-name", prompt="Display name")
    @click.option("--role", type=click.Choice(["admin", "staff"]), default="staff")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def create_user_command(username, display_name, role, password):
        """Create a login user from the command line."""
        username = username.strip()
        display_name = " ".join(display_name.split())
        if not USERNAME_RE.match(username):
            raise click.ClickException("Username must be 3–32 letters, digits, dots, dashes or underscores.")
        if len(password) < PASSWORD_MIN_LEN:
            raise click.ClickException(f"Password must be at least {PASSWORD_MIN_LEN} characters.")
        if len(display_name) < 2:
            raise click.ClickException("Display name must be at least 2 characters.")
        with app.app_context():
            conn = connect_db(app.config["DATABASE"])
            try:
                conn.execute(
                    "INSERT INTO users(username, display_name, password_hash, role, active, "
                    "created_at) VALUES (?, ?, ?, ?, 1, ?)",
                    (username, display_name, generate_password_hash(password), role, now_str()),
                )
            except sqlite3.IntegrityError:
                raise click.ClickException(f"Username '{username}' already exists.") from None
            finally:
                conn.close()
        click.echo(f"User '{username}' created with role {role}.")


if __name__ == "__main__":
    app = create_app()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host=host, port=port, debug=debug, threaded=True)

# ---------------------------------------------------------------------------
# Vercel / WSGI entrypoint
# ---------------------------------------------------------------------------
# Vercel looks for a top-level `app` (Flask instance) in app.py/index.py.
# Only auto-create on Vercel to avoid side effects during local imports/tests.
if os.environ.get("VERCEL") and not os.environ.get("DONATIONDESK_SKIP_AUTOCREATE"):
    try:
        app = create_app()
        application = app
    except Exception:
        import traceback as _tb
        from flask import Flask as _Flask
        _startup_err = _tb.format_exc()
        app = _Flask(__name__)
        application = app

        @app.route("/", defaults={"path": ""})
        @app.route("/<path:path>")
        def _startup_error(path=""):
            return (
                "<h1>DonationDesk startup error (Vercel demo)</h1>"
                "<pre style='white-space:pre-wrap'>" + _startup_err + "</pre>",
                500,
            )
