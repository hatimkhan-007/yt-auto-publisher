"""Background scheduler that publishes due posts without manual intervention."""
import logging
from datetime import timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask
from sqlalchemy import select, update

from app.extensions import db
from app.models import PostStatus, ScheduledPost
from app.services.publisher import publish_post
from app.utils import utcnow

log = logging.getLogger(__name__)
scheduler = BackgroundScheduler(timezone="UTC")


def claim_post(post_id: int) -> bool:
    """Atomically move a post from scheduled to pending. Returns True if we own it."""
    result = db.session.execute(
        update(ScheduledPost)
        .where(ScheduledPost.id == post_id, ScheduledPost.status == PostStatus.SCHEDULED)
        .values(status=PostStatus.PENDING, started_at=utcnow(),
                attempts=ScheduledPost.attempts + 1, error_message=None)
    )
    db.session.commit()
    return result.rowcount == 1


def run_due_posts(app: Flask) -> int:
    """Publish every post whose scheduled time has arrived. Returns how many were handled."""
    handled = 0
    with app.app_context():
        due_ids = db.session.scalars(
            select(ScheduledPost.id)
            .where(ScheduledPost.status == PostStatus.SCHEDULED,
                   ScheduledPost.scheduled_at <= utcnow())
            .order_by(ScheduledPost.scheduled_at)
        ).all()
        for post_id in due_ids:
            if claim_post(post_id):
                publish_post(post_id)
                handled += 1
        db.session.remove()
    return handled


def recover_stuck_posts(app: Flask) -> int:
    """Mark posts left in 'pending' by a crash or restart as failed so they can be retried."""
    with app.app_context():
        cutoff = utcnow() - timedelta(minutes=app.config["STUCK_POST_MINUTES"])
        result = db.session.execute(
            update(ScheduledPost)
            .where(ScheduledPost.status == PostStatus.PENDING, ScheduledPost.started_at < cutoff)
            .values(status=PostStatus.FAILED,
                    error_message="Publishing was interrupted. Please retry.")
        )
        db.session.commit()
        return result.rowcount


def init_scheduler(app: Flask) -> None:
    if scheduler.running:
        return
    recover_stuck_posts(app)
    scheduler.add_job(
        run_due_posts, "interval", args=[app],
        seconds=app.config["SCHEDULER_POLL_SECONDS"],
        id="publish_due_posts", max_instances=1, coalesce=True, replace_existing=True,
    )
    scheduler.start()
    log.info("Scheduler started (polling every %ss).", app.config["SCHEDULER_POLL_SECONDS"])
