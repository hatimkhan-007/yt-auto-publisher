"""Registration, login and logout."""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.models import User
from app.utils import EMAIL_RE, is_safe_redirect, is_valid_timezone

bp = Blueprint("auth", __name__, url_prefix="/auth")

MIN_PASSWORD_LENGTH = 8


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        timezone_name = request.form.get("timezone", "UTC")

        errors = []
        if not EMAIL_RE.match(email):
            errors.append("Enter a valid email address.")
        elif db.session.scalar(db.select(User).filter_by(email=email)):
            errors.append("An account with this email already exists.")
        if len(password) < MIN_PASSWORD_LENGTH:
            errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        if password != confirm:
            errors.append("Passwords do not match.")

        if errors:
            for message in errors:
                flash(message, "error")
            return render_template("auth/register.html", email=email), 400

        user = User(email=email,
                    timezone=timezone_name if is_valid_timezone(timezone_name) else "UTC")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash("Welcome! Your account has been created.", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth/register.html", email="")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db.session.scalar(db.select(User).filter_by(email=email))
        if user is None or not user.check_password(request.form.get("password", "")):
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html", email=email), 401

        login_user(user, remember=bool(request.form.get("remember")))
        target = request.args.get("next")
        return redirect(target if is_safe_redirect(target) else url_for("dashboard.index"))

    return render_template("auth/login.html", email="")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
