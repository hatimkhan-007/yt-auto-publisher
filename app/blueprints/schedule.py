"""Create, edit, retry and delete scheduled YouTube publications."""
from datetime import timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import PostStatus, ScheduledPost, Video
from app.utils import get_owned_or_404, local_to_utc, utcnow

bp = Blueprint("schedule", __name__, url_prefix="/schedule")


def _parse_future_time(raw: str) -> tuple:
    """Return (utc_datetime, error_message) for the submitted local date and time."""
    when = local_to_utc(raw, current_user.timezone)
    if when is None:
        return None, "Choose a valid date and time."
    lead = timedelta(seconds=current_app.config["SCHEDULE_MIN_LEAD_SECONDS"])
    if when < utcnow() + lead:
        return None, "The publishing time must be in the future."
    return when, None


@bp.route("/")
@login_required
def list_posts():
    status = request.args.get("status", "")
    query = db.select(ScheduledPost).filter_by(user_id=current_user.id)
    if status in PostStatus.ALL:
        query = query.filter_by(status=status)
    posts = db.session.scalars(query.order_by(ScheduledPost.scheduled_at.desc())).all()
    return render_template("schedule/list.html", posts=posts, status=status)


@bp.route("/video/<int:video_id>", methods=["POST"])
@login_required
def create(video_id: int):
    video = get_owned_or_404(Video, video_id)
    back = redirect(url_for("videos.detail", video_id=video.id))

    if current_user.youtube_account is None:
        flash("Connect your YouTube account before scheduling a video.", "error")
        return redirect(url_for("youtube_account.status"))
    if video.active_post is not None:
        flash("This video already has an active schedule. Edit or delete it first.", "error")
        return back

    when, error = _parse_future_time(request.form.get("scheduled_at", ""))
    if error:
        flash(error, "error")
        return back

    db.session.add(ScheduledPost(user_id=current_user.id, video_id=video.id, scheduled_at=when))
    db.session.commit()
    flash("Video scheduled. It will be published automatically.", "success")
    return redirect(url_for("schedule.list_posts"))


@bp.route("/<int:post_id>/edit", methods=["GET", "POST"])
@login_required
def edit(post_id: int):
    post = get_owned_or_404(ScheduledPost, post_id)
    if not post.is_editable:
        flash("Only scheduled or failed posts can be edited.", "error")
        return redirect(url_for("schedule.list_posts"))

    if request.method == "POST":
        when, error = _parse_future_time(request.form.get("scheduled_at", ""))
        if error:
            flash(error, "error")
            return render_template("schedule/edit.html", post=post), 400
        post.scheduled_at = when
        if post.status == PostStatus.FAILED:  # rescheduling a failed post retries it
            post.status = PostStatus.SCHEDULED
            post.error_message = None
        db.session.commit()
        flash("Schedule updated.", "success")
        return redirect(url_for("schedule.list_posts"))
    return render_template("schedule/edit.html", post=post)


@bp.route("/<int:post_id>/retry", methods=["POST"])
@login_required
def retry(post_id: int):
    post = get_owned_or_404(ScheduledPost, post_id)
    if post.status != PostStatus.FAILED:
        flash("Only failed posts can be retried.", "error")
    elif post.user.youtube_account is None:
        flash("Connect your YouTube account before retrying.", "error")
        return redirect(url_for("youtube_account.status"))
    else:
        post.status = PostStatus.SCHEDULED
        post.scheduled_at = utcnow()
        post.error_message = None
        db.session.commit()
        flash("Retry queued. Publishing will start within moments.", "success")
    return redirect(url_for("schedule.list_posts"))


@bp.route("/<int:post_id>/delete", methods=["POST"])
@login_required
def delete(post_id: int):
    post = get_owned_or_404(ScheduledPost, post_id)
    if post.status == PostStatus.PENDING:
        flash("This post is being published right now and cannot be deleted.", "error")
    else:
        db.session.delete(post)
        db.session.commit()
        flash("Scheduled post removed.", "success")
    return redirect(url_for("schedule.list_posts"))
