import io
import os
import re
import sqlite3
import threading
import zipfile
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook
from PIL import Image

from conftest import (
    ADMIN_PASSWORD, create_receipt_http, csrf_from, csrf_token, login, logout,
    receipt_payload,
)
from db import connect_db
from receipts import create_receipt


def db_rows(app, query, params=()):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(query, params).fetchall()
    finally:
        conn.close()


def receipt_numbers(app):
    return [r["receipt_no"] for r in db_rows(app, "SELECT receipt_no FROM receipts ORDER BY id")]


def test_login_required_and_csrf(client):
    response = client.get("/")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    response = client.post("/receipts/new", data={})
    assert response.status_code == 400

    response = client.post("/login", data={"username": "admin", "password": ADMIN_PASSWORD})
    assert response.status_code == 400


def test_dashboard_and_numbering_sequence(client, app):
    login(client)
    response = client.get("/")
    assert response.status_code == 200
    assert b"Dashboard" in response.data

    ids = [
        create_receipt_http(client, mode_id=1, category_id=1, donor_name="A One"),
        create_receipt_http(client, mode_id=2, category_id=1, donor_name="B Two"),
        create_receipt_http(client, mode_id=3, category_id=2, donor_name="C Three"),
        create_receipt_http(client, mode_id=1, category_id=2, donor_name="D Four"),
    ]
    assert receipt_numbers(app) == [
        "AB-DN-0001", "IB-DN-0002", "CH-CP-0003", "AB-CP-0004",
    ]
    rows = db_rows(app, "SELECT serial FROM receipts ORDER BY serial")
    assert [r["serial"] for r in rows] == [1, 2, 3, 4]
    assert db_rows(app, "SELECT last_serial FROM counters WHERE id=1")[0][0] == 4

    detail = client.get(f"/receipts/{ids[0]}")
    assert detail.status_code == 200
    body = detail.get_data(as_text=True)
    assert "AB-DN-0001" in body
    assert "A One" in body

    pdfs = sorted((app.config["RECEIPTS_DIR"] and __import__("pathlib").Path(app.config["RECEIPTS_DIR"])).glob("*.pdf"))
    assert len(pdfs) == 4
    for pdf in pdfs:
        data = pdf.read_bytes()
        assert data.startswith(b"%PDF")
        assert len(data) > 5000

    dashboard = client.get("/")
    assert b"AB-CP-0004" in dashboard.data


def test_validation_does_not_consume_serial(client, app):
    login(client)
    token = csrf_token(client, "/receipts/new")
    response = client.post("/receipts/new", data=receipt_payload(token, pan="BADPAN"))
    assert response.status_code == 200
    assert b"valid PAN" in response.data
    assert db_rows(app, "SELECT COUNT(*) FROM receipts")[0][0] == 0
    assert db_rows(app, "SELECT last_serial FROM counters WHERE id=1")[0][0] == 0

    future = (date.today() + timedelta(days=1)).isoformat()
    response = client.post("/receipts/new", data=receipt_payload(token, donation_date=future))
    assert response.status_code == 200
    assert b"future" in response.data

    response = client.post("/receipts/new", data=receipt_payload(token, amount="0"))
    assert response.status_code == 200
    assert b"greater than zero" in response.data
    assert db_rows(app, "SELECT last_serial FROM counters WHERE id=1")[0][0] == 0

    create_receipt_http(client)
    assert receipt_numbers(app) == ["AB-DN-0001"]


def test_pdf_download_print_and_regenerate(client, app):
    login(client)
    rid = create_receipt_http(client)
    pdf_url = f"/receipts/{rid}/pdf"

    response = client.get(pdf_url + "?download=1")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF")
    assert "attachment" in response.headers["Content-Disposition"]
    assert "AB-DN-0001.pdf" in response.headers["Content-Disposition"]

    response = client.get(pdf_url + "?download=0")
    assert response.status_code == 200
    assert "inline" in response.headers["Content-Disposition"]

    response = client.get(f"/receipts/{rid}/print")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "AB-DN-0001" in html
    assert "Print / Save as PDF" in html
    assert "Rohan Mehta" in html
    assert "₹ 25,000.50" in html
    assert "Rupees Twenty-Five Thousand and Fifty Paise Only" in html
    assert "80G" in html

    token = csrf_token(client, f"/receipts/{rid}")
    response = client.post(f"/receipts/{rid}/regenerate", data={"_csrf": token})
    assert response.status_code == 302
    assert "regenerated" in client.get(f"/receipts/{rid}").get_data(as_text=True)


def test_search_filters_and_excel_export(client, app):
    login(client)
    today = date.today()
    older = (today - timedelta(days=10)).isoformat()
    oldest = (today - timedelta(days=20)).isoformat()
    create_receipt_http(client, donor_name="Rohan Mehta", pan="ABCDE1234F",
                        mode_id=1, category_id=1, amount="1000", donation_date=today.isoformat())
    create_receipt_http(client, donor_name="Priya Nair", pan="PQRST5678L",
                        mode_id=2, category_id=2, amount="5000.50", donation_date=older)
    create_receipt_http(client, donor_name="Kabir Shah", pan="KLMNO9012P",
                        mode_id=1, category_id=2, amount="750", donation_date=oldest)

    def get(path):
        r = client.get(path)
        assert r.status_code == 200
        return r.get_data(as_text=True)

    body = get("/receipts?q=Priya")
    assert "Priya Nair" in body and "Kabir Shah" not in body
    assert "IB-CP-0002" in body

    body = get("/receipts?q=KLMNO9012P")
    assert "Kabir Shah" in body and "Rohan Mehta" not in body

    body = get("/receipts?q=AB-CP-0003")
    assert "AB-CP-0003" in body and "AB-DN-0001" not in body

    body = get("/receipts?mode=2")
    assert "IB-CP-0002" in body and "AB-DN-0001" not in body

    body = get("/receipts?category=2")
    assert "IB-CP-0002" in body and "AB-CP-0003" in body and "AB-DN-0001" not in body

    body = get(f"/receipts?date_from={older}&date_to={older}")
    assert "Priya Nair" in body and "Kabir Shah" not in body and "Rohan Mehta" not in body

    response = client.get("/receipts/export.xlsx?mode=2")
    assert response.status_code == 200
    assert response.mimetype.endswith("spreadsheetml.sheet")
    assert "attachment" in response.headers["Content-Disposition"]
    wb = load_workbook(io.BytesIO(response.data))
    assert wb.sheetnames == ["Receipts", "Summary"]
    ws = wb["Receipts"]
    assert ws["A1"].value == "Donation Receipts Register"
    headers = [ws.cell(row=4, column=c).value for c in range(1, 14)]
    assert headers[0] == "Receipt No." and headers[7] == "Amount (INR)"
    assert ws["A5"].value == "IB-CP-0002"
    assert ws["C5"].value == "Priya Nair"
    assert ws["H5"].value == 5000.5
    assert ws["A6"].value == "TOTAL"
    summary = wb["Summary"]
    summary_values = [c.value for row in summary.iter_rows() for c in row if c.value]
    assert "IDFC Bank" in summary_values and "Corpus Donation" in summary_values

    all_export = client.get("/receipts/export.xlsx?sort=oldest")
    wb_all = load_workbook(io.BytesIO(all_export.data))
    ws_all = wb_all["Receipts"]
    assert [ws_all[f"A{r}"].value for r in (5, 6, 7)] == [
        "AB-DN-0001", "IB-CP-0002", "AB-CP-0003",
    ]
    assert ws_all["A8"].value == "TOTAL"


def test_staff_login_and_permissions(client, app):
    login(client)
    token = csrf_token(client, "/users")
    response = client.post("/users", data={
        "_csrf": token, "username": "priya", "display_name": "Priya Nair",
        "role": "staff", "password": "StaffPass@123",
    })
    assert response.status_code == 302
    logout(client)
    login(client, "priya", "StaffPass@123")

    assert client.get("/").status_code == 200
    assert client.get("/receipts").status_code == 200
    assert client.get("/receipts/new").status_code == 200
    for admin_url in ("/settings", "/settings/codes", "/users", "/backup"):
        assert client.get(admin_url).status_code == 403, admin_url
    rid = create_receipt_http(client, donor_name="Staff Created")
    assert rid == 1
    assert client.get(f"/receipts/{rid}/pdf").status_code == 200

    staff_token = csrf_from(client.get("/").get_data(as_text=True))
    response = client.post("/users", data={"_csrf": staff_token})
    assert response.status_code == 403


def test_cannot_deactivate_self_or_last_admin(client, app):
    login(client)
    token = csrf_token(client, "/users")
    response = client.post("/users/1/toggle", data={"_csrf": token})
    assert response.status_code == 302
    page = client.get("/users").get_data(as_text=True)
    assert "cannot deactivate your own account" in page
    assert db_rows(app, "SELECT active FROM users WHERE id=1")[0][0] == 1


def test_login_throttle(client, app):
    login(client)
    token = csrf_token(client, "/users")
    client.post("/users", data={
        "_csrf": token, "username": "locky", "display_name": "Lock Test",
        "role": "staff", "password": "CorrectPass@123",
    })
    logout(client)
    for _ in range(5):
        page = client.get("/login")
        token = csrf_from(page.get_data(as_text=True))
        response = client.post("/login", data={
            "username": "locky", "password": "wrong", "_csrf": token,
        })
        assert response.status_code == 200
    page = client.get("/login")
    token = csrf_from(page.get_data(as_text=True))
    response = client.post("/login", data={
        "username": "locky", "password": "CorrectPass@123", "_csrf": token,
    })
    assert response.status_code == 200
    assert b"Too many failed attempts" in response.data
    # Clear lock entry for this test key so nothing leaks to other tests.
    from app import _login_attempts
    _login_attempts.clear()


def test_codes_can_be_added_and_numbering_continues(client, app):
    login(client)
    assert receipt_numbers(app) == []
    create_receipt_http(client, mode_id=1, category_id=1)
    assert receipt_numbers(app) == ["AB-DN-0001"]

    token = csrf_token(client, "/settings/codes")
    response = client.post("/settings/modes/add", data={
        "_csrf": token, "code": "HD", "name": "HDFC Bank", "sort_order": "4", "active": "1",
    })
    assert response.status_code == 302
    response = client.post("/settings/categories/add", data={
        "_csrf": token, "code": "BF", "name": "Building Fund", "sort_order": "3", "active": "1",
    })
    assert response.status_code == 302
    page = client.get("/settings/codes").get_data(as_text=True)
    assert "HD" in page and "HDFC Bank" in page and "Building Fund" in page

    hd_id = db_rows(app, "SELECT id FROM receipt_modes WHERE code='HD'")[0][0]
    bf_id = db_rows(app, "SELECT id FROM donation_categories WHERE code='BF'")[0][0]
    rid = create_receipt_http(client, mode_id=hd_id, category_id=bf_id)
    assert receipt_numbers(app) == ["AB-DN-0001", "HD-BF-0002"]

    # Duplicate code rejected
    response = client.post("/settings/modes/add", data={
        "_csrf": token, "code": "HD", "name": "Duplicate", "sort_order": "9", "active": "1",
    })
    assert response.status_code == 302
    assert db_rows(app, "SELECT COUNT(*) FROM receipt_modes WHERE code='HD'")[0][0] == 1

    # Deactivate a mode; it disappears from the new-receipt form but stays in filters
    ib_id = db_rows(app, "SELECT id FROM receipt_modes WHERE code='IB'")[0][0]
    response = client.post(f"/settings/modes/{ib_id}/update", data={
        "_csrf": token, "code": "IB", "name": "IDFC Bank", "sort_order": "2",
    })
    assert response.status_code == 302
    html = client.get("/receipts/new").get_data(as_text=True)
    assert 'value="IB"' not in html
    assert db_rows(app, "SELECT active FROM receipt_modes WHERE id=?", (ib_id,))[0][0] == 0
    assert client.get(f"/receipts/{rid}").status_code == 200

    # New code keeps global serial moving and shows in receipt
    rid2 = create_receipt_http(client, mode_id=hd_id, category_id=1)
    detail = client.get(f"/receipts/{rid2}").get_data(as_text=True)
    assert "HD-DN-0003" in detail


def test_settings_update_logo_colours_and_template(client, app):
    login(client)
    token = csrf_token(client, "/settings")
    image = Image.new("RGB", (80, 80), (15, 92, 90))
    logo = io.BytesIO()
    image.save(logo, format="PNG")
    logo.seek(0)
    data = {
        "_csrf": token,
        "org_name": "Helping Hands Foundation",
        "org_address": "45, MG Road, Pune, Maharashtra 411001",
        "org_pan": "AAATH9876H",
        "org_email": "care@helpinghands.org",
        "org_phone": "+91 20 1234 5678",
        "org_80g_number": "AAATH9876HF20241",
        "org_80g_valid_until": "31-03-2029",
        "signatory_name": "Meera Joshi",
        "signatory_designation": "Trustee",
        "receipt_title": "Contribution Receipt",
        "declaration_text": "Donation to {org_name} (PAN {org_pan}) qualifies under Section 80G.",
        "footer_note": "Thank you for walking with us.",
        "primary_color": "#123456",
        "accent_color": "#ab12cd",
        "template_style": "modern",
        "logo": (logo, "logo.png"),
    }
    response = client.post("/settings", data=data, content_type="multipart/form-data")
    assert response.status_code == 302
    settings = {r["key"]: r["value"] for r in db_rows(app, "SELECT key, value FROM settings")}
    assert settings["org_name"] == "Helping Hands Foundation"
    assert settings["logo_filename"].startswith("logo_")
    assert settings["template_style"] == "modern"

    logo_response = client.get("/branding/logo")
    assert logo_response.status_code == 200
    assert logo_response.mimetype == "image/png"
    assert logo_response.data.startswith(b"\x89PNG")

    rid = create_receipt_http(client)
    print_html = client.get(f"/receipts/{rid}/print").get_data(as_text=True)
    assert "Helping Hands Foundation" in print_html
    assert "Contribution Receipt" in print_html
    assert "style-modern" in print_html
    assert "Meera Joshi" in print_html
    assert "(PAN AAATH9876H) qualifies under Section 80G" in print_html
    assert "₹ 25,000.50" in print_html
    pdf = client.get(f"/receipts/{rid}/pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")

    # Invalid colour is rejected and does not overwrite good settings
    bad = dict(data)
    bad.pop("logo")
    bad["primary_color"] = "red"
    response = client.post("/settings", data=bad, content_type="multipart/form-data")
    assert response.status_code == 200
    assert b"6-digit hex colour" in response.data
    settings = {r["key"]: r["value"] for r in db_rows(app, "SELECT key, value FROM settings")}
    assert settings["primary_color"] == "#123456"

    # Remove logo -> default logo served again
    remove = dict(data)
    remove.pop("logo")
    remove["remove_logo"] = "1"
    response = client.post("/settings", data=remove, content_type="multipart/form-data")
    assert response.status_code == 302
    settings = {r["key"]: r["value"] for r in db_rows(app, "SELECT key, value FROM settings")}
    assert settings["logo_filename"] == ""
    assert client.get("/branding/logo").mimetype == "image/svg+xml"


def test_backup_download_and_restore(client, app):
    login(client)
    create_receipt_http(client, donor_name="Before Backup")
    token = csrf_token(client, "/backup")
    response = client.post("/backup/create", data={"_csrf": token})
    assert response.status_code == 302
    page = client.get("/backup").get_data(as_text=True)
    match = re.search(r'href="(/backup/download/[^"]+)"', page)
    assert match, page
    download = client.get(match.group(1))
    assert download.status_code == 200
    assert download.mimetype == "application/zip"
    zip_bytes = download.data
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = zf.namelist()
        assert "receipts.db" in names
        assert "manifest.json" in names
        assert any(n.startswith("receipts/") and n.endswith("AB-DN-0001.pdf") for n in names)

    create_receipt_http(client, donor_name="After Backup")
    assert receipt_numbers(app) == ["AB-DN-0001", "AB-DN-0002"]

    token = csrf_token(client, "/backup")
    response = client.post(
        "/backup/restore",
        data={"_csrf": token, "backup_file": (io.BytesIO(zip_bytes), "backup.zip")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert client.get("/").status_code == 302  # session cleared

    login(client)
    page = client.get("/receipts").get_data(as_text=True)
    assert "AB-DN-0001" in page
    assert "AB-DN-0002" not in page
    assert "After Backup" not in page

    # Numbering resumes from the restored counter without a gap or duplicate
    create_receipt_http(client, donor_name="After Restore")
    assert receipt_numbers(app) == ["AB-DN-0001", "AB-DN-0002"]
    assert db_rows(app, "SELECT donor_name FROM receipts ORDER BY id")[-1][0] == "After Restore"


def test_restore_rejects_bad_archives(client, app, tmp_path):
    login(client)
    create_receipt_http(client)
    token = csrf_token(client, "/backup")

    response = client.post(
        "/backup/restore",
        data={"_csrf": token, "backup_file": (io.BytesIO(b"not a zip"), "bad.zip")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Restore failed" in response.data
    assert receipt_numbers(app) == ["AB-DN-0001"]

    # Zip-slip attempt
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("receipts.db", b"x")
        zf.writestr("../evil.txt", b"evil")
    bad_zip.seek(0)
    token = csrf_token(client, "/backup")
    response = client.post(
        "/backup/restore",
        data={"_csrf": token, "backup_file": (bad_zip, "evil.zip")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"unsafe path" in response.data
    assert not (tmp_path.parent / "evil.txt").exists()
    assert receipt_numbers(app) == ["AB-DN-0001"]


def test_concurrent_receipt_creation_is_unique_and_sequential(app):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    mode_id = conn.execute("SELECT id FROM receipt_modes WHERE code='AB'").fetchone()["id"]
    cat_id = conn.execute("SELECT id FROM donation_categories WHERE code='DN'").fetchone()["id"]
    conn.close()

    workers = 16
    barrier = threading.Barrier(workers)
    results = []
    errors = []
    lock = threading.Lock()

    def worker(index):
        connection = connect_db(app.config["DATABASE"])
        try:
            data = {
                "mode_id": mode_id,
                "category_id": cat_id,
                "donor_name": f"Concurrent Donor {index}",
                "donor_address": "Somewhere in India",
                "pan": "ABCDE1234F",
                "mobile": "9876543210",
                "email": f"donor{index}@example.com",
                "amount_paise": 10000 + index,
                "donation_date": date.today().isoformat(),
                "txn_ref": "",
            }
            barrier.wait(timeout=10)
            receipt_id, receipt_no = create_receipt(connection, data, 1)
            with lock:
                results.append((receipt_id, receipt_no))
        except Exception as exc:  # pragma: no cover - failure diagnostics
            with lock:
                errors.append(repr(exc))
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert errors == []
    assert len(results) == workers
    numbers = sorted(no for _, no in results)
    assert numbers == [f"AB-DN-{i:04d}" for i in range(1, workers + 1)]
    serials = [r["serial"] for r in db_rows(app, "SELECT serial FROM receipts ORDER BY serial")]
    assert serials == list(range(1, workers + 1))
    assert db_rows(app, "SELECT last_serial FROM counters WHERE id=1")[0][0] == workers
    assert len(set(numbers)) == workers


def _png_bytes(colour=(15, 92, 90), size=(64, 64)):
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def test_profile_avatar_upload_display_and_remove(client, app):
    login(client)
    page = client.get("/account").get_data(as_text=True)
    assert "My Profile" in page
    assert "aria-controls=\"adminNav\"" in page
    assert "data-account-open" in page

    token = csrf_from(page)
    response = client.post(
        "/account",
        data={
            "_csrf": token,
            "display_name": "Asha Admin",
            "avatar": (io.BytesIO(_png_bytes()), "photo.png"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302
    row = db_rows(app, "SELECT display_name, avatar_filename FROM users WHERE id=1")[0]
    assert row["display_name"] == "Asha Admin"
    assert row["avatar_filename"].startswith("avatar1_")
    avatar_path = app.config["AVATARS_DIR"] + "/" + row["avatar_filename"]
    assert Image.open(avatar_path).size == (64, 64)

    avatar_response = client.get("/users/1/avatar")
    assert avatar_response.status_code == 200
    assert avatar_response.mimetype == "image/png"
    assert avatar_response.data == open(avatar_path, "rb").read()

    dashboard = client.get("/").get_data(as_text=True)
    assert "Asha Admin" in dashboard
    assert "/users/1/avatar" in dashboard

    # Invalid uploads are rejected without changing the stored photo.
    token = csrf_from(client.get("/account").get_data(as_text=True))
    response = client.post(
        "/account",
        data={
            "_csrf": token,
            "display_name": "Asha Admin",
            "avatar": (io.BytesIO(b"not an image"), "bad.png"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert "valid PNG, JPG or WebP" in response.get_data(as_text=True)
    assert db_rows(app, "SELECT avatar_filename FROM users WHERE id=1")[0][0] == row["avatar_filename"]

    # Removing the photo falls back to initials and deletes the old file.
    token = csrf_from(client.get("/account").get_data(as_text=True))
    response = client.post(
        "/account",
        data={"_csrf": token, "display_name": "Asha Admin", "remove_avatar": "1"},
    )
    assert response.status_code == 302
    assert db_rows(app, "SELECT avatar_filename FROM users WHERE id=1")[0][0] == ""
    assert not os.path.exists(avatar_path)
    assert client.get("/users/1/avatar").status_code == 404


def test_profile_accessible_to_staff_and_avatar_requires_login(client):
    assert client.get("/account").status_code == 302
    assert client.get("/users/1/avatar").status_code == 302
    login(client)
    token = csrf_token(client, "/users")
    client.post("/users", data={
        "_csrf": token, "username": "priya", "display_name": "Priya Nair",
        "role": "staff", "password": "StaffPass@123",
    })
    logout(client)
    login(client, "priya", "StaffPass@123")
    assert client.get("/account").status_code == 200
    page = client.get("/").get_data(as_text=True)
    assert "aria-controls=\"adminNav\"" not in page
    assert "My profile" in page


def test_login_page_features_and_security_content(client):
    response = client.get("/login")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for phrase in (
        "DonationDesk", "Welcome back", "AB-DN-0001",
        "Automatic, gap-free receipt numbering",
        "Print-ready 80G PDF receipts",
        "Searchable donation register",
        "Excel exports",
        "Backup &amp; recovery",
        "Session authentication",
        "Password hashing",
        "CSRF protection",
        'data-toggle-password="#password"',
        'name="username"', 'name="password"', 'name="_csrf"',
        'name="next"', 'action="/login"',
    ):
        assert phrase in html, phrase
    token = csrf_from(html)
    response = client.post(
        "/login",
        data={"username": "admin", "password": "wrong-password", "_csrf": token},
    )
    assert response.status_code == 200
    failed_html = response.get_data(as_text=True)
    assert "Invalid username or password." in failed_html
    assert 'value="admin"' in failed_html
