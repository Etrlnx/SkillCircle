"""Teacher verification: the emailed code, and the ID card an admin reviews."""
import base64

import pytest

from backend import verification
from backend.models import User, db
from backend.test_api import app, signup  # noqa: F401  (app is a fixture)
from backend.test_teachers import TEACHER

CARD = base64.b64encode(b"\xff\xd8\xff fake photo").decode()


@pytest.fixture
def mail(app, tmp_path, monkeypatch):
    sent = []
    app.config.update(COLLEGE_EMAIL_DOMAINS="college.edu", ID_CARD_DIR=str(tmp_path / "cards"))
    monkeypatch.setenv("SMTP_HOST", "mail.invalid")
    monkeypatch.setattr(verification, "send_code", lambda address, code: sent.append((address, code)))
    return sent


def teacher(app, email):
    client = app.test_client()
    uid = signup(client, email, **TEACHER).json["id"]
    return client, uid


def test_code_from_a_college_address_verifies_once(app, mail):
    client, _ = teacher(app, "meena@x.in")
    for wrong in ("meena@gmail.com", "meena@evilcollege.edu", "meena@college.edu.evil.com"):
        assert client.post("/api/verification/email", json=dict(email=wrong)).status_code == 400
    assert client.post("/api/verification/email", json=dict(email="Meena@cs.college.edu")).status_code == 200
    address, code = mail[-1]
    assert client.post("/api/verification/code", json=dict(code="x")).status_code == 400
    assert client.post("/api/verification/code", json=dict(code=code)).json["verified"]
    assert client.get("/api/profile").json["teacher"]["college_domain"] == "cs.college.edu"

    other, _ = teacher(app, "copy@x.in")
    other.post("/api/verification/email", json=dict(email=address))
    assert other.post("/api/verification/code", json=dict(code=mail[-1][1])).status_code == 409


def test_five_wrong_codes_end_the_code(app, mail):
    client, _ = teacher(app, "meena@x.in")
    client.post("/api/verification/email", json=dict(email="m@college.edu"))
    for _ in range(5):
        client.post("/api/verification/code", json=dict(code="x"))
    assert client.post("/api/verification/code", json=dict(code=mail[-1][1])).status_code == 409


def test_admin_approves_a_card_and_the_image_goes(app, mail, tmp_path):
    client, uid = teacher(app, "meena@x.in")
    boss = app.test_client()
    boss_id = signup(boss, "boss@x.in").json["id"]
    with app.app_context():
        db.session.get(User, boss_id).role = "admin"
        db.session.commit()
    assert boss.post("/api/verification/id-card", json=dict(id_number="1234", image=CARD)).status_code == 403
    html = base64.b64encode(b"<script>").decode()
    assert client.post("/api/verification/id-card", json=dict(id_number="1234", image=html)).status_code == 400
    assert client.post("/api/verification/id-card", json=dict(id_number="ab 12", image=CARD)).json["pending"]

    assert client.get("/api/admin/verifications").status_code == 403
    assert client.get(f"/api/admin/verifications/{uid}/image").status_code == 403
    [row] = boss.get("/api/admin/verifications").json
    assert row["id_number"] == "AB12"
    assert boss.get(f"/api/admin/verifications/{uid}/image").mimetype == "image/jpeg"
    assert boss.post(f"/api/admin/verifications/{uid}", json=dict(approve=True)).json == []
    assert not (tmp_path / "cards" / str(uid)).exists()
    assert client.get("/api/verification").json["verified"]

    body = dict(name="Meena", languages=[dict(language="english")],
                teacher=dict(qualification="PhD", institution="Elsewhere"))
    assert not client.put("/api/profile", json=body).json["teacher"]["college_verified"]
