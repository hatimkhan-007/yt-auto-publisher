import io

from app.extensions import db
from app.models import Video
from tests.conftest import fake_image, fake_video, register


def test_upload_video_and_preview(make_video, user_client, app):
    response = make_video()
    assert response.status_code == 302
    page = user_client.get(response.headers["Location"])
    assert b"Summer Shoes Promo" in page.data
    assert b"<video" in page.data
    with app.app_context():
        video = db.session.scalar(db.select(Video))
        assert video.privacy_status == "public"
        assert video.size_bytes == 2048
        assert user_client.get(f"/media/{video.storage_key}").status_code == 200


def test_upload_requires_valid_file_and_title(user_client):
    no_file = user_client.post("/videos/upload", data={"title": "X"},
                               content_type="multipart/form-data")
    assert no_file.status_code == 400 and b"Choose a video file" in no_file.data
    bad_type = user_client.post("/videos/upload", content_type="multipart/form-data", data={
        "title": "X", "video": (io.BytesIO(b"x"), "notes.txt")})
    assert b"Unsupported video format" in bad_type.data
    no_title = user_client.post("/videos/upload", content_type="multipart/form-data",
                                data={"video": fake_video()})
    assert b"Title is required" in no_title.data


def test_thumbnail_validation(user_client):
    response = user_client.post("/videos/upload", content_type="multipart/form-data", data={
        "title": "X", "video": fake_video(),
        "thumbnail": (io.BytesIO(b"\x00" * (3 * 1024 * 1024)), "big.jpg")})
    assert response.status_code == 400 and b"2 MB" in response.data


def test_title_falls_back_to_project_details(user_client, app):
    user_client.post("/projects/new", data={"name": "Bags", "product_title": "Leather Bag",
                                            "description": "Handmade", "tags": "bag"})
    user_client.post("/videos/upload", content_type="multipart/form-data", data={
        "video": fake_video(), "project_id": "1"})
    with app.app_context():
        video = db.session.scalar(db.select(Video))
        assert (video.title, video.description, video.tags) == ("Leather Bag", "Handmade", "bag")
        assert video.project_id == 1


def test_edit_video_metadata_and_thumbnail(make_video, user_client, app):
    make_video()
    user_client.post("/videos/1/edit", content_type="multipart/form-data", data={
        "title": "New title", "privacy_status": "unlisted", "tags": "a, b",
        "thumbnail": fake_image("thumb.jpg")})
    with app.app_context():
        video = db.session.get(Video, 1)
        assert video.title == "New title" and video.privacy_status == "unlisted"
        assert video.thumbnail_key.endswith(".jpg")


def test_delete_video_removes_record(make_video, user_client, app):
    make_video()
    user_client.post("/videos/1/delete")
    with app.app_context():
        assert db.session.get(Video, 1) is None


def test_videos_are_isolated_between_users(make_video, user_client):
    make_video()
    user_client.post("/auth/logout")
    register(user_client, email="other@example.com")
    assert user_client.get("/videos/1").status_code == 404
    assert user_client.post("/videos/1/delete").status_code == 404
