from app.extensions import db
from app.models import PostStatus, ScheduledPost, YouTubeAccount
from app.services import youtube
from tests.conftest import local_input


def test_connect_redirects_to_google_with_offline_access(user_client):
    response = user_client.get("/youtube/connect")
    assert response.status_code == 302
    location = response.headers["Location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/auth")
    assert "access_type=offline" in location and "prompt=consent" in location
    assert "youtube.upload" in location and "code_challenge" in location


def test_callback_rejects_mismatched_state(user_client):
    user_client.get("/youtube/connect")
    response = user_client.get("/youtube/callback?state=forged&code=abc", follow_redirects=True)
    assert b"invalid or expired" in response.data


def test_callback_stores_encrypted_credentials(user_client, app, monkeypatch):
    user_client.get("/youtube/connect")
    with user_client.session_transaction() as session:
        state = session["oauth_state"]

    monkeypatch.setattr(youtube, "exchange_code", lambda *a: {
        "token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s",
        "token_uri": youtube.TOKEN_URI})
    monkeypatch.setattr(youtube, "credentials_from_info", lambda info: object())
    monkeypatch.setattr(youtube, "fetch_channel", lambda creds: ("UC999", "My Shop"))

    response = user_client.get(f"/youtube/callback?state={state}&code=abc", follow_redirects=True)
    assert b"My Shop" in response.data
    with app.app_context():
        account = db.session.scalar(db.select(YouTubeAccount))
        assert account.channel_id == "UC999"
        assert "refresh_token" not in account.token_encrypted  # stored encrypted


def test_denied_consent_is_handled(user_client):
    user_client.get("/youtube/connect")
    response = user_client.get("/youtube/callback?error=access_denied", follow_redirects=True)
    assert b"cancelled or denied" in response.data


def test_disconnect_pauses_scheduled_posts(make_video, user_client, connect_youtube, app,
                                           monkeypatch):
    monkeypatch.setattr(youtube, "revoke", lambda info: None)
    make_video()
    connect_youtube()
    user_client.post("/schedule/video/1", data={"scheduled_at": local_input(60)})
    user_client.post("/youtube/disconnect")
    with app.app_context():
        assert db.session.scalar(db.select(YouTubeAccount)) is None
        post = db.session.get(ScheduledPost, 1)
        assert post.status == PostStatus.FAILED and "disconnected" in post.error_message
