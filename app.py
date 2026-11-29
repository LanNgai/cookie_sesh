from datetime import datetime, timedelta
import hashlib
import os
import random
import re
import secrets

from flask import (
    Flask, abort, flash, make_response, redirect, render_template, request, session,
    url_for
)
from flask_login import (
    LoginManager, UserMixin, current_user, login_required,
    login_user, logout_user
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash
from urllib.parse import urlsplit

app = Flask(__name__, instance_relative_config=True)

# Generate a persistent, random local key if no environment key is provided.
# In deployed environments, set SECRET_KEY through the platform's secret store.
def get_secret_key():
    configured = os.environ.get("SECRET_KEY")
    if configured:
        if len(configured) < 32:
            raise RuntimeError("SECRET_KEY must contain at least 32 characters.")
        return configured
    os.makedirs(app.instance_path, exist_ok=True)
    key_path = os.path.join(app.instance_path, "secret_key")
    try:
        key_fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(key_fd, "w", encoding="utf-8") as key_file:
            key_file.write(secrets.token_urlsafe(48))
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    with open(key_path, "r", encoding="utf-8") as key_file:
        key = key_file.read().strip()
    if len(key) < 32:
        raise RuntimeError("The local instance secret key is missing or invalid.")
    return key

HTTPS_ONLY = os.environ.get("COOKIE_SESH_HTTPS", "0").lower() in {"1", "true", "yes"}
TRUST_PROXY = os.environ.get("COOKIE_SESH_TRUST_PROXY", "0").lower() in {"1", "true", "yes"}
TRUSTED_HOSTS = [
    host.strip() for host in os.environ.get("COOKIE_SESH_TRUSTED_HOSTS", "").split(",")
    if host.strip()
] or ["localhost", "127.0.0.1"]


def normalise_origin(value):
    """Return a canonical scheme/host/port origin, or None for invalid input."""
    try:
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        port = parsed.port
    except (TypeError, ValueError):
        return None

    hostname = parsed.hostname.lower()
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"

    # Treat explicit default ports as equivalent to omitted default ports.
    if port is not None and not (scheme == "http" and port == 80) and not (
        scheme == "https" and port == 443
    ):
        hostname = f"{hostname}:{port}"

    return f"{scheme}://{hostname}"


# HTTPS terminates at Caddy, so Flask's local upstream connection may still
# be HTTP. Compare POST origins against the configured public origin instead
# of request.host_url, which would otherwise appear as http://localhost.
PUBLIC_ORIGIN_SETTING = os.environ.get("COOKIE_SESH_PUBLIC_ORIGIN", "").strip()
if HTTPS_ONLY and not PUBLIC_ORIGIN_SETTING:
    PUBLIC_ORIGIN_SETTING = "https://localhost"

if PUBLIC_ORIGIN_SETTING:
    configured_origin_parts = urlsplit(PUBLIC_ORIGIN_SETTING)
    if configured_origin_parts.path not in {"", "/"} or configured_origin_parts.query or configured_origin_parts.fragment:
        raise RuntimeError("COOKIE_SESH_PUBLIC_ORIGIN must contain only scheme and host, e.g. https://localhost")
    PUBLIC_ORIGIN = normalise_origin(PUBLIC_ORIGIN_SETTING)
    if PUBLIC_ORIGIN is None:
        raise RuntimeError("COOKIE_SESH_PUBLIC_ORIGIN must be a valid http:// or https:// origin")
else:
    PUBLIC_ORIGIN = None

app.config.update(
    SECRET_KEY=get_secret_key(),
    DEBUG=False,
    TRUSTED_HOSTS=TRUSTED_HOSTS,
    SQLALCHEMY_DATABASE_URI=os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(app.instance_path, "cookie_sesh.db")
    ),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    SESSION_COOKIE_NAME="cookie_sesh_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=HTTPS_ONLY,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    REMEMBER_COOKIE_HTTPONLY=True,
    REMEMBER_COOKIE_SECURE=HTTPS_ONLY,
    REMEMBER_COOKIE_SAMESITE="Lax",
)
os.makedirs(app.instance_path, exist_ok=True)

# Enable only when the app is behind the trusted local Caddy reverse proxy.
# Caddy must set/forward X-Forwarded-Proto and X-Forwarded-Host.
if TRUST_PROXY:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.session_protection = "strong"

SESSION_LIFETIME = timedelta(hours=12)
LOGIN_WINDOW = timedelta(minutes=5)
MAX_LOGIN_FAILURES = 5
COMMON_PASSWORDS = {
    "password123!", "password123", "123456789012", "qwerty123456",
    "letmein12345", "admin123456", "welcome1234"
}
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    email = db.Column(db.String(254), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Fortune(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.String(500), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="General")
    approved = db.Column(db.Boolean, nullable=False, default=True)
    submitted_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class Draw(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    fortune_id = db.Column(db.Integer, db.ForeignKey("fortune.id"), nullable=False)
    drawn_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fortune = db.relationship("Fortune")


class LoginSession(db.Model):
    """Server-side session record: enables revocation of copied signed cookies."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    revoked = db.Column(db.Boolean, nullable=False, default=False)


class LoginAttempt(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ip_hash = db.Column(db.String(64), nullable=False, index=True)
    identity_hash = db.Column(db.String(64), nullable=False, index=True)
    attempted_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)


def digest(value):
    return hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()


def valid_email(email):
    # Basic server-side syntax validation; this does not prove mailbox ownership.
    if len(email) > 254 or email.count("@") != 1:
        return False
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64 or not domain or "." not in domain:
        return False
    if domain.startswith(".") or domain.endswith(".") or ".." in email:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+", local)) and bool(
        re.fullmatch(r"[A-Za-z0-9.-]+", domain)
    )


def valid_password(password):
    return (
        isinstance(password, str)
        and len(password) >= 12
        and len(password) <= 128
        and password.lower() not in COMMON_PASSWORDS
        and not password.isdigit()
    )


def create_session_record(user):
    # Each browser/device gets its own session record. Concurrent sessions are
    # permitted because the retest report marks that finding as forgiven.
    raw_token = secrets.token_urlsafe(32)
    record = LoginSession(
        user_id=user.id,
        token_hash=digest(raw_token),
        expires_at=datetime.utcnow() + SESSION_LIFETIME,
        revoked=False,
    )
    db.session.add(record)
    db.session.commit()
    session["auth_session_token"] = raw_token
    session.permanent = True


@login_manager.user_loader
def load_user(user_id):
    try:
        user = db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
    raw_token = session.get("auth_session_token")
    if not user or not raw_token:
        return None
    record = LoginSession.query.filter_by(token_hash=digest(raw_token), user_id=user.id).first()
    if not record or record.revoked or record.expires_at <= datetime.utcnow():
        return None
    return user


def admin_required():
    if not current_user.is_authenticated or current_user.role != "admin":
        abort(403)


@app.before_request
def enforce_https_and_same_origin_posts():
    # Templates are intentionally unchanged, so use an Origin/Referer same-origin
    # check for browser form submissions as a CSRF defence-in-depth measure.
    if request.method == "POST":
        source = request.headers.get("Origin") or request.headers.get("Referer")
        if source:
            # Behind Caddy, request.host_url can reflect the internal HTTP hop.
            # PUBLIC_ORIGIN is the browser-facing origin (https://localhost by
            # default when COOKIE_SESH_HTTPS=1).
            expected = PUBLIC_ORIGIN or normalise_origin(request.host_url)
            if normalise_origin(source) != expected:
                abort(400)


@app.after_request
def add_security_headers(response):
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    # Prevent a browser or intermediary cache from restoring authenticated
    # content after logout (the session-recycle retest specifically called this out).
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.vary.add("Cookie")

    # Remove technology-identifying headers if they are set at the app layer.
    # The WSGI server and reverse proxy must also be configured; see deployment notes.
    for header in ("X-Powered-By", "X-AspNet-Version", "X-Runtime", "Server"):
        response.headers.pop(header, None)
    if HTTPS_ONLY:
        response.headers["Strict-Transport-Security"] = "max-age=15552000"
    return response


def login_rate_limited(ip_hash, identity_hash):
    cutoff = datetime.utcnow() - LOGIN_WINDOW
    return LoginAttempt.query.filter(
        LoginAttempt.attempted_at >= cutoff,
        or_(
            LoginAttempt.ip_hash == ip_hash,
            LoginAttempt.identity_hash == identity_hash,
        ),
    ).count() >= MAX_LOGIN_FAILURES


def retry_after_seconds(ip_hash, identity_hash):
    cutoff = datetime.utcnow() - LOGIN_WINDOW
    oldest = LoginAttempt.query.filter(
        LoginAttempt.attempted_at >= cutoff,
        or_(
            LoginAttempt.ip_hash == ip_hash,
            LoginAttempt.identity_hash == identity_hash,
        ),
    ).order_by(LoginAttempt.attempted_at.asc()).first()
    if oldest is None:
        return int(LOGIN_WINDOW.total_seconds())
    remaining = (oldest.attempted_at + LOGIN_WINDOW - datetime.utcnow()).total_seconds()
    return max(1, int(remaining))


def record_login_failure(ip_hash, identity_hash):
    db.session.add(LoginAttempt(ip_hash=ip_hash, identity_hash=identity_hash))
    cutoff = datetime.utcnow() - timedelta(days=1)
    LoginAttempt.query.filter(LoginAttempt.attempted_at < cutoff).delete(
        synchronize_session=False
    )
    db.session.commit()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Please complete every field.", "error")
        elif not USERNAME_RE.fullmatch(username):
            flash("Username must be 3–30 characters using letters, numbers, _ or -.", "error")
        elif not valid_email(email):
            flash("Please enter a valid email address.", "error")
        elif not valid_password(password):
            flash("Password must be 12–128 characters and not a common or numeric password.", "error")
        elif User.query.filter((User.username == username) | (User.email == email)).first():
            flash("That username or email is already registered.", "error")
        else:
            user = User(username=username, email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            session.clear()
            login_user(user)
            create_session_record(user)
            flash("Your account has been created.", "success")
            return redirect(url_for("index"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("identity", "").strip()
        password = request.form.get("password", "")
        ip = request.remote_addr or "unknown"
        ip_hash = digest(ip)
        identity_hash = digest(identity.lower())

        if login_rate_limited(ip_hash, identity_hash):
            response = make_response(render_template(
                "error.html", code=429,
                message="Too many failed sign-in attempts. Please wait up to 5 minutes and try again."
            ), 429)
            response.headers["Retry-After"] = str(retry_after_seconds(ip_hash, identity_hash))
            return response

        user = User.query.filter(
            (User.username == identity) | (User.email == identity.lower())
        ).first()

        if user and user.check_password(password):
            # Clear pre-authentication state to rotate the signed session cookie.
            # A separate server-side token is issued for this browser/device.
            session.clear()
            login_user(user)
            create_session_record(user)
            flash("Welcome back!", "success")
            if user.role == "admin":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("index"))

        record_login_failure(ip_hash, identity_hash)
        flash("Invalid username/email or password.", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    raw_token = session.get("auth_session_token")
    if raw_token:
        record = LoginSession.query.filter_by(token_hash=digest(raw_token)).first()
        if record:
            record.revoked = True
            db.session.commit()
    logout_user()
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))


@app.route("/draw")
@login_required
def draw_fortune():
    fortunes = Fortune.query.filter_by(approved=True).all()
    if not fortunes:
        flash("There are no approved fortunes yet.", "error")
        return redirect(url_for("index"))
    fortune = random.choice(fortunes)
    db.session.add(Draw(user_id=current_user.id, fortune_id=fortune.id))
    db.session.commit()
    return render_template("draw.html", fortune=fortune)


@app.route("/my-fortunes")
@login_required
def my_fortunes():
    draws = Draw.query.filter_by(user_id=current_user.id).order_by(Draw.drawn_at.desc()).all()
    submissions = Fortune.query.filter_by(submitted_by=current_user.id).order_by(
        Fortune.created_at.desc()
    ).all()
    return render_template("my_fortunes.html", draws=draws, submissions=submissions)


@app.route("/submit-fortune", methods=["GET", "POST"])
@login_required
def submit_fortune():
    if request.method == "POST":
        content = request.form.get("content", "").strip()
        category = request.form.get("category", "General").strip() or "General"
        if not content:
            flash("Please enter a fortune.", "error")
        elif len(content) > 500:
            flash("Fortunes must be 500 characters or fewer.", "error")
        elif len(category) > 50:
            flash("Category must be 50 characters or fewer.", "error")
        else:
            fortune = Fortune(
                content=content, category=category, approved=False,
                submitted_by=current_user.id
            )
            db.session.add(fortune)
            db.session.commit()
            flash("Thanks! Your fortune has been submitted for approval.", "success")
            return redirect(url_for("my_fortunes"))
    return render_template("submit_fortune.html")


@app.route("/admin")
@login_required
def admin_dashboard():
    admin_required()
    pending = Fortune.query.filter_by(approved=False).order_by(Fortune.created_at.desc()).all()
    approved = Fortune.query.filter_by(approved=True).order_by(Fortune.created_at.desc()).all()
    return render_template("admin.html", pending=pending, approved=approved)


@app.route("/admin/fortune/<int:fortune_id>/approve", methods=["POST"])
@login_required
def approve_fortune(fortune_id):
    admin_required()
    fortune = db.session.get(Fortune, fortune_id)
    if fortune is None:
        abort(404)
    fortune.approved = True
    db.session.commit()
    flash("Fortune approved.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/fortune/<int:fortune_id>/reject", methods=["POST"])
@login_required
def reject_fortune(fortune_id):
    admin_required()
    fortune = db.session.get(Fortune, fortune_id)
    if fortune is None:
        abort(404)
    db.session.delete(fortune)
    db.session.commit()
    flash("Submission rejected and deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/fortune/new", methods=["GET", "POST"])
@login_required
def new_fortune():
    admin_required()
    if request.method == "POST":
        content = request.form.get("content", "").strip()
        category = request.form.get("category", "General").strip() or "General"
        if not content:
            flash("Fortune text cannot be empty.", "error")
        elif len(content) > 500:
            flash("Fortune must be 500 characters or fewer.", "error")
        elif len(category) > 50:
            flash("Category must be 50 characters or fewer.", "error")
        else:
            db.session.add(Fortune(content=content, category=category, approved=True))
            db.session.commit()
            flash("Fortune created.", "success")
            return redirect(url_for("admin_dashboard"))
    return render_template("fortune_form.html", fortune=None)


@app.route("/admin/fortune/<int:fortune_id>/edit", methods=["GET", "POST"])
@login_required
def edit_fortune(fortune_id):
    admin_required()
    fortune = db.session.get(Fortune, fortune_id)
    if fortune is None:
        abort(404)
    if request.method == "POST":
        content = request.form.get("content", "").strip()
        category = request.form.get("category", "General").strip() or "General"
        if not content:
            flash("Fortune text cannot be empty.", "error")
        elif len(content) > 500:
            flash("Fortune must be 500 characters or fewer.", "error")
        elif len(category) > 50:
            flash("Category must be 50 characters or fewer.", "error")
        else:
            fortune.content = content
            fortune.category = category
            db.session.commit()
            flash("Fortune updated.", "success")
            return redirect(url_for("admin_dashboard"))
    return render_template("fortune_form.html", fortune=fortune)


@app.route("/admin/fortune/<int:fortune_id>/delete", methods=["POST"])
@login_required
def delete_fortune(fortune_id):
    admin_required()
    fortune = db.session.get(Fortune, fortune_id)
    if fortune is None:
        abort(404)
    db.session.delete(fortune)
    db.session.commit()
    flash("Fortune deleted.", "success")
    return redirect(url_for("admin_dashboard"))


@app.errorhandler(403)
def forbidden(_error):
    return render_template("error.html", code=403, message="You do not have permission to view this page."), 403


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="The page or fortune could not be found."), 404


@app.errorhandler(429)
def too_many_requests(_error):
    response = make_response(render_template(
        "error.html", code=429,
        message="Too many failed sign-in attempts. Please wait up to 5 minutes and try again."
    ), 429)
    response.headers["Retry-After"] = str(int(LOGIN_WINDOW.total_seconds()))
    return response


def initialise_database():
    with app.app_context():
        db.create_all()
        if Fortune.query.count() == 0:
            starter_fortunes = [
                ("A small step today can lead to a big change tomorrow.", "Motivation"),
                ("Good things often arrive when you least expect them.", "Life"),
                ("Your curiosity will open an unexpected door.", "Adventure"),
                ("A kind word can change someone's entire day.", "Kindness"),
                ("The best time to begin is before you feel ready.", "Motivation"),
                ("An old friend may bring a new opportunity.", "Friendship"),
            ]
            for content, category in starter_fortunes:
                db.session.add(Fortune(content=content, category=category, approved=True))
        db.session.commit()


@app.cli.command("init-db")
def init_db_command():
    """Create tables and seed the starter fortunes."""
    initialise_database()
    print("Database initialized.")


@app.cli.command("create-admin")
def create_admin_command():
    """Create a new admin or promote an existing account with a new password."""
    import getpass

    username = input("Admin username (3-30 chars): ").strip()
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Set a strong admin password (12+ chars): ")
    confirm = getpass.getpass("Confirm password: ")

    if not USERNAME_RE.fullmatch(username):
        print("Invalid username format.")
        return
    if not valid_email(email):
        print("Invalid email address.")
        return
    if not valid_password(password) or password != confirm:
        print("Password does not meet policy or confirmation does not match.")
        return

    with app.app_context():
        user = User.query.filter(
            (User.username == username) | (User.email == email)
        ).first()
        if user:
            if user.username != username or user.email != email:
                print("Username/email belongs to a different account.")
                return
            user.role = "admin"
            user.set_password(password)
        else:
            user = User(username=username, email=email, role="admin")
            user.set_password(password)
            db.session.add(user)
        # Changing credentials invalidates all sessions for this account.
        LoginSession.query.filter_by(user_id=user.id, revoked=False).update(
            {"revoked": True}, synchronize_session=False
        )
        db.session.commit()
        print(f"Admin account '{username}' created/updated. Sign in with the password you set.")


if __name__ == "__main__":
    initialise_database()
    # Do not use Flask/Werkzeug's development server for the v1 run command.
    # Waitress is the included WSGI server; TLS should terminate at the HTTPS proxy.
    from waitress import serve
    serve(
        app,
        host=os.environ.get("COOKIE_SESH_BIND", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        ident="",
    )