import io

from app.extensions import db
from app.models import Project
from tests.conftest import fake_image, register


def create_project(client, **overrides):
    data = {"name": "Shoes", "product_title": "Runner Pro", "description": "Fast shoes",
            "tags": "shoes, running, shoes", "angle": "Front",
            "images": [fake_image("a.jpg"), fake_image("b.png")], **overrides}
    return client.post("/projects/new", data=data, content_type="multipart/form-data",
                       follow_redirects=True)


def test_create_project_with_multiple_images(user_client, app):
    response = create_project(user_client)
    assert b"Runner Pro" in response.data
    with app.app_context():
        project = db.session.scalar(db.select(Project))
        assert len(project.images) == 2
        assert project.tags == "shoes, running"  # duplicates removed


def test_project_validation(user_client):
    response = user_client.post("/projects/new", data={"name": "", "product_title": ""})
    assert response.status_code == 400
    assert b"Project name is required" in response.data


def test_rejects_non_image_upload(user_client, app):
    create_project(user_client, images=[(io.BytesIO(b"x"), "script.exe")])
    with app.app_context():
        assert db.session.scalar(db.select(Project)).images == []


def test_edit_and_delete_project(user_client, app):
    create_project(user_client)
    user_client.post("/projects/1/edit", data={"name": "Shoes v2", "product_title": "Runner 2"})
    with app.app_context():
        assert db.session.get(Project, 1).name == "Shoes v2"
    user_client.post("/projects/1/delete")
    with app.app_context():
        assert db.session.get(Project, 1) is None


def test_users_cannot_access_each_others_projects(user_client):
    create_project(user_client)
    user_client.post("/auth/logout")
    register(user_client, email="other@example.com")
    assert user_client.get("/projects/1").status_code == 404
    assert user_client.post("/projects/1/delete").status_code == 404


def test_image_media_is_private_to_owner(user_client, app):
    create_project(user_client)
    with app.app_context():
        key = db.session.get(Project, 1).images[0].storage_key
    assert user_client.get(f"/media/{key}").status_code == 200
    user_client.post("/auth/logout")
    register(user_client, email="other@example.com")
    assert user_client.get(f"/media/{key}").status_code == 404
