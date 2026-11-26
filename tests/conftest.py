"""Shared pytest fixtures."""
import io
from datetime import timedelta

import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models import User, YouTubeAccount
from app.services.crypto import encrypt_json
from app.utils import utc_to_local, utcnow


@pytest.fixture
def app(tmp_path):
    class Config(TestConfig):
        LOCAL_STORAGE_PATH = str(tmp_path / "storage")

    app = create_app(Config)
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def register(client, email="seller@example.com", password="password123"):
    return client.post("/auth/register", data={
        "email": email, "password": password, "confirm_password": password,
        "timezone": "Asia/Karachi"}, follow_redirects=True)


@pytest.fixture
def user_client(client):
    register(client)
    return client


@pytest.fixture
def connect_youtube(app):
    """Attach a fake connected YouTube account to the registered user."""
    def _connect(email="seller@example.com"):
        with app.app_context():
            user = db.session.scalar(db.select(User).filter_by(email=email))
            db.session.add(YouTubeAccount(
                user_id=user.id, channel_id="UC123", channel_title="Test Channel",
                token_encrypted=encrypt_json({
                    "token": "t", "refresh_token": "r", "client_id": "c",
                    "client_secret": "s", "token_uri": "https://oauth2.googleapis.com/token"})))
            db.session.commit()
    return _connect


def fake_video(name="promo.mp4", size=2048):
    return (io.BytesIO(b"\x00" * size), name)


def fake_image(name="front.jpg"):
    return (io.BytesIO(b"\xff\xd8\xff\xe0jpegdata"), name)


@pytest.fixture
def make_video(user_client):
    def _make(title="Summer Shoes Promo", **extra):
        data = {"video": fake_video(), "title": title, "privacy_status": "public", **extra}
        return user_client.post("/videos/upload", data=data,
                                content_type="multipart/form-data", follow_redirects=False)
    return _make


def local_input(minutes_from_now: int, tz="Asia/Karachi") -> str:
    """A datetime-local string in the user's timezone, relative to now."""
    return utc_to_local(utcnow() + timedelta(minutes=minutes_from_now), tz).strftime("%Y-%m-%dT%H:%M")
