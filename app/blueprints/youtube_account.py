"""Connect and disconnect a YouTube channel through Google OAuth 2.0."""
from flask import (Blueprint, flash, redirect, render_template, request, session,
                   url_for)
from flask_login import current_user, login_required

from app.extensions import db
from app.models import PostStatus, ScheduledPost, YouTubeAccount
from app.services import youtube
from app.services.crypto import decrypt_json, encrypt_json
from app.utils import utcnow

bp = Blueprint("youtube_account", __name__, url_prefix="/youtube")


def _redirect_uri() -> str:
    return url_for("youtube_account.callback", _external=True)


@bp.route("/")
@login_required
def status():
    return render_template("youtube.html", account=current_user.youtube_account,
                           configured=youtube.is_configured())


@bp.route("/connect")
@login_required
def connect():
    try:
        url, state, verifier = youtube.authorization_url(_redirect_uri())
    except youtube.YouTubeError as exc:
        flash(str(exc), "error")
        return redirect(url_for("youtube_account.status"))
    session["oauth_state"] = state
    session["oauth_verifier"] = verifier
    return redirect(url)


@bp.route("/callback")
@login_required
def callback():
    state = session.pop("oauth_state", None)
    verifier = session.pop("oauth_verifier", None)

    if request.args.get("error"):
        flash("Google authorization was cancelled or denied.", "error")
        return redirect(url_for("youtube_account.status"))
    if not state or state != request.args.get("state"):
        flash("The authorization request was invalid or expired. Please try again.", "error")
        return redirect(url_for("youtube_account.status"))

    try:
        info = youtube.exchange_code(_redirect_uri(), state, verifier, request.url)
        channel_id, channel_title = youtube.fetch_channel(youtube.credentials_from_info(info))
    except youtube.YouTubeError as exc:
        flash(str(exc), "error")
        return redirect(url_for("youtube_account.status"))

    account = current_user.youtube_account or YouTubeAccount(user_id=current_user.id)
    account.channel_id = channel_id
    account.channel_title = channel_title
    account.token_encrypted = encrypt_json(info)
    account.connected_at = utcnow()
    db.session.add(account)
    db.session.commit()
    flash(f"Connected YouTube channel “{channel_title}”.", "success")
    return redirect(url_for("youtube_account.status"))


@bp.route("/disconnect", methods=["POST"])
@login_required
def disconnect():
    account = current_user.youtube_account
    if account is None:
        return redirect(url_for("youtube_account.status"))

    try:
        youtube.revoke(decrypt_json(account.token_encrypted))
    except ValueError:
        pass  # unreadable token: nothing to revoke, still disconnect locally

    waiting = db.session.scalars(
        db.select(ScheduledPost).filter_by(user_id=current_user.id,
                                           status=PostStatus.SCHEDULED)).all()
    for post in waiting:
        post.status = PostStatus.FAILED
        post.error_message = "YouTube account was disconnected. Reconnect and retry."
    db.session.delete(account)
    db.session.commit()
    flash("YouTube account disconnected."
          + (f" {len(waiting)} scheduled post(s) were paused as failed." if waiting else ""),
          "info")
    return redirect(url_for("youtube_account.status"))
