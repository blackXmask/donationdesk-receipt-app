import re
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402

ADMIN_PASSWORD = "TestAdmin@12345"
CSRF_RE = re.compile(r'name="_csrf" value="([^"]+)"')


def csrf_from(html: str) -> str:
    match = CSRF_RE.search(html)
    assert match, "CSRF token not found in page"
    return match.group(1)


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "ADMIN_USERNAME": "admin",
            "ADMIN_PASSWORD": ADMIN_PASSWORD,
        },
        instance_path=str(tmp_path / "instance"),
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username="admin", password=ADMIN_PASSWORD):
    response = client.get("/login")
    token = csrf_from(response.get_data(as_text=True))
    response = client.post(
        "/login",
        data={"username": username, "password": password, "_csrf": token},
    )
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    return response


def csrf_token(client, path="/receipts/new"):
    response = client.get(path)
    assert response.status_code == 200
    return csrf_from(response.get_data(as_text=True))


def logout(client):
    token = csrf_from(client.get("/").get_data(as_text=True))
    response = client.post("/logout", data={"_csrf": token})
    assert response.status_code == 302


def receipt_payload(token, **overrides):
    data = {
        "_csrf": token,
        "donor_name": "Rohan Mehta",
        "amount": "25000.50",
        "donation_date": date.today().isoformat(),
        "donor_address": "101, Sea View Apartments, Bandra West, Mumbai 400050",
        "pan": "ABCDE1234F",
        "mobile": "9876543210",
        "email": "rohan@example.com",
        "mode_id": "1",
        "category_id": "1",
        "txn_ref": "UTR123456789",
    }
    data.update({k: str(v) for k, v in overrides.items()})
    return data


def create_receipt_http(client, **overrides):
    token = csrf_token(client, "/receipts/new")
    response = client.post(
        "/receipts/new", data=receipt_payload(token, **overrides)
    )
    assert response.status_code == 302, response.get_data(as_text=True)[:1000]
    location = response.headers["Location"]
    match = re.search(r"/receipts/(\d+)", location)
    assert match, location
    return int(match.group(1))
