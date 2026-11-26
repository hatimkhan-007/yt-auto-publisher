"""Product projects: details and multi-angle product images."""
import uuid

from flask import (Blueprint, current_app, flash, redirect, render_template, request,
                   url_for)
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Project, ProjectImage
from app.services.storage import get_storage
from app.utils import extension_of, get_owned_or_404, has_allowed_extension, parse_tags

bp = Blueprint("projects", __name__, url_prefix="/projects")

IMAGE_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def _read_form() -> tuple[dict, list[str]]:
    data = {
        "name": request.form.get("name", "").strip(),
        "product_title": request.form.get("product_title", "").strip(),
        "description": request.form.get("description", "").strip(),
        "tags": ", ".join(parse_tags(request.form.get("tags", ""))),
    }
    errors = []
    if not data["name"] or len(data["name"]) > 120:
        errors.append("Project name is required (max 120 characters).")
    if not data["product_title"] or len(data["product_title"]) > 100:
        errors.append("Product title is required (max 100 characters, a YouTube limit).")
    if len(data["description"]) > 5000:
        errors.append("Description must be 5000 characters or fewer.")
    return data, errors


def _save_images(project: Project, files, angle: str) -> int:
    storage = get_storage()
    saved = 0
    for file in files:
        if not file or not file.filename:
            continue
        if not has_allowed_extension(file.filename, current_app.config["ALLOWED_IMAGE_EXTENSIONS"]):
            flash(f"Skipped {file.filename}: only JPG, PNG and WebP images are allowed.", "error")
            continue
        ext = extension_of(file.filename)
        key = f"users/{current_user.id}/projects/{project.id}/{uuid.uuid4().hex}.{ext}"
        storage.save(file.stream, key, IMAGE_TYPES[ext])
        db.session.add(ProjectImage(project_id=project.id, storage_key=key,
                                    original_filename=file.filename[:255], angle=angle[:60]))
        saved += 1
    db.session.commit()
    return saved


@bp.route("/")
@login_required
def list_projects():
    projects = db.session.scalars(
        db.select(Project).filter_by(user_id=current_user.id).order_by(Project.created_at.desc())
    ).all()
    return render_template("projects/list.html", projects=projects)


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    if request.method == "POST":
        data, errors = _read_form()
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("projects/form.html", project=None, form=data), 400
        project = Project(user_id=current_user.id, **data)
        db.session.add(project)
        db.session.commit()
        saved = _save_images(project, request.files.getlist("images"),
                             request.form.get("angle", "").strip())
        flash(f"Project created with {saved} image(s).", "success")
        return redirect(url_for("projects.detail", project_id=project.id))
    return render_template("projects/form.html", project=None, form={})


@bp.route("/<int:project_id>")
@login_required
def detail(project_id: int):
    project = get_owned_or_404(Project, project_id)
    return render_template("projects/detail.html", project=project)


@bp.route("/<int:project_id>/edit", methods=["GET", "POST"])
@login_required
def edit(project_id: int):
    project = get_owned_or_404(Project, project_id)
    if request.method == "POST":
        data, errors = _read_form()
        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("projects/form.html", project=project, form=data), 400
        for field, value in data.items():
            setattr(project, field, value)
        db.session.commit()
        flash("Project updated.", "success")
        return redirect(url_for("projects.detail", project_id=project.id))
    form = {k: getattr(project, k) for k in ("name", "product_title", "description", "tags")}
    return render_template("projects/form.html", project=project, form=form)


@bp.route("/<int:project_id>/images", methods=["POST"])
@login_required
def upload_images(project_id: int):
    project = get_owned_or_404(Project, project_id)
    saved = _save_images(project, request.files.getlist("images"),
                         request.form.get("angle", "").strip())
    flash(f"{saved} image(s) uploaded." if saved else "No valid images were uploaded.",
          "success" if saved else "error")
    return redirect(url_for("projects.detail", project_id=project.id))


@bp.route("/<int:project_id>/images/<int:image_id>/delete", methods=["POST"])
@login_required
def delete_image(project_id: int, image_id: int):
    project = get_owned_or_404(Project, project_id)
    image = db.session.get(ProjectImage, image_id)
    if image is None or image.project_id != project.id:
        flash("Image not found.", "error")
        return redirect(url_for("projects.detail", project_id=project.id))
    get_storage().delete(image.storage_key)
    db.session.delete(image)
    db.session.commit()
    flash("Image deleted.", "success")
    return redirect(url_for("projects.detail", project_id=project.id))


@bp.route("/<int:project_id>/delete", methods=["POST"])
@login_required
def delete(project_id: int):
    project = get_owned_or_404(Project, project_id)
    storage = get_storage()
    for image in project.images:
        storage.delete(image.storage_key)
    db.session.delete(project)  # linked videos are kept and simply lose the project link
    db.session.commit()
    flash("Project deleted. Its videos were kept.", "success")
    return redirect(url_for("projects.list_projects"))
