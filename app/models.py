"""Database models."""
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager
from app.utils import parse_tags, utcnow


class PostStatus:
    SCHEDULED = "scheduled"
    PENDING = "pending"  # claimed by the scheduler, upload to YouTube in progress
    PUBLISHED = "published"
    FAILED = "failed"

    ALL = (SCHEDULED, PENDING, PUBLISHED, FAILED)
    LABELS = {
        SCHEDULED: "Scheduled",
        PENDING: "Pending",
        PUBLISHED: "Published",
        FAILED: "Failed",
    }


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    timezone = db.Column(db.String(64), nullable=False, default="UTC")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    projects = db.relationship("Project", back_populates="user", cascade="all, delete-orphan")
    videos = db.relationship("Video", back_populates="user", cascade="all, delete-orphan")
    posts = db.relationship("ScheduledPost", back_populates="user", cascade="all, delete-orphan")
    youtube_account = db.relationship(
        "YouTubeAccount", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    product_title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    tags = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="projects")
    images = db.relationship(
        "ProjectImage", back_populates="project", cascade="all, delete-orphan",
        order_by="ProjectImage.id",
    )
    videos = db.relationship("Video", back_populates="project")


class ProjectImage(db.Model):
    __tablename__ = "project_images"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    storage_key = db.Column(db.String(512), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    angle = db.Column(db.String(60), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    project = db.relationship("Project", back_populates="images")


class YouTubeAccount(db.Model):
    """A connected YouTube channel. OAuth credentials are stored encrypted."""

    __tablename__ = "youtube_accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    channel_id = db.Column(db.String(64), nullable=False)
    channel_title = db.Column(db.String(255), nullable=False, default="")
    token_encrypted = db.Column(db.Text, nullable=False)
    connected_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="youtube_account")


class Video(db.Model):
    __tablename__ = "videos"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=True)
    storage_key = db.Column(db.String(512), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(100), nullable=False, default="video/mp4")
    size_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False, default="")
    tags = db.Column(db.String(500), nullable=False, default="")
    privacy_status = db.Column(db.String(20), nullable=False, default="private")
    thumbnail_key = db.Column(db.String(512), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="videos")
    project = db.relationship("Project", back_populates="videos")
    posts = db.relationship(
        "ScheduledPost", back_populates="video", cascade="all, delete-orphan",
        order_by="ScheduledPost.scheduled_at.desc()",
    )

    @property
    def tag_list(self) -> list[str]:
        return parse_tags(self.tags)

    @property
    def active_post(self):
        return next(
            (p for p in self.posts if p.status in (PostStatus.SCHEDULED, PostStatus.PENDING)),
            None,
        )


class ScheduledPost(db.Model):
    __tablename__ = "scheduled_posts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    video_id = db.Column(db.Integer, db.ForeignKey("videos.id"), nullable=False, index=True)
    scheduled_at = db.Column(db.DateTime, nullable=False, index=True)  # naive UTC
    status = db.Column(db.String(20), nullable=False, default=PostStatus.SCHEDULED, index=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    started_at = db.Column(db.DateTime, nullable=True)
    published_at = db.Column(db.DateTime, nullable=True)
    youtube_video_id = db.Column(db.String(32), nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="posts")
    video = db.relationship("Video", back_populates="posts")

    @property
    def youtube_url(self) -> str | None:
        if not self.youtube_video_id:
            return None
        return f"https://www.youtube.com/watch?v={self.youtube_video_id}"

    @property
    def is_editable(self) -> bool:
        return self.status in (PostStatus.SCHEDULED, PostStatus.FAILED)
