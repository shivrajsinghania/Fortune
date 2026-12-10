from flask import Blueprint, flash, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash
from app.db import get_connection
from app.utils import get_current_user

auth_bp = Blueprint("auth", __name__)


def _add_user(email: str, username: str, hashed_password: str) -> str:
    try:
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users(email, username, password) VALUES(%s, %s, %s)",
                (email, username, hashed_password),
            )
        return "success"
    except Exception:
        return "exists"


def _validate_user(username: str, password: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, password FROM users WHERE username=%s", (username,))
        user = cursor.fetchone()

    if user and check_password_hash(user[2], password):
        return user[0]
    return None


@auth_bp.route("/")
def welcome():
    user_id, _ = get_current_user()
    if user_id:
        return redirect("/feed")
    return render_template("welcome.html")


@auth_bp.route("/signup")
def signup():
    user_id, _ = get_current_user()
    if user_id:
        return redirect("/feed")
    return render_template("signup.html")


@auth_bp.route("/submit", methods=["POST"])
def submit():
    email = (request.form.get("email") or "").strip()
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    confirm_password = request.form.get("confirm_password") or ""

    if not email or "@" not in email:
        flash("Please enter a valid email!", "error")
        return render_template("signup.html", old=request.form)

    if not username:
        flash("Please create a valid username!", "error")
        return render_template("signup.html", old=request.form)

    if len(password) < 6:
        flash("Password must be at least 6 characters!", "error")
        return render_template("signup.html", old=request.form)

    if password != confirm_password:
        flash("Passwords do not match!", "error")
        return render_template("signup.html", old=request.form)

    hashed_password = generate_password_hash(password)
    result = _add_user(email, username, hashed_password)

    if result == "success":
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM users WHERE username=%s", (username,))
            user = cursor.fetchone()

        session.permanent = True
        session["user"] = username
        session["user_id"] = user[0]
        return redirect("/feed")

    flash("Username already exists!", "error")
    return render_template("signup.html", old=request.form)


@auth_bp.route("/login-page")
def login_page():
    user_id, _ = get_current_user()
    if user_id:
        return redirect("/feed")
    return render_template("login.html")


@auth_bp.route("/login", methods=["POST"])
def login():
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""

    if not username or not password:
        flash("Please enter username and password!", "error")
        return redirect("/login-page")

    user_id = _validate_user(username, password)
    if user_id is not None:
        session.permanent = True
        session["user"] = username
        session["user_id"] = user_id
        return redirect("/feed")

    flash("Invalid login credentials!", "error")
    return redirect("/login-page")


@auth_bp.route("/check-session")
def check_session():
    user_id, _ = get_current_user()
    return jsonify({"logged_in": user_id is not None})


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect("/login-page")
