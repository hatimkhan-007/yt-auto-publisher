"""Google OAuth 2.0 and YouTube Data API v3 integration."""
import json
import logging
from dataclasses import dataclass

from flask import current_app
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
CHUNK_SIZE = 8 * 1024 * 1024
DEFAULT_CATEGORY_ID = "22"  # People & Blogs


class YouTubeError(Exception):
    """Raised for any failure talking to Google or YouTube, with a readable message."""


@dataclass
class VideoMetadata:
    title: str
    description: str
    tags: list[str]
    privacy_status: str
    category_id: str = DEFAULT_CATEGORY_ID


def is_configured() -> bool:
    return bool(current_app.config.get("GOOGLE_CLIENT_ID")
                and current_app.config.get("GOOGLE_CLIENT_SECRET"))


def _flow(redirect_uri: str, state: str | None = None, code_verifier: str | None = None) -> Flow:
    if not is_configured():
        raise YouTubeError("Google OAuth is not configured on the server.")
    config = {
        "web": {
            "client_id": current_app.config["GOOGLE_CLIENT_ID"],
            "client_secret": current_app.config["GOOGLE_CLIENT_SECRET"],
            "auth_uri": AUTH_URI,
            "token_uri": TOKEN_URI,
            "redirect_uris": [redirect_uri],
        }
    }
    kwargs = {"state": state, "code_verifier": code_verifier} if code_verifier else {"state": state}
    flow = Flow.from_client_config(config, scopes=SCOPES, **kwargs)
    flow.redirect_uri = redirect_uri
    return flow


def authorization_url(redirect_uri: str) -> tuple[str, str, str | None]:
    """Return (url, state, code_verifier) to start the Google consent flow."""
    flow = _flow(redirect_uri)
    url, state = flow.authorization_url(
        access_type="offline",           # we need a refresh token for unattended uploads
        include_granted_scopes="true",
        prompt="consent",                # forces Google to return the refresh token
    )
    return url, state, flow.code_verifier


def exchange_code(redirect_uri: str, state: str, code_verifier: str | None,
                  authorization_response: str) -> dict:
    """Exchange the callback response for credentials and return them as a dict."""
    flow = _flow(redirect_uri, state=state, code_verifier=code_verifier)
    try:
        flow.fetch_token(authorization_response=authorization_response)
    except Exception as exc:  # oauthlib raises several distinct error types
        raise YouTubeError(f"Google rejected the authorization: {exc}") from exc
    info = json.loads(flow.credentials.to_json())
    if not info.get("refresh_token"):
        raise YouTubeError(
            "Google did not return a refresh token. Remove this app from your Google "
            "account permissions and connect again."
        )
    return info


def credentials_from_info(info: dict) -> Credentials:
    return Credentials.from_authorized_user_info(info, SCOPES)


def credentials_to_info(creds: Credentials) -> dict:
    return json.loads(creds.to_json())


def _client(creds: Credentials):
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _http_error_message(exc: HttpError) -> str:
    try:
        payload = json.loads(exc.content.decode())
        return payload["error"]["message"]
    except (ValueError, KeyError, AttributeError):
        return str(exc)


def fetch_channel(creds: Credentials) -> tuple[str, str]:
    """Return (channel_id, channel_title) of the authorised account."""
    try:
        response = _client(creds).channels().list(part="snippet", mine=True).execute()
    except HttpError as exc:
        raise YouTubeError(f"Could not read channel: {_http_error_message(exc)}") from exc
    items = response.get("items", [])
    if not items:
        raise YouTubeError("No YouTube channel was found for this Google account.")
    return items[0]["id"], items[0]["snippet"].get("title", "")


def revoke(info: dict) -> None:
    """Best-effort revocation of the stored token when a user disconnects."""
    import requests

    token = info.get("refresh_token") or info.get("token")
    if token:
        try:
            requests.post(REVOKE_URI, params={"token": token}, timeout=10)
        except requests.RequestException:
            pass


def upload_video(creds: Credentials, file_path: str, meta: VideoMetadata,
                 thumbnail_path: str | None = None) -> str:
    """Upload a video (resumable) and return its YouTube video id."""
    if not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:
            raise YouTubeError(f"Could not refresh Google access: {exc}") from exc

    body = {
        "snippet": {
            "title": meta.title[:100],
            "description": meta.description[:5000],
            "tags": meta.tags,
            "categoryId": meta.category_id,
        },
        "status": {
            "privacyStatus": meta.privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }
    youtube = _client(creds)
    media = MediaFileUpload(file_path, chunksize=CHUNK_SIZE, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    try:
        response = None
        while response is None:
            _, response = request.next_chunk()
        video_id = response["id"]
    except HttpError as exc:
        raise YouTubeError(_http_error_message(exc)) from exc

    if thumbnail_path:
        # A rejected thumbnail must not fail the post: the video is already live.
        try:
            youtube.thumbnails().set(
                videoId=video_id, media_body=MediaFileUpload(thumbnail_path)
            ).execute()
        except HttpError as exc:
            log.warning("Thumbnail upload failed for %s: %s", video_id, _http_error_message(exc))
    return video_id
