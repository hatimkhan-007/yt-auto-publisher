"""Small helpers shared across blueprints and services."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import abort
from flask_login import current_user

from app.extensions import db

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LOCAL_DT_FORMAT = "%Y-%m-%dT%H:%M"
MAX_TAGS_CHARS = 500


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (the format stored in the database)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def is_valid_timezone(name: str | None) -> bool:
    try:
        ZoneInfo(name or "")
        return bool(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False


def local_to_utc(value: str, tz_name: str) -> datetime | None:
    """Convert a browser ``datetime-local`` string in the user's timezone to naive UTC."""
    try:
        naive = datetime.strptime((value or "").strip(), LOCAL_DT_FORMAT)
    except ValueError:
        return None
    return naive.replace(tzinfo=get_zone(tz_name)).astimezone(timezone.utc).replace(tzinfo=None)


def utc_to_local(value: datetime, tz_name: str) -> datetime:
    return value.replace(tzinfo=timezone.utc).astimezone(get_zone(tz_name))


def extension_of(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def has_allowed_extension(filename: str, allowed: set[str]) -> bool:
    return extension_of(filename) in allowed


def parse_tags(raw: str) -> list[str]:
    """Split a comma separated string into unique tags within YouTube's length limit."""
    tags: list[str] = []
    total = 0
    for part in (raw or "").split(","):
        tag = part.strip()
        if not tag or tag.lower() in (t.lower() for t in tags):
            continue
        if total + len(tag) > MAX_TAGS_CHARS:
            break
        tags.append(tag)
        total += len(tag)
    return tags


def is_safe_redirect(target: str | None) -> bool:
    return bool(target) and target.startswith("/") and not target.startswith("//")


def get_owned_or_404(model, object_id: int):
    """Fetch a record that must belong to the logged in user."""
    obj = db.session.get(model, object_id)
    if obj is None or obj.user_id != current_user.id:
        abort(404)
    return obj
