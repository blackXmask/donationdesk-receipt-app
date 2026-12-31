"""Receipt logic: money helpers, validation, atomic numbering and PDF output."""
from __future__ import annotations

import os
import re
import sqlite3
import tempfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import current_app, render_template, url_for
from jinja2 import Environment

from db import get_settings, now_str

# ---------------------------------------------------------------------------
# Money helpers
# ---------------------------------------------------------------------------

_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty",
    "Ninety",
]
MAX_AMOUNT_PAISE = 100_000_000_000  # INR 100 crore


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + ("-" + _ONES[ones] if ones else "")


def _three_digits(n: int) -> str:
    hundred, rem = divmod(n, 100)
    parts = []
    if hundred:
        parts.append(_ONES[hundred] + " Hundred")
    if rem:
        parts.append(_two_digits(rem))
    return " ".join(parts)


def indian_number_words(n: int) -> str:
    """Convert a non-negative integer to Indian-system English words."""
    if n < 0:
        raise ValueError("negative numbers are not supported")
    if n == 0:
        return "Zero"
    if n < 1000:
        return _three_digits(n)
    if n < 100_000:
        head, tail = divmod(n, 1000)
        return _two_digits(head) + " Thousand" + (
            " " + _three_digits(tail) if tail else ""
        )
    if n < 10_000_000:
        head, tail = divmod(n, 100_000)
        return _two_digits(head) + " Lakh" + (
            " " + indian_number_words(tail) if tail else ""
        )
    head, tail = divmod(n, 10_000_000)
    return indian_number_words(head) + " Crore" + (
        " " + indian_number_words(tail) if tail else ""
    )


def amount_in_words(paise: int) -> str:
    """Indian-style amount in words, e.g. 'Rupees One Lakh ... Only'."""
    if paise < 0:
        raise ValueError("amount cannot be negative")
    rupees, paise_part = divmod(int(paise), 100)
    words = "Rupees " + indian_number_words(rupees)
    if paise_part:
        words += " and " + _two_digits(paise_part) + " Paise"
    return words + " Only"


def format_indian_rupees(paise: int, with_symbol: bool = True) -> str:
    """Format paise as Indian-grouped rupees, e.g. 12500050 -> ₹ 1,25,000.50."""
    negative = paise < 0
    paise = abs(int(paise))
    rupees, fraction = divmod(paise, 100)
    digits = str(rupees)
    if len(digits) > 3:
        last3 = digits[-3:]
        rest = digits[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        digits = ",".join(groups + [last3])
    text = f"{digits}.{fraction:02d}"
    if with_symbol:
        text = "₹ " + text
    return ("-" if negative else "") + text


def parse_amount_to_paise(raw: str | int | float | Decimal) -> int:
    """Strictly parse a rupee amount with up to 2 decimal places into paise."""
    if raw is None:
        raise ValueError("Donation amount is required.")
    text = str(raw).strip().replace(",", "").replace("₹", "")
    text = re.sub(r"^(rs\.?|inr)\s*", "", text, flags=re.IGNORECASE).strip()
    if not text:
        raise ValueError("Donation amount is required.")
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError("Enter a valid donation amount.") from None
    if not amount.is_finite():
        raise ValueError("Enter a valid donation amount.")
    if amount <= 0:
        raise ValueError("Donation amount must be greater than zero.")
    normalized = amount.normalize()
    exponent = normalized.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("Donation amount can have at most 2 decimal places.")
    paise = int((amount * 100).to_integral_value())
    if paise > MAX_AMOUNT_PAISE:
        raise ValueError("Donation amount is too large.")
    return paise


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
CODE_RE = re.compile(r"^[A-Z0-9]{1,6}$")


def normalize_mobile(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValueError("Enter a valid 10-digit Indian mobile number.")
    return digits


def parse_donation_date(raw: str) -> date:
    try:
        parsed = datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError("Enter a valid donation date.") from None
    if parsed.year < 2000:
        raise ValueError("Donation date looks too old.")
    if parsed > date.today():
        raise ValueError("Donation date cannot be in the future.")
    return parsed


def validate_receipt_form(form, db: sqlite3.Connection) -> tuple[dict, dict]:
    """Validate submitted receipt fields. Returns (cleaned_data, errors)."""
    errors: dict[str, str] = {}
    data: dict = {}

    donor_name = " ".join((form.get("donor_name") or "").split())
    if len(donor_name) < 2:
        errors["donor_name"] = "Donor name is required (at least 2 characters)."
    elif len(donor_name) > 120:
        errors["donor_name"] = "Donor name must be 120 characters or fewer."
    data["donor_name"] = donor_name

    try:
        data["amount_paise"] = parse_amount_to_paise(form.get("amount"))
    except ValueError as exc:
        errors["amount"] = str(exc)
        data["amount_paise"] = None

    raw_date = (form.get("donation_date") or "").strip()
    data["donation_date"] = raw_date
    try:
        data["donation_date"] = parse_donation_date(raw_date).isoformat()
    except ValueError as exc:
        errors["donation_date"] = str(exc)

    donor_address = (form.get("donor_address") or "").strip()
    if len(donor_address) < 5:
        errors["donor_address"] = "Donor address is required."
    elif len(donor_address) > 500:
        errors["donor_address"] = "Donor address must be 500 characters or fewer."
    data["donor_address"] = donor_address

    pan = re.sub(r"\s+", "", (form.get("pan") or "").upper())
    if not PAN_RE.match(pan):
        errors["pan"] = "Enter a valid PAN (e.g. ABCDE1234F)."
    data["pan"] = pan

    try:
        data["mobile"] = normalize_mobile(form.get("mobile") or "")
    except ValueError as exc:
        errors["mobile"] = str(exc)
        data["mobile"] = (form.get("mobile") or "").strip()

    email = (form.get("email") or "").strip().lower()
    if len(email) > 120 or not EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address."
    data["email"] = email

    txn_ref = (form.get("txn_ref") or "").strip()
    if len(txn_ref) > 60:
        errors["txn_ref"] = "Transaction reference must be 60 characters or fewer."
    data["txn_ref"] = txn_ref

    mode = None
    try:
        mode_id = int(form.get("mode_id") or 0)
        mode = db.execute(
            "SELECT * FROM receipt_modes WHERE id = ? AND active = 1", (mode_id,)
        ).fetchone()
    except (TypeError, ValueError):
        mode_id = 0
    if mode is None:
        errors["mode_id"] = "Select a valid 'Received In' option."
        data["mode_id"] = mode_id
    else:
        data["mode_id"] = mode_id

    category = None
    try:
        category_id = int(form.get("category_id") or 0)
        category = db.execute(
            "SELECT * FROM donation_categories WHERE id = ? AND active = 1",
            (category_id,),
        ).fetchone()
    except (TypeError, ValueError):
        category_id = 0
    if category is None:
        errors["category_id"] = "Select a valid 'Nature of Donation' option."
        data["category_id"] = category_id
    else:
        data["category_id"] = category_id

    return data, errors


# ---------------------------------------------------------------------------
# Atomic receipt creation
# ---------------------------------------------------------------------------

def create_receipt(db: sqlite3.Connection, data: dict, user_id: int) -> tuple[int, str]:
    """Allocate the next global serial and insert the receipt atomically.

    ``BEGIN IMMEDIATE`` takes SQLite's write lock before the counter is read,
    so concurrent requests are serialised: no two receipts can ever receive
    the same serial, and a serial is never reused once a receipt is committed.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        mode = db.execute(
            "SELECT * FROM receipt_modes WHERE id = ? AND active = 1",
            (data["mode_id"],),
        ).fetchone()
        category = db.execute(
            "SELECT * FROM donation_categories WHERE id = ? AND active = 1",
            (data["category_id"],),
        ).fetchone()
        if mode is None or category is None:
            raise ValueError("Selected payment mode or donation category is not active.")

        counter = db.execute(
            "SELECT last_serial FROM counters WHERE id = 1"
        ).fetchone()
        serial = (counter["last_serial"] if counter else 0) + 1
        receipt_no = f"{mode['code']}-{category['code']}-{serial:04d}"

        cur = db.execute(
            """
            INSERT INTO receipts (
                receipt_no, serial, mode_id, category_id, mode_code, mode_name,
                category_code, category_name, donor_name, donor_address, pan,
                mobile, email, amount_paise, donation_date, txn_ref,
                created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                receipt_no, serial, mode["id"], category["id"], mode["code"],
                mode["name"], category["code"], category["name"],
                data["donor_name"], data["donor_address"], data["pan"],
                data["mobile"], data["email"], data["amount_paise"],
                data["donation_date"], data["txn_ref"], user_id, now_str(),
            ),
        )
        receipt_id = cur.lastrowid
        db.execute(
            "UPDATE counters SET last_serial = ? WHERE id = 1", (serial,)
        )
        db.execute("COMMIT")
        return receipt_id, receipt_no
    except Exception:
        db.execute("ROLLBACK")
        raise


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------

def format_date_display(iso_date: str) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d-%m-%Y")
    except (TypeError, ValueError):
        return iso_date or ""


def fill_placeholders(text: str, settings: dict) -> str:
    replacements = {
        "{org_name}": settings.get("org_name", ""),
        "{org_pan}": settings.get("org_pan", ""),
        "{org_80g_number}": settings.get("org_80g_number", ""),
        "{org_80g_valid_until}": settings.get("org_80g_valid_until", ""),
        "{org_email}": settings.get("org_email", ""),
        "{org_phone}": settings.get("org_phone", ""),
        "{org_address}": settings.get("org_address", ""),
    }
    result = text or ""
    for needle, value in replacements.items():
        result = result.replace(needle, value)
    return result


def logo_file_path(app, settings: dict) -> Path:
    filename = settings.get("logo_filename") or ""
    if filename:
        candidate = Path(app.config["LOGOS_DIR"]) / filename
        if candidate.is_file():
            return candidate
    return Path(app.static_folder) / "img" / "default_logo.svg"


def logo_file_uri(app, settings: dict) -> str:
    return logo_file_path(app, settings).resolve().as_uri()


def build_receipt_context(receipt, settings: dict, logo_src: str,
                          print_mode: bool = False, auto_print: bool = False) -> dict:
    row = dict(receipt)
    generated_on = datetime.now().strftime("%d-%m-%Y %I:%M %p")
    return {
        "receipt": row,
        "s": settings,
        "amount_figures": format_indian_rupees(row["amount_paise"]),
        "amount_words": amount_in_words(row["amount_paise"]),
        "date_display": format_date_display(row["donation_date"]),
        "declaration": fill_placeholders(settings.get("declaration_text", ""), settings),
        "logo_src": logo_src,
        "print_mode": print_mode,
        "auto_print": auto_print,
        "generated_on": generated_on,
    }


def generate_receipt_pdf(app, db: sqlite3.Connection, receipt_id: int,
                         force: bool = False) -> Path | None:
    """Create the PDF for a receipt if missing (or when force=True)."""
    row = db.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    if row is None:
        return None
    receipts_dir = Path(app.config["RECEIPTS_DIR"])
    receipts_dir.mkdir(parents=True, exist_ok=True)
    out_path = receipts_dir / f"{row['receipt_no']}.pdf"
    if out_path.is_file() and not force:
        return out_path

    # Import lazily: WeasyPrint is heavy and not needed for every request.
    from weasyprint import HTML

    settings = get_settings(db)
    context = build_receipt_context(
        row, settings, logo_src=logo_file_uri(app, settings), print_mode=False
    )
    with app.app_context():
        html = render_template("receipt_pdf.html", **context)

    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".receipt-", suffix=".pdf", dir=str(receipts_dir)
    )
    os.close(tmp_fd)
    try:
        HTML(string=html, base_url=str(app.root_path)).write_pdf(tmp_name)
        os.replace(tmp_name, out_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

    db.execute(
        "UPDATE receipts SET pdf_path = ? WHERE id = ?",
        (out_path.name, receipt_id),
    )
    return out_path
