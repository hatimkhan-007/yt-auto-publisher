"""Application configuration loaded from environment variables."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _flag(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _database_uri() -> str:
    uri = os.getenv("DATABASE_URL", "")
    if not uri:
        return f"sqlite:///{BASE_DIR / 'instance' / 'app.db'}"
    if uri.startswith("sqlite:///instance/"):
        return f"sqlite:///{BASE_DIR / uri.removeprefix('sqlite:///')}"
    return uri


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "512")) * 1024 * 1024

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Encryption key for stored OAuth tokens (Fernet). Derived from SECRET_KEY if empty.
    TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY", "")

    # Google OAuth / YouTube
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
    OAUTHLIB_INSECURE_TRANSPORT = _flag("OAUTHLIB_INSECURE_TRANSPORT")

    # Cloudflare R2 (S3-compatible). Local disk is used when these are not set.
    R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
    R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "")
    R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "")
    R2_BUCKET_NAME = os.getenv("R2_BUCKET_NAME", "")
    LOCAL_STORAGE_PATH = os.getenv("LOCAL_STORAGE_PATH", str(BASE_DIR / "local_storage"))
    PRESIGNED_URL_SECONDS = 3600

    # Uploads
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "mov", "avi", "mkv", "webm"}
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024  # YouTube limit

    # AI metadata generation (optional)
    AI_PROVIDER = os.getenv("AI_PROVIDER", "anthropic")  # "anthropic" or "ollama"
    OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
    OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
    OLLAMA_API_KEY = os.getenv("OLLAMA_API_KEY", "")
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
    ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")

    # Scheduler
    SCHEDULER_ENABLED = _flag("SCHEDULER_ENABLED", "1")
    SCHEDULER_POLL_SECONDS = int(os.getenv("SCHEDULER_POLL_SECONDS", "15"))
    SCHEDULE_MIN_LEAD_SECONDS = 60
    STUCK_POST_MINUTES = 60


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    SCHEDULER_ENABLED = False
    GOOGLE_CLIENT_ID = "test-client-id"
    GOOGLE_CLIENT_SECRET = "test-client-secret"
    R2_ACCOUNT_ID = ""
    SCHEDULE_MIN_LEAD_SECONDS = 0
