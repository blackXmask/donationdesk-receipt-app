"""Populate a fresh demo instance with sample receipts, an Excel export and a backup.

WARNING: run this only on a fresh/demo instance. It signs in as the default
admin (admin / Admin@12345) and adds 8 demo receipts. To start clean simply
delete the ``instance/`` folder and run ``python seed_demo.py`` again.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from app import create_app

ROOT = Path(__file__).resolve().parent
CSRF_RE = re.compile(r'name="_csrf" value="([^"]+)"')

DEMO_RECEIPTS = [
    dict(days_ago=0, mode="AB", category="DN", donor_name="Rohan Mehta", amount="25000.50",
         donor_address="101, Sea View Apartments, Bandra West, Mumbai, Maharashtra 400050",
         pan="ABCDE1234F", mobile="9876543210", email="rohan.mehta@example.com",
         txn_ref="UTR426812345678"),
    dict(days_ago=13, mode="IB", category="DN", donor_name="Priya Nair", amount="100000",
         donor_address="22, Palm Grove, Indiranagar, Bengaluru, Karnataka 560038",
         pan="PQRST5678L", mobile="9845012345", email="priya.nair@example.com",
         txn_ref="NEFT202612180045"),
    dict(days_ago=34, mode="CH", category="CP", donor_name="Suresh Iyer", amount="5001",
         donor_address="7, Temple Street, Mylapore, Chennai, Tamil Nadu 600004",
         pan="KLMNO9012P", mobile="9840098400", email="suresh.iyer@example.com",
         txn_ref=""),
    dict(days_ago=49, mode="AB", category="CP", donor_name="Anjali Deshmukh", amount="250000",
         donor_address="B-402, Green Meadows, Kothrud, Pune, Maharashtra 411038",
         pan="UVWXY3456Z", mobile="9822011223", email="anjali.deshmukh@example.com",
         txn_ref="RTGS90011223344"),
    dict(days_ago=71, mode="IB", category="CP", donor_name="Farhan Qureshi", amount="15000",
         donor_address="18, Lake View Road, Kolkata, West Bengal 700029",
         pan="FGHIJ6789Q", mobile="9830098300", email="farhan.qureshi@example.com",
         txn_ref="UPI405512345678"),
    dict(days_ago=87, mode="AB", category="DN", donor_name="Lakshmi Narayanan", amount="75000",
         donor_address="3A, Anna Nagar, Coimbatore, Tamil Nadu 641018",
         pan="LMNOP2345R", mobile="9443094430", email="lakshmi.n@example.com",
         txn_ref="NEFT9988776655"),
    dict(days_ago=107, mode="CH", category="DN", donor_name="Vikram Singh", amount="11000",
         donor_address="45, Sector 21, Gurugram, Haryana 122016",
         pan="QRSTU4567V", mobile="9811098110", email="vikram.singh@example.com",
         txn_ref=""),
    dict(days_ago=120, mode="IB", category="DN", donor_name="Neha Kulkarni", amount="50000",
         donor_address="9, Shivaji Nagar, Nagpur, Maharashtra 440010",
         pan="VWXYZ7890B", mobile="9822098220", email="neha.kulkarni@example.com",
         txn_ref="UTR556677889900"),
]


def csrf_from(client, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200, (path, response.status_code)
    match = CSRF_RE.search(response.get_data(as_text=True))
    assert match, f"CSRF token not found on {path}"
    return match.group(1)


def main() -> None:
    app = create_app()
    db_path = app.config["DATABASE"]
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    existing = conn.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
    if existing:
        raise SystemExit(
            f"{existing} receipt(s) already exist in {db_path}. "
            "Delete the instance/ folder first to reseed a fresh demo."
        )
    modes = {row["code"]: row["id"] for row in conn.execute("SELECT id, code FROM receipt_modes")}
    categories = {
        row["code"]: row["id"]
        for row in conn.execute("SELECT id, code FROM donation_categories")
    }
    conn.close()

    client = app.test_client()
    token = csrf_from(client, "/login")
    response = client.post("/login", data={
        "username": "admin", "password": "Admin@12345", "_csrf": token,
    })
    assert response.status_code == 302, "Default admin login failed"

    form_token = csrf_from(client, "/receipts/new")
    created = []
    for item in DEMO_RECEIPTS:
        data = {
            "_csrf": form_token,
            "donor_name": item["donor_name"],
            "amount": item["amount"],
            "donation_date": (date.today() - timedelta(days=item["days_ago"])).isoformat(),
            "donor_address": item["donor_address"],
            "pan": item["pan"],
            "mobile": item["mobile"],
            "email": item["email"],
            "mode_id": str(modes[item["mode"]]),
            "category_id": str(categories[item["category"]]),
            "txn_ref": item["txn_ref"],
        }
        response = client.post("/receipts/new", data=data)
        assert response.status_code == 302, response.get_data(as_text=True)[:600]
        receipt_id = int(re.search(r"/receipts/(\d+)", response.headers["Location"]).group(1))
        detail = client.get(f"/receipts/{receipt_id}").get_data(as_text=True)
        receipt_no = re.search(r"(AB|IB|CH)-(DN|CP)-\d{4}", detail).group(0)
        created.append(receipt_no)
        print(f"Created {receipt_no} for {item['donor_name']}")

    sample_dir = ROOT / "sample_output"
    sample_dir.mkdir(exist_ok=True)
    for old in sample_dir.glob("*"):
        if old.is_file():
            old.unlink()
    for receipt_no in created[:4]:
        shutil.copy2(
            Path(app.config["RECEIPTS_DIR"]) / f"{receipt_no}.pdf",
            sample_dir / f"{receipt_no}.pdf",
        )
    export = client.get("/receipts/export.xlsx?sort=oldest")
    assert export.status_code == 200
    (sample_dir / "donation-receipts-sample.xlsx").write_bytes(export.data)

    backup_token = csrf_from(client, "/backup")
    response = client.post("/backup/create", data={"_csrf": backup_token})
    assert response.status_code == 302
    print("Excel export and backup created.")
    print("Sample outputs:", ", ".join(p.name for p in sorted(sample_dir.iterdir())))


if __name__ == "__main__":
    main()
