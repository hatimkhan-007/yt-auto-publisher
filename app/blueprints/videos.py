"""Video library: upload, preview, edit metadata and delete."""
import mimetypes
import uuid

from flask import (Blueprint, current_app, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import current_user, login_required

from app.extensions import db
from app.models import PostStatus, Project, Video
from app.services import ai
from app.services.storage import get_storage
from app.utils import (extension_of, get_owned_or_404, has_allowed_extension, parse_tags)

bp = Blueprint("videos", __name__, url_prefix="/videos")

PRIVACY_OPTIONS = ("private", "unlisted", "public")


def _read_metadata(project: Project | None) -> tuple[dict, list[str]]:
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    if project is not None:  # fall back to the product details of the linked project
        title = title or project.product_title
        description = description or project.description
    data = {
        "title": title,
        "description": description,
        "tags": ", ".join(parse_tags(request.form.get("tags", "")
                                     or (project.tags if project else ""))),
        "privacy_status": request.form.get("privacy_status", "private"),
    }
    errors = []
    if not title or len(title) > 100:
        errors.append("Title is required (max 100 characters).")
    if len(description) > 5000:
        errors.append("Description must be 5000 characters or fewer.")
    if data["privacy_status"] not in PRIVACY_OPTIONS:
        errors.append("Choose a valid visibility setting.")
    return data, errors


def _project_from_form() -> Project | None:
    raw = request.form.get("project_id", "")
    if not raw.isdigit():
        return None
    project = db.session.get(Project, int(raw))
    return project if project and project.user_id == current_user.id else None


def _user_projects():
    return db.session.scalars(
        db.select(Project).filter_by(user_id=current_user.id).order_by(Project.name)
    ).all()


def _save_thumbnail(file) -> str | None:
    """Validate and store an optional thumbnail. Returns its key, or None if not provided."""
    if not file or not file.filename:
        return None
    if not has_allowed_extension(file.filename, {"jpg", "jpeg", "png"}):
        raise ValueError("Thumbnail must be a JPG or PNG image.")
    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > current_app.config["MAX_THUMBNAIL_BYTES"]:
        raise ValueError("Thumbnail must be 2 MB or smaller (YouTube limit).")
    ext = extension_of(file.filename)
    key = f"users/{current_user.id}/thumbnails/{uuid.uuid4().hex}.{ext}"
    get_storage().save(file.stream, key, mimetypes.guess_type(file.filename)[0] or "image/jpeg")
    return key


@bp.route("/")
@login_required
def library():
    videos = db.session.scalars(
        db.select(Video).filter_by(user_id=current_user.id).order_by(Video.created_at.desc())
    ).all()
    return render_template("videos/list.html", videos=videos)


@bp.route("/generate-metadata", methods=["POST"])
@login_required
def generate_metadata():
    """Return AI-suggested title, description and tags as JSON for the video form."""
    payload = request.get_json(silent=True) or {}
    project = None
    raw = str(payload.get("project_id", ""))
    if raw.isdigit():
        candidate = db.session.get(Project, int(raw))
        project = candidate if candidate and candidate.user_id == current_user.id else None
    filename = str(payload.get("filename", "")).rsplit(".", 1)[0].replace("_", " ").replace("-", " ")
    context = {
        "project_name": project.name if project else "",
        "product_title": project.product_title if project else "",
        "project_description": project.description if project else "",
        "project_tags": project.tags if project else "",
        "filename": filename,
        "current_title": str(payload.get("title", ""))[:200],
        "current_description": str(payload.get("description", ""))[:2000],
    }
    if not any(context[k].strip() for k in ("product_title", "filename", "current_title")):
        return jsonify(error="Select a project, choose a video file, or type a draft title first."), 400
    try:
        return jsonify(ai.generate_metadata(context))
    except ai.AIError as exc:
        return jsonify(error=str(exc)), 502


@bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    projects = _user_projects()
    if request.method == "GET":
        preselected = request.args.get("project_id", type=int)
        return render_template("videos/upload.html", projects=projects, form={
            "project_id": preselected, "privacy_status": "private"})

    project = _project_from_form()
    data, errors = _read_metadata(project)
    video_file = request.files.get("video")
    if not video_file or not video_file.filename:
        errors.append("Choose a video file to upload.")
    elif not has_allowed_extension(video_file.filename,
                                   current_app.config["ALLOWED_VIDEO_EXTENSIONS"]):
        errors.append("Unsupported video format. Use MP4, MOV, AVI, MKV or WebM.")

    thumbnail_key = None
    if not errors:
        try:
            thumbnail_key = _save_thumbnail(request.files.get("thumbnail"))
        except ValueError as exc:
            errors.append(str(exc))

    if errors:
        for message in errors:
            flash(message, "error")
        form = {**data, "project_id": project.id if project else None}
        return render_template("videos/upload.html", projects=projects, form=form), 400

    ext = extension_of(video_file.filename)
    key = f"users/{current_user.id}/videos/{uuid.uuid4().hex}.{ext}"
    content_type = mimetypes.guess_type(video_file.filename)[0] or "video/mp4"
    storage = get_storage()
    storage.save(video_file.stream, key, content_type)

    video_file.stream.seek(0, 2)
    size = video_file.stream.tell()
    video = Video(user_id=current_user.id, project_id=project.id if project else None,
                  storage_key=key, original_filename=video_file.filename[:255],
                  content_type=content_type, size_bytes=size,
                  thumbnail_key=thumbnail_key, **data)
    db.session.add(video)
    db.session.commit()
    flash("Video uploaded. You can now preview it and schedule it.", "success")
    return redirect(url_for("videos.detail", video_id=video.id))


@bp.route("/<int:video_id>")
@login_required
def detail(video_id: int):
    video = get_owned_or_404(Video, video_id)
    return render_template("videos/detail.html", video=video,
                           account=current_user.youtube_account)


@bp.route("/<int:video_id>/edit", methods=["GET", "POST"])
@login_required
def edit(video_id: int):
    video = get_owned_or_404(Video, video_id)
    projects = _user_projects()
    if request.method == "POST":
        project = _project_from_form()
        data, errors = _read_metadata(project)
        try:
            new_thumb = _save_thumbnail(request.files.get("thumbnail")) if not errors else None
        except ValueError as exc:
            errors.append(str(exc))
            new_thumb = None
        if errors:
            for message in errors:
                flash(message, "error")
            form = {**data, "project_id": project.id if project else None}
            return render_template("videos/edit.html", video=video, projects=projects,
                                   form=form), 400
        for field, value in data.items():
            setattr(video, field, value)
        video.project_id = project.id if project else None
        if new_thumb:
            if video.thumbnail_key:
                get_storage().delete(video.thumbnail_key)
            video.thumbnail_key = new_thumb
        db.session.commit()
        flash("Video details updated.", "success")
        return redirect(url_for("videos.detail", video_id=video.id))

    form = {k: getattr(video, k) for k in ("title", "description", "tags", "privacy_status",
                                           "project_id")}
    return render_template("videos/edit.html", video=video, projects=projects, form=form)


@bp.route("/<int:video_id>/delete", methods=["POST"])
@login_required
def delete(video_id: int):
    video = get_owned_or_404(Video, video_id)
    if any(p.status == PostStatus.PENDING for p in video.posts):
        flash("This video is being published right now and cannot be deleted yet.", "error")
        return redirect(url_for("videos.detail", video_id=video.id))
    storage = get_storage()
    storage.delete(video.storage_key)
    if video.thumbnail_key:
        storage.delete(video.thumbnail_key)
    db.session.delete(video)  # also removes its schedule history
    db.session.commit()
    flash("Video deleted.", "success")
    return redirect(url_for("videos.library"))
