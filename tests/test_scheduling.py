from datetime import timedelta

from app.extensions import db
from app.models import PostStatus, ScheduledPost
from app.utils import utcnow
from tests.conftest import local_input


def schedule(client, minutes=60, video_id=1):
    return client.post(f"/schedule/video/{video_id}", data={"scheduled_at": local_input(minutes)},
                       follow_redirects=True)


def test_scheduling_requires_connected_youtube(make_video, user_client):
    make_video()
    response = schedule(user_client)
    assert b"Connect your YouTube account" in response.data


def test_schedule_converts_user_timezone_to_utc(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    schedule(user_client, minutes=120)
    with app.app_context():
        post = db.session.scalar(db.select(ScheduledPost))
        assert post.status == PostStatus.SCHEDULED
        expected = utcnow() + timedelta(minutes=120)
        assert abs((post.scheduled_at - expected).total_seconds()) < 120  # minute precision


def test_rejects_past_times_and_duplicates(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    past = schedule(user_client, minutes=-30)
    assert b"must be in the future" in past.data
    schedule(user_client)
    duplicate = schedule(user_client)
    assert b"already has an active schedule" in duplicate.data
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(ScheduledPost)) == 1


def test_edit_and_delete_scheduled_post(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    schedule(user_client, minutes=60)
    user_client.post("/schedule/1/edit", data={"scheduled_at": local_input(300)})
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        assert post.scheduled_at > utcnow() + timedelta(minutes=240)
    user_client.post("/schedule/1/delete")
    with app.app_context():
        assert db.session.get(ScheduledPost, 1) is None


def test_pending_post_cannot_be_deleted_or_edited(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    schedule(user_client)
    with app.app_context():
        db.session.get(ScheduledPost, 1).status = PostStatus.PENDING
        db.session.commit()
    user_client.post("/schedule/1/delete")
    assert user_client.get("/schedule/1/edit").status_code == 302
    with app.app_context():
        assert db.session.get(ScheduledPost, 1) is not None


def test_retry_failed_post(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    schedule(user_client)
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        post.status, post.error_message = PostStatus.FAILED, "boom"
        db.session.commit()
    user_client.post("/schedule/1/retry")
    with app.app_context():
        post = db.session.get(ScheduledPost, 1)
        assert post.status == PostStatus.SCHEDULED and post.error_message is None


def test_status_filter_and_dashboard_counts(make_video, user_client, connect_youtube, app):
    make_video()
    connect_youtube()
    schedule(user_client)
    assert b"Summer Shoes Promo" in user_client.get("/schedule/?status=scheduled").data
    assert b"No posts found" in user_client.get("/schedule/?status=failed").data
    dashboard = user_client.get("/")
    assert b"Upcoming publications" in dashboard.data
    assert b"Summer Shoes Promo" in dashboard.data
