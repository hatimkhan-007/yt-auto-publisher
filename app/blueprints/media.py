"""Authenticated access to stored files (video previews, thumbnails, product images)."""
import mimetypes

from flask import Blueprint, abort
from flask_login import current_user, login_required

from app.services.storage import get_storage

bp = Blueprint("media", __name__, url_prefix="/media")


@bp.route("/<path:key>")
@login_required
def serve(key: str):
    # Every key starts with users/<id>/, so ownership can be checked from the path alone.
    if not key.startswith(f"users/{current_user.id}/") or ".." in key.split("/"):
        abort(404)
    content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
    try:
        return get_storage().serve(key, content_type)
    except (FileNotFoundError, ValueError):
        abort(404)
