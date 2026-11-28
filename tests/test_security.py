"""Focused regression tests for Cookie Sesh v1 security controls.

Run from this directory with: pytest -q
"""
import os
import sys
import tempfile
from pathlib import Path
from http.cookies import SimpleCookie

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_TEST_DIR = tempfile.mkdtemp(prefix="cookie_sesh_v1_tests_")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-with-more-than-32-characters")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_TEST_DIR, "test.db")
os.environ.setdefault("COOKIE_SESH_HTTPS", "0")

import pytest
import app as cookie_app
from app import app, db, User, Fortune, LoginSession


@pytest.fixture(autouse=True)
def reset_database():
    app.config.update(TESTING=True, DEBUG=False)
    with app.app_context():
        db.drop_all()
        db.create_all()
        user = User(username="test_user", email="test@example.com", role="user")
        user.set_password("TestPassword12!")
        admin = User(username="test_admin", email="admin-test@example.com", role="admin")
        admin.set_password("AdminPassword12!")
        db.session.add_all([
            user,
            admin,
            Fortune(content="A test fortune", category="Test", approved=True),
        ])
        db.session.commit()
    yield
    with app.app_context():
        db.session.remove()
        db.drop_all()


def sign_in(client, identity="test_user", password="TestPassword12!"):
    return client.post(
        "/login",
        data={"identity": identity, "password": password},
        follow_redirects=False,
    )


def test_debug_mode_is_disabled():
    assert app.debug is False
    assert app.config["DEBUG"] is False


def test_security_and_cache_headers_are_present():
    response = app.test_client().get("/")
    assert response.headers.get("Content-Security-Policy")
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Cache-Control", "").startswith("no-store")
    assert response.headers.get("Pragma") == "no-cache"
    assert response.headers.get("Expires") == "0"


def test_cookie_flags_are_set_on_login():
    client = app.test_client()
    response = sign_in(client)
    cookie_name = app.config["SESSION_COOKIE_NAME"]
    cookie_headers = response.headers.getlist("Set-Cookie")
    session_header = next(value for value in cookie_headers if value.startswith(cookie_name + "="))
    parsed = SimpleCookie()
    parsed.load(session_header)
    cookie = parsed[cookie_name]
    assert cookie["httponly"]
    assert cookie["samesite"] == "Lax"


def test_regular_user_cannot_access_admin():
    client = app.test_client()
    sign_in(client)
    assert client.get("/admin").status_code == 403


def test_logout_revokes_a_copied_session_cookie():
    client = app.test_client()
    sign_in(client)
    cookie_name = app.config["SESSION_COOKIE_NAME"]
    copied_value = client.get_cookie(cookie_name).value

    assert client.get("/my-fortunes").status_code == 200
    client.get("/logout")
    client.set_cookie(cookie_name, copied_value)
    replay = client.get("/my-fortunes", follow_redirects=False)
    assert replay.status_code == 302
    assert "/login" in replay.headers["Location"]


def test_concurrent_sessions_are_permitted_and_independently_valid():
    first = app.test_client()
    second = app.test_client()
    sign_in(first)
    sign_in(second)
    assert first.get("/my-fortunes").status_code == 200
    assert second.get("/my-fortunes").status_code == 200
    with app.app_context():
        active = LoginSession.query.filter_by(revoked=False).count()
        assert active == 2


def test_login_rate_limit_blocks_after_five_failures_for_five_minutes():
    client = app.test_client()
    for _ in range(5):
        response = sign_in(client, password="IncorrectPassword123!")
        assert response.status_code != 429
    limited = sign_in(client, password="IncorrectPassword123!")
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["Retry-After"]) <= 300


def test_registration_rejects_invalid_email_and_short_password():
    client = app.test_client()
    response = client.post(
        "/register",
        data={
            "username": "new_user",
            "email": "not-an-email",
            "password": "short",
        },
        follow_redirects=True,
    )
    assert b"valid email" in response.data.lower()
    with app.app_context():
        assert User.query.filter_by(username="new_user").first() is None


def test_password_and_email_validation():
    assert not cookie_app.valid_password("short")
    assert not cookie_app.valid_password("123456789012")
    assert cookie_app.valid_password("LongEnoughTestPassword12!")
    assert not cookie_app.valid_email("not-an-email")
    assert cookie_app.valid_email("valid.user@example.com")


def test_hsts_is_only_sent_for_secure_requests_when_https_mode_is_enabled(monkeypatch):
    monkeypatch.setattr(cookie_app, "HTTPS_ONLY", True)
    client = app.test_client()
    https_response = client.get("/", base_url="https://localhost")
    assert https_response.headers.get("Strict-Transport-Security") == "max-age=15552000"


def test_http_redirects_to_https_when_enforcement_is_enabled(monkeypatch):
    monkeypatch.setattr(cookie_app, "HTTPS_ONLY", True)
    response = app.test_client().get("/", base_url="http://localhost")
    assert response.status_code == 308
    assert response.headers["Location"].startswith("https://")


def test_app_layer_does_not_add_technology_disclosure_headers():
    response = app.test_client().get("/")
    assert response.headers.get("X-Powered-By") is None
    assert response.headers.get("Server") is None


def test_database_initialisation_does_not_create_default_admin():
    with app.app_context():
        db.drop_all()
        db.create_all()
        cookie_app.initialise_database()
        assert User.query.filter_by(role="admin").count() == 0
