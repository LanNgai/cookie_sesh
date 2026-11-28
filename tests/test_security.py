import os
import tempfile
from http.cookies import SimpleCookie

# Configure before importing the application.
_test_dir = tempfile.mkdtemp(prefix="cookie_sesh_v1_test_")
os.environ["SECRET_KEY"] = "test-only-key-not-for-real-use"
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_test_dir, "test.db")
os.environ["COOKIE_SESH_HTTPS"] = "0"

import app as cookie_app
from app import app, db, User, Fortune, LoginSession


def setup_function():
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    with app.app_context():
        db.drop_all()
        db.create_all()
        user = User(username="test_user", email="test@example.com", role="user")
        user.set_password("TestPassword12!")
        admin = User(username="test_admin", email="admin-test@example.com", role="admin")
        admin.set_password("AdminPassword12!")
        db.session.add_all([user, admin])
        db.session.add(Fortune(content="Test fortune", category="Test", approved=True))
        db.session.commit()


def teardown_function():
    with app.app_context():
        db.session.remove()
        db.drop_all()


def login(client, username, password):
    return client.post(
        "/login",
        data={"identity": username, "password": password},
        follow_redirects=False,
    )


def test_security_headers_are_added():
    response = app.test_client().get("/")
    assert response.headers.get("Content-Security-Policy")
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Referrer-Policy")


def test_regular_user_cannot_access_admin():
    client = app.test_client()
    login(client, "test_user", "TestPassword12!")
    response = client.get("/admin")
    assert response.status_code == 403


def test_logout_revokes_copied_session_cookie():
    client = app.test_client()
    response = login(client, "test_user", "TestPassword12!")
    cookie_header = response.headers.get("Set-Cookie", "")
    parsed = SimpleCookie()
    parsed.load(cookie_header)
    cookie_name = app.config["SESSION_COOKIE_NAME"]
    copied_cookie = parsed[cookie_name].value

    client.get("/logout")
    client.set_cookie(cookie_name, copied_cookie)
    replay = client.get("/my-fortunes", follow_redirects=False)
    assert replay.status_code == 302
    assert "/login" in replay.headers["Location"]


def test_password_policy_rejects_short_password():
    assert not cookie_app.valid_password("short")
    assert cookie_app.valid_password("LongEnoughTestPassword12!")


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
