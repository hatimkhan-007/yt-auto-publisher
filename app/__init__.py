"""Application factory for the Product Video Scheduler."""
import logging
import os

from flask import Flask, app, render_template
from flask_login import current_user
from werkzeug.middleware.proxy_fix import ProxyFix
from app.config import Config
from app.extensions import csrf, db, login_manager
from app.models import PostStatus
from app.utils import utc_to_local


def create_app(config_object=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    logging.basicConfig(level=logging.INFO)

    if app.config.get("OAUTHLIB_INSECURE_TRANSPORT"):
        # Lets Google OAuth work over http://localhost during development only.
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"  # Google may return previously granted scopes

    os.makedirs(os.path.join(app.root_path, "..", "instance"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from app.services.storage import init_storage
    init_storage(app)

    from app.blueprints import (auth, dashboard, media, projects, schedule, videos,
                                youtube_account)
    for module in (auth, dashboard, projects, videos, schedule, youtube_account, media):
        app.register_blueprint(module.bp)

    register_template_helpers(app)
    register_error_handlers(app)

    with app.app_context():
        db.create_all()

    # Start the scheduler once (skip the Flask reloader's parent process).
    if app.config["SCHEDULER_ENABLED"] and (not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true"):
        from app.services.scheduler import init_scheduler
        init_scheduler(app)

    return app


def register_template_helpers(app: Flask) -> None:
    def _tz() -> str:
        return current_user.timezone if current_user.is_authenticated else "UTC"

    @app.template_filter("localtime")
    def localtime(value, fmt="%d %b %Y, %I:%M %p"):
        return utc_to_local(value, _tz()).strftime(fmt) if value else "—"

    @app.template_filter("localinput")
    def localinput(value):
        return utc_to_local(value, _tz()).strftime("%Y-%m-%dT%H:%M") if value else ""

    @app.template_filter("filesize")
    def filesize(num_bytes):
        size = float(num_bytes or 0)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024 or unit == "GB":
                return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
            size /= 1024

    app.jinja_env.globals["PostStatus"] = PostStatus


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found(_):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(_):
        return render_template("error.html", code=413,
                               message="That file is larger than the upload limit."), 413
