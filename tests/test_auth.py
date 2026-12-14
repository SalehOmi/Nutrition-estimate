"""Backend tests for accounts, roles and passwords."""
import sqlite3

import pytest

from backend import auth
from backend import exercise as ex


@pytest.fixture
def users(isolated_db):
    return auth.UserStore(isolated_db)


def test_passwords_are_hashed(users, isolated_db):
    users.register("omi", "secret123", "secret123", 23, 58, "female")
    stored = sqlite3.connect(isolated_db).execute("SELECT password_hash FROM app_user WHERE username='omi'").fetchone()[0]
    assert "secret123" not in stored and stored.startswith("pbkdf2_sha256$")
    assert auth.verify_password("secret123", stored) and not auth.verify_password("wrong", stored)


def test_default_admin_is_created_once(users, isolated_db):
    auth.UserStore(isolated_db)
    admins = [u for u in users.list_users() if u["is_admin"]]
    assert [a["username"] for a in admins] == ["admin"]
    assert admins[0]["must_change_password"] and admins[0]["age"] is None


def test_default_admin_from_environment(isolated_db, monkeypatch):
    monkeypatch.setenv("MEALWISE_ADMIN_USERNAME", "boss")
    monkeypatch.setenv("MEALWISE_ADMIN_PASSWORD", "verysecret9")
    store = auth.UserStore(isolated_db)
    user, error = store.authenticate("boss", "verysecret9", "admin")
    assert error is None and not user["must_change_password"]


def test_register_creates_regular_user_with_profile(users):
    user = users.register("omi", "secret123", "secret123", 23, 58.5, "Female", "Omi")
    assert (user["age"], user["weight_kg"], user["gender"], user["is_admin"]) == (23, 58.5, "female", False)


@pytest.mark.parametrize("kwargs,message", [
    (dict(age=None), "Age"), (dict(age=5), "Age"), (dict(age=22.5), "Age"),
    (dict(weight_kg=None), "Weight"), (dict(weight_kg=500), "Weight"),
    (dict(gender=None), "gender"), (dict(gender="other"), "gender"),
    (dict(username="a"), "Username"), (dict(password="short", confirm="short"), "8 characters"),
    (dict(confirm="different1"), "do not match"),
])
def test_register_validation(users, kwargs, message):
    data = {**dict(username="omi", password="secret123", confirm="secret123", age=23, weight_kg=58, gender="female"), **kwargs}
    with pytest.raises(ex.ValidationError, match=message):
        users.register(**data)


def test_duplicate_username(users):
    users.register("omi", "secret123", "secret123", 23, 58, "female")
    with pytest.raises(ex.ValidationError, match="taken"):
        users.register("OMI", "secret123", "secret123", 23, 58, "female")


def test_role_checked_at_login(users):
    users.register("omi", "secret123", "secret123", 23, 58, "female")
    assert users.authenticate("omi", "secret123", "user")[1] is None
    assert "not an admin" in users.authenticate("omi", "secret123", "admin")[1]
    assert "admin account" in users.authenticate("admin", "admin12345", "user")[1]
    assert users.authenticate("admin", "admin12345", "admin")[1] is None
    assert users.authenticate("omi", "nope", "user") == (None, "Wrong username or password.")
    assert users.authenticate("ghost", "nope", "user") == (None, "Wrong username or password.")


def test_change_password(users):
    admin = users.authenticate("admin", "admin12345", "admin")[0]
    with pytest.raises(ex.ValidationError, match="current password"):
        users.change_password(admin["id"], "wrong", "newpass123", "newpass123")
    updated = users.change_password(admin["id"], "admin12345", "newpass123", "newpass123")
    assert not updated["must_change_password"]
    assert users.authenticate("admin", "newpass123", "admin")[1] is None


def test_upgrade_from_first_login_version(isolated_db):
    conn = sqlite3.connect(isolated_db)
    conn.executescript("""
    CREATE TABLE app_user (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      password_hash TEXT NOT NULL, display_name TEXT NOT NULL, age INTEGER NOT NULL, weight_kg REAL NOT NULL,
      gender TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
    """)
    conn.execute("INSERT INTO app_user VALUES (1, 'omi', ?, 'Omi', 23, 58, 'female', 1, 'x', 'x')",
                 (auth.hash_password("secret123"),))
    conn.commit(); conn.close()
    store = auth.UserStore(isolated_db)
    omi = store.get(1)
    assert omi["username"] == "omi" and omi["age"] == 23 and omi["is_admin"]
    # an admin already existed, so no default admin is added
    assert [u["username"] for u in store.list_users()] == ["omi"]


def test_login_token(users, monkeypatch):
    omi = users.register("omi", "secret123", "secret123", 23, 58, "female")
    token = users.start_login(omi["id"])
    assert users.login_user(token) == omi
    assert users.login_user("wrong") is None and users.login_user(None) is None
    with users.connect() as conn:  # the token itself is never stored
        assert token not in [r["token_hash"] for r in conn.execute("SELECT token_hash FROM login_session")]
    users.end_login(token)
    assert users.login_user(token) is None

    old = users.start_login(omi["id"])
    users.change_password(omi["id"], "secret123", "newpass123", "newpass123")
    assert users.login_user(old) is None

    monkeypatch.setattr(auth, "LOGIN_DAYS", -1)
    assert users.login_user(users.start_login(omi["id"])) is None


def test_page_is_restored_only_if_known():
    from test_app import app
    assert app().query_params["page"] == ["Dashboard"]


@pytest.mark.parametrize("page, shown", [("Barcode", "Barcode"), ("Add exercise", "Add exercise"), ("<b>x</b>", "Dashboard")])
def test_reload_opens_the_same_page(page, shown):
    from streamlit.testing.v1 import AppTest
    from test_app import APP
    store = auth.UserStore(ex.default_db_path())
    user = store.register("omi", "secret123", "secret123", 23, 58, "female")
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.user, at.session_state.user_id = user, str(user["id"])
    at.query_params["page"] = page
    at.run()
    assert not at.exception
    assert at.session_state.page == shown
