# yt-auto-publisher

**Automated product video scheduling and YouTube publishing platform.**
Manage product assets, store videos on Cloudflare R2 (or local disk), connect your channel through Google OAuth 2.0, and schedule hands-free uploads with the YouTube Data API, all from one dashboard.

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Flask](https://img.shields.io/badge/flask-3.x-lightgrey)
![License](https://img.shields.io/badge/license-see%20LICENSE-green)

---

## Table of Contents

- [Features](#features)
- [How It Works](#how-it-works)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Google OAuth and YouTube API Setup](#google-oauth-and-youtube-api-setup)
- [Cloudflare R2 Setup (optional)](#cloudflare-r2-setup-optional)
- [AI Title, Description and Tags](#ai-title-description-and-tags)
- [Configuration Reference](#configuration-reference)
- [Usage Guide](#usage-guide)
- [Running Tests](#running-tests)
- [Security Notes](#security-notes)
- [Deployment](#deployment)
- [Troubleshooting](#troubleshooting)
- [Known Limitations and Roadmap](#known-limitations-and-roadmap)
- [License](#license)

---

## Features

- **User accounts**: register, log in and log out, with CSRF protection on all forms.
- **Projects**: group videos by product and attach product images.
- **Video library**: upload videos (`mp4`, `mov`, `avi`, `mkv`, `webm`) with title, description, tags, privacy status and an optional thumbnail (`jpg`, `png`, `webp`, max 2 MB). Empty title, description or tags fall back to the linked project's details.
- **AI metadata generation**: a **Generate with AI** button writes a title, description and tags from the project details, the video file name and any draft text. It works with the Anthropic API or with Ollama (local or cloud). Results stay editable before saving.
- **Scheduling**: pick a future date and time in your own timezone. Edit, delete or retry scheduled posts.
- **Hands-free publishing**: a background scheduler uploads due videos to YouTube using resumable uploads.
- **Google OAuth 2.0**: connect a YouTube channel using the `youtube.upload` and `youtube.readonly` scopes, with state and PKCE verification. Disconnecting revokes the token.
- **Encrypted token storage**: OAuth credentials are encrypted at rest with Fernet.
- **Flexible storage**: Cloudflare R2 (S3-compatible) or local disk when R2 is not configured.
- **Protected media**: files are served only to their owner through `/media/<key>`.
- **Failure handling**: every failed upload ends in a visible `failed` status with an error message, and posts stuck in `pending` after a crash are recovered automatically.

## How It Works

```
 Upload video ──► Storage (R2 / local) ──► Schedule post (UTC in DB)
                                               │
                    APScheduler polls every N seconds
                                               ▼
                       Atomically claim post: scheduled → pending
                                               │
              Download from storage ► Upload to YouTube (resumable)
                                               │
                         ┌─────────────────────┴───────────────┐
                         ▼                                     ▼
                    published                             failed (retry)
```

Post lifecycle: `scheduled` → `pending` → `published` or `failed`. The claim step is an atomic database update, so a post is never uploaded twice. Posts in `failed` can be retried from the UI.

## Tech Stack

| Layer | Technology |
|---|---|
| Web framework | Flask 3, Flask-Login, Flask-WTF (CSRF) |
| Database | SQLAlchemy (SQLite by default, any SQLAlchemy URL supported) |
| Scheduler | APScheduler (`BackgroundScheduler`) |
| YouTube | Google API Python client, `google-auth-oauthlib` |
| AI | Anthropic Messages API or Ollama (`/api/chat`), called with `requests` |
| Storage | `boto3` against Cloudflare R2, or local filesystem |
| Security | `cryptography` (Fernet) for tokens |
| Tests | pytest |

## Project Structure

```
yt-auto-publisher/
├── run.py                    # Development entry point
├── requirements.txt
├── pytest.ini
├── .env.example              # Copy to .env
├── app/
│   ├── __init__.py           # Application factory (create_app)
│   ├── config.py             # Environment-driven configuration
│   ├── extensions.py         # db, login_manager, csrf
│   ├── models.py             # User, Project, ProjectImage, Video, ScheduledPost, YouTubeAccount
│   ├── utils.py              # Timezone and tag helpers
│   ├── blueprints/           # auth, dashboard, projects, videos, schedule, youtube_account, media
│   ├── services/
│   │   ├── youtube.py        # OAuth flow, channel lookup, resumable upload, revoke
│   │   ├── publisher.py      # Publishes one claimed post
│   │   ├── scheduler.py      # Polling job, atomic claim, stuck-post recovery
│   │   ├── ai.py             # AI title, description and tag generation (Anthropic / Ollama)
│   │   ├── storage.py        # R2 and local storage backends
│   │   └── crypto.py         # Fernet encryption of OAuth tokens
│   ├── templates/            # Jinja2 templates
│   └── static/               # CSS and JavaScript
└── tests/                    # pytest suite
```

## Getting Started

### Prerequisites

- Python 3.10 or newer
- A Google account with a YouTube channel
- A Google Cloud project (see the [next section](#google-oauth-and-youtube-api-setup))
- Optional: a Cloudflare R2 bucket

### Installation

```bash
# 1. Clone
git clone https://github.com/<your-username>/yt-auto-publisher.git
cd yt-auto-publisher

# 2. Create a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your environment file
cp .env.example .env             # Windows: copy .env.example .env
```

### Generate secrets

Edit `.env` and set strong values:

```bash
# SECRET_KEY
python -c "import secrets; print(secrets.token_urlsafe(48))"

# TOKEN_ENCRYPTION_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

> Keep `TOKEN_ENCRYPTION_KEY` safe and do not change it once users have connected YouTube. Stored tokens could no longer be decrypted and users would have to reconnect.

### Run

```bash
python run.py
```

Open **http://127.0.0.1:5000**, register an account, and connect your YouTube channel from the **YouTube** page. The database (`instance/app.db`) and tables are created automatically on first start.

## Google OAuth and YouTube API Setup

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and create or select a project.
2. Open **APIs & Services → Library**, search for **YouTube Data API v3**, and click **Enable**.
3. Open **APIs & Services → OAuth consent screen**:
   - Choose **External** and fill in the app name and emails.
   - Add the scopes `.../auth/youtube.upload` and `.../auth/youtube.readonly`.
   - While the app is in **Testing** mode, add every Google account that will connect under **Test users**, otherwise Google shows `Error 403: access_denied`. You will also see an "unverified app" warning: choose **Advanced → Go to app**.
4. Open **APIs & Services → Credentials → Create Credentials → OAuth client ID**:
   - Application type: **Web application**.
   - Authorized redirect URIs (they must match exactly, scheme, host and port included):
     - `http://localhost:5000/youtube/callback`
     - `http://127.0.0.1:5000/youtube/callback`
     - in production: `https://your-domain.com/youtube/callback`
5. Add `OAUTHLIB_INSECURE_TRANSPORT=1` for local `http://` development only. Copy the **Client ID** and **Client Secret** into `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
6. **Remove `OAUTHLIB_INSECURE_TRANSPORT` in production** and use HTTPS.

> **Quota and verification:** videos uploaded through an unverified API project may be locked to private. The YouTube Data API also has a daily quota, and each upload uses a large share of it. Request an audit and quota extension from Google for real-world use.

## Cloudflare R2 Setup (optional)

If the four `R2_*` variables are empty, files are stored on local disk in `local_storage/` (override with `LOCAL_STORAGE_PATH`). To use R2:

1. Create an R2 bucket in the Cloudflare dashboard.
2. Create an **R2 API token** with Object Read and Write permission on that bucket.
3. Fill in `.env`:

```env
R2_ACCOUNT_ID=<your account id>
R2_ACCESS_KEY_ID=<token access key>
R2_SECRET_ACCESS_KEY=<token secret>
R2_BUCKET_NAME=<bucket name>
```

## AI Title, Description and Tags

On the **Upload video** and **Edit video** pages, click **✨ Generate with AI** to fill the title (max 100 characters), a description of about 80 to 250 words, and 8 to 15 tags. It needs at least one of: a selected project, a chosen video file, or a draft title. Review and edit the result before saving.

Choose a provider in `.env`.

**Option A: Ollama (local, free, no key)**

```dotenv
AI_PROVIDER=ollama
OLLAMA_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
```

Make sure Ollama is running and the model is installed (`ollama pull llama3.2`, check with `ollama list`).

**Option B: Ollama Cloud**

```dotenv
AI_PROVIDER=ollama
OLLAMA_URL=https://ollama.com
OLLAMA_MODEL=<cloud model name>
OLLAMA_API_KEY=<your Ollama key>
```

**Option C: Anthropic API**

```dotenv
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=<your key>
ANTHROPIC_MODEL=claude-haiku-5-5
```

Restart the app after changing `.env`. Local Ollama is not reachable from a hosted server, so use Ollama Cloud or Anthropic when deployed.

## Configuration Reference

All settings come from environment variables (loaded from `.env`).

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-me` | Flask session and CSRF signing key. **Must be changed in production.** |
| `FLASK_DEBUG` | `1` in `.env.example` | Debug mode. Set to `0` in production. |
| `DATABASE_URL` | `sqlite:///instance/app.db` | SQLAlchemy database URL. For PostgreSQL use `postgresql+psycopg://USER:PASSWORD@HOST:5432/DB`. |
| `MAX_UPLOAD_MB` | `512` | Maximum upload size in MB. |
| `TOKEN_ENCRYPTION_KEY` | derived from `SECRET_KEY` | Fernet key used to encrypt OAuth tokens. Set explicitly in production. |
| `GOOGLE_CLIENT_ID` | none | Google OAuth client ID. |
| `GOOGLE_CLIENT_SECRET` | none | Google OAuth client secret. |
| `OAUTHLIB_INSECURE_TRANSPORT` | `0` | Allow `http://` OAuth redirects. Development only. |
| `R2_ACCOUNT_ID` | none | Cloudflare account ID. Leave all `R2_*` empty for local storage. |
| `R2_ACCESS_KEY_ID` | none | R2 access key. |
| `R2_SECRET_ACCESS_KEY` | none | R2 secret key. |
| `R2_BUCKET_NAME` | none | R2 bucket name. |
| `LOCAL_STORAGE_PATH` | `./local_storage` | Folder used when R2 is not configured. |
| `AI_PROVIDER` | `anthropic` | AI backend for the Generate button: `anthropic` or `ollama`. |
| `ANTHROPIC_API_KEY` | none | Anthropic API key (when `AI_PROVIDER=anthropic`). |
| `ANTHROPIC_MODEL` | `claude-haiku-5-5` | Anthropic model used for generation. |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server URL (`https://ollama.com` for Ollama Cloud). |
| `OLLAMA_MODEL` | `llama3.2` | Ollama model name. |
| `OLLAMA_API_KEY` | none | Only needed for Ollama Cloud. |
| `SCHEDULER_ENABLED` | `1` | Enable the background publisher. |
| `SCHEDULER_POLL_SECONDS` | `15` | How often the scheduler checks for due posts. |

Built-in defaults (see `app/config.py`): schedule times must be at least 60 seconds in the future, posts stuck in `pending` for more than 60 minutes are marked failed, thumbnails are limited to 2 MB, and presigned URLs last 1 hour.

## Usage Guide

1. **Register / log in** at `/auth/register` and `/auth/login`. Set your timezone so scheduled times display correctly.
2. **Connect YouTube** at `/youtube`. Sign in with Google and approve the requested permissions.
3. **Create a project** at `/projects` for a product and upload its images.
4. **Upload a video** at `/videos/upload`. Add title, description, tags, privacy (`private`, `unlisted` or `public`) and an optional thumbnail. Click **Generate with AI** to fill the title, description and tags automatically.
5. **Schedule it**: open the video and choose a date and time. Manage all posts at `/schedule`.
6. **Watch the dashboard** at `/` for upcoming, published and failed posts. Use **Retry** on failed posts.

The scheduler must be running (`SCHEDULER_ENABLED=1`) for posts to publish.

## Running Tests

```bash
pip install -r requirements.txt
pytest
```

The suite covers authentication, projects, videos, scheduling, the publisher and the YouTube account flow. The AI generation feature has no automated tests yet. Tests use an in-memory SQLite database, a disabled scheduler and no network access.

## Security Notes

- OAuth tokens are encrypted at rest (Fernet). Set a dedicated `TOKEN_ENCRYPTION_KEY`.
- CSRF protection is enabled on all forms. Session cookies are `HttpOnly` and `SameSite=Lax`.
- The OAuth callback verifies the `state` value and uses a PKCE code verifier.
- Media access is limited to the owning user, and path traversal is rejected.
- Never commit `.env`. It is listed in `.gitignore`.
- For production: use HTTPS, set a strong `SECRET_KEY`, set `FLASK_DEBUG=0`, remove `OAUTHLIB_INSECURE_TRANSPORT`, and consider setting `SESSION_COOKIE_SECURE=True`.

## Deployment

`run.py` uses Flask's development server and is not for production. Use Gunicorn behind HTTPS. The steps below use Render, but any host that runs a Python web process works.

### 1. Prepare the code

Add to `requirements.txt`:

```
gunicorn>=22.0
psycopg[binary]>=3.1
```

Add proxy support in `create_app` (`app/__init__.py`), right after `app.config.from_object(config_object)`. Without it the app builds `http://` redirect URIs behind an HTTPS proxy and Google login fails with `redirect_uri_mismatch`:

```python
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
```

### 2. Create the service (Render)

1. Push the repository to GitHub.
2. **New → Web Service**, select the repo.
3. Build command: `pip install -r requirements.txt`
4. Start command:
   ```bash
   gunicorn "app:create_app()" --workers 1 --threads 4 --bind 0.0.0.0:$PORT --timeout 300
   ```
   Use **one worker**: the scheduler runs inside the web process, so several workers would start several schedulers.
5. Create a **PostgreSQL** database and set `DATABASE_URL` to its internal URL with the `postgresql+psycopg://` prefix.

### 3. Environment variables

Set `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY` (both newly generated), `FLASK_DEBUG=0`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SCHEDULER_ENABLED=1`, the R2 variables, and the AI settings. **Do not** set `OAUTHLIB_INSECURE_TRANSPORT`.

### 4. Google OAuth

Add `https://YOUR-APP.onrender.com/youtube/callback` to the authorized redirect URIs of your OAuth client, and add your Google account as a test user.

### Production checklist and limits

- Use **Cloudflare R2**: hosted disks are wiped on redeploy, which would delete uploaded videos.
- Free hosting tiers sleep when idle, and a sleeping app does not publish scheduled posts. Use an always-on instance for hands-free publishing.
- Local Ollama is not reachable from a hosted server. Use Ollama Cloud or Anthropic.
- Keep `.env` out of git and rotate any secret that has been shared or committed.
- Set `SESSION_COOKIE_SECURE = True` in `app/config.py` when serving over HTTPS.

## Troubleshooting

| Problem | Fix |
|---|---|
| `redirect_uri_mismatch` from Google | The URI in Google Cloud must exactly match `http://localhost:5000/youtube/callback` (host and port included). |
| "Access blocked" or app not verified | Add your account as a **Test user** on the OAuth consent screen. |
| `Error 403: access_denied` ("has not completed the Google verification process") | Add your Google account under **Test users** on the OAuth consent screen. |
| `redirect_uri_mismatch` on `127.0.0.1` | `localhost` and `127.0.0.1` are different URIs. Register both, or use the one in your browser bar. Behind HTTPS hosting, make sure `ProxyFix` is enabled. |
| "AI generation is not configured. Set ANTHROPIC_API_KEY" | The app is in Anthropic mode. Set `AI_PROVIDER=ollama` in `.env` and restart, and make sure the latest `config.py` and `ai.py` are installed. |
| "Could not reach Ollama" | Start Ollama and check `OLLAMA_URL`. A hosted server cannot reach your local Ollama. |
| "Ollama model ... not found" | Run `ollama pull <model>`, or set `OLLAMA_MODEL` to a model shown by `ollama list`. |
| Generate button says "Select a project, choose a video file..." | Pick a project, choose a file, or type a draft title first. |
| `insecure_transport` error | Set `OAUTHLIB_INSECURE_TRANSPORT=1` for local development. |
| Post stays `scheduled` | Check `SCHEDULER_ENABLED=1` and that the app process is running. |
| Post `failed` with a decryption error | `TOKEN_ENCRYPTION_KEY` (or `SECRET_KEY`) changed. Disconnect and reconnect YouTube. |
| Uploaded video is private regardless of settings | Unverified Google API projects can have uploads locked to private by YouTube. |
| Upload fails with `quotaExceeded` | The daily YouTube API quota is used up. Wait until it resets or request more quota. |
| Upload rejected as too large | Increase `MAX_UPLOAD_MB`, and your reverse proxy's body-size limit if you use one. |

## Known Limitations and Roadmap

- One YouTube account per user.
- No password reset or email verification yet.
- The Google app runs in Testing mode, so only listed test users can connect and refresh tokens expire after 7 days until the app is verified.
- No automatic retry of failed uploads (manual retry only).
- Database schema is created with `create_all()`. Add Flask-Migrate for schema changes.
- AI output quality depends on the model. Small local models write simpler descriptions, so always review before publishing.
- Planned: Docker setup, CI workflow, login rate limiting, failure notifications, and multi-channel support.

## License

See the [LICENSE](LICENSE) file.