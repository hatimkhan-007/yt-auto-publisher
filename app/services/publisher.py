"""Publishes a claimed scheduled post to YouTube."""
import logging
import os
import tempfile

from app.extensions import db
from app.models import PostStatus, ScheduledPost
from app.services import youtube
from app.services.crypto import decrypt_json, encrypt_json
from app.services.storage import get_storage
from app.utils import extension_of, parse_tags, utcnow

log = logging.getLogger(__name__)


def _fail(post: ScheduledPost, message: str) -> None:
    post.status = PostStatus.FAILED
    post.error_message = message[:1000]
    db.session.commit()
    log.error("Post %s failed: %s", post.id, message)


def publish_post(post_id: int) -> None:
    """Upload the video of a post that the scheduler has already marked as pending."""
    post = db.session.get(ScheduledPost, post_id)
    if post is None or post.status != PostStatus.PENDING:
        return

    video = post.video
    account = post.user.youtube_account
    if account is None:
        return _fail(post, "No YouTube account is connected.")

    try:
        creds = youtube.credentials_from_info(decrypt_json(account.token_encrypted))
        meta = youtube.VideoMetadata(
            title=video.title,
            description=video.description,
            tags=parse_tags(video.tags),
            privacy_status=video.privacy_status,
        )
        storage = get_storage()
        with tempfile.TemporaryDirectory() as tmp:
            video_path = os.path.join(tmp, f"video.{extension_of(video.storage_key) or 'mp4'}")
            storage.download_to(video.storage_key, video_path)
            thumb_path = None
            if video.thumbnail_key:
                thumb_path = os.path.join(tmp, f"thumb.{extension_of(video.thumbnail_key) or 'jpg'}")
                storage.download_to(video.thumbnail_key, thumb_path)
            youtube_id = youtube.upload_video(creds, video_path, meta, thumb_path)
    except Exception as exc:  # any failure must end in a visible "failed" status
        db.session.rollback()
        return _fail(post, str(exc) or exc.__class__.__name__)

    # Persist refreshed tokens so the next upload does not need to refresh again.
    account.token_encrypted = encrypt_json(youtube.credentials_to_info(creds))
    post.status = PostStatus.PUBLISHED
    post.youtube_video_id = youtube_id
    post.published_at = utcnow()
    post.error_message = None
    db.session.commit()
    log.info("Post %s published as YouTube video %s", post.id, youtube_id)
