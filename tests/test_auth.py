from app.extensions import db
from app.models import User
from tests.conftest import register


def test_register_creates_user_and_logs_in(client, app):
    response = register(client)
    assert response.status_code == 200
    assert b"Dashboard" in response.data
    with app.app_context():
        user = db.session.scalar(db.select(User))
        assert user.email == "seller@example.com"
        assert user.timezone == "Asia/Karachi"
        assert user.password_hash != "password123"


def test_register_rejects_duplicate_email_and_short_password(client):
    register(client)
    client.post("/auth/logout")
    duplicate = register(client)
    assert b"already exists" in duplicate.data
    short = client.post("/auth/register", data={
        "email": "new@example.com", "password": "short", "confirm_password": "short"})
    assert short.status_code == 400
    assert b"at least 8 characters" in short.data


def test_login_logout_flow(client):
    register(client)
    client.post("/auth/logout")
    bad = client.post("/auth/login", data={"email": "seller@example.com", "password": "wrong"})
    assert bad.status_code == 401
    good = client.post("/auth/login", data={"email": "seller@example.com",
                                            "password": "password123"})
    assert good.status_code == 302


def test_protected_pages_require_login(client):
    for url in ("/", "/projects/", "/videos/", "/schedule/", "/youtube/"):
        response = client.get(url)
        assert response.status_code == 302
        assert "/auth/login" in response.headers["Location"]


def test_login_does_not_redirect_to_external_sites(client):
    register(client)
    client.post("/auth/logout")
    response = client.post("/auth/login?next=//evil.example.com",
                           data={"email": "seller@example.com", "password": "password123"})
    assert response.headers["Location"] == "/"
