"""Dashboard with upload tracking and quick access to scheduled work."""
from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import func

from app.extensions import db
from app.models import PostStatus, Project, ScheduledPost, Video

bp = Blueprint("dashboard", __name__)


def _posts(status: str, order, limit: int = 5):
    return db.session.scalars(
        db.select(ScheduledPost)
        .filter_by(user_id=current_user.id, status=status)
        .order_by(order)
        .limit(limit)
    ).all()


@bp.route("/")
@login_required
def index():
    counts = dict(
        db.session.execute(
            db.select(ScheduledPost.status, func.count())
            .filter_by(user_id=current_user.id)
            .group_by(ScheduledPost.status)
        ).all()
    )
    stats = {status: counts.get(status, 0) for status in PostStatus.ALL}

    return render_template(
        "dashboard.html",
        stats=stats,
        upcoming=_posts(PostStatus.SCHEDULED, ScheduledPost.scheduled_at.asc()),
        in_progress=_posts(PostStatus.PENDING, ScheduledPost.started_at.asc()),
        published=_posts(PostStatus.PUBLISHED, ScheduledPost.published_at.desc()),
        failed=_posts(PostStatus.FAILED, ScheduledPost.scheduled_at.desc()),
        video_count=db.session.scalar(
            db.select(func.count()).select_from(Video).filter_by(user_id=current_user.id)),
        project_count=db.session.scalar(
            db.select(func.count()).select_from(Project).filter_by(user_id=current_user.id)),
    )
