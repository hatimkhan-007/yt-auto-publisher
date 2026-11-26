import pytest

from app.extensions import db
from app.models import PostStatus, ScheduledPost, User, YouTubeAccount
from app.services import scheduler, youtube
from app.services.crypto import decrypt_json, encrypt_json
from app.utils import utcnow
from datetime import timedelta
from tests.conftest import local_input


@pytest.fixture
def due_post(make_video, user_client, connect_youtube, app):
    """A scheduled post whose time has already arrived."""
    make_video()
    connect_youtube()
    user_client.post("/schedule/video/1", data={"scheduled_at": local_input(60)})
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        post.scheduled_at = utcnow() - timedelta(minutes=1)
        db.session.commit()


class FakeCreds:
    def to_json(self):
        return '{"token": "refreshed", "refresh_token": "r"}'


def patch_youtube(monkeypatch, upload):
    monkeypatch.setattr(youtube, "credentials_from_info", lambda info: FakeCreds())
    monkeypatch.setattr(youtube, "upload_video", upload)


def test_due_post_is_published_automatically(due_post, app, monkeypatch):
    seen = {}

    def upload(creds, path, meta, thumb):
        seen.update(path=path, title=meta.title, privacy=meta.privacy_status)
        return "abc123XYZ"

    patch_youtube(monkeypatch, upload)
    assert scheduler.run_due_posts(app) == 1
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        assert post.status == PostStatus.PUBLISHED
        assert post.youtube_url == "https://www.youtube.com/watch?v=abc123XYZ"
        assert post.published_at is not None and post.attempts == 1
        # refreshed tokens are stored encrypted
        account = db.session.scalar(db.select(YouTubeAccount))
        assert decrypt_json(account.token_encrypted)["token"] == "refreshed"
    assert seen["title"] == "Summer Shoes Promo" and seen["privacy"] == "public"


def test_failed_upload_is_recorded_and_not_repeated(due_post, app, monkeypatch):
    def upload(*args):
        raise youtube.YouTubeError("quotaExceeded")

    patch_youtube(monkeypatch, upload)
    scheduler.run_due_posts(app)
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        assert post.status == PostStatus.FAILED and "quotaExceeded" in post.error_message
    assert scheduler.run_due_posts(app) == 0  # failed posts are not picked up again


def test_future_posts_are_not_published(make_video, user_client, connect_youtube, app, monkeypatch):
    make_video()
    connect_youtube()
    user_client.post("/schedule/video/1", data={"scheduled_at": local_input(90)})
    patch_youtube(monkeypatch, lambda *a: pytest.fail("must not upload early"))
    assert scheduler.run_due_posts(app) == 0


def test_claim_is_atomic(due_post, app):
    with app.app_context():
        assert scheduler.claim_post(1) is True
        assert scheduler.claim_post(1) is False  # a second worker cannot claim it


def test_missing_account_marks_post_failed(due_post, app, monkeypatch):
    with app.app_context():
        db.session.delete(db.session.scalar(db.select(YouTubeAccount)))
        db.session.commit()
    patch_youtube(monkeypatch, lambda *a: "x")
    scheduler.run_due_posts(app)
    with app.app_context():
        assert "No YouTube account" in db.session.get(ScheduledPost, 1).error_message


def test_stuck_pending_posts_are_recovered(due_post, app):
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        post.status, post.started_at = PostStatus.PENDING, utcnow() - timedelta(hours=3)
        db.session.commit()
    assert scheduler.recover_stuck_posts(app) == 1
    with app.app_context():
        assert db.session.get(ScheduledPost, 1).status == PostStatus.FAILED


def test_token_encryption_roundtrip(app):
    with app.app_context():
        token = encrypt_json({"refresh_token": "secret-value"})
        assert "secret-value" not in token
        assert decrypt_json(token) == {"refresh_token": "secret-value"}
        with pytest.raises(ValueError):
            decrypt_json("not-a-valid-token")
