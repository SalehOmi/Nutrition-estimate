"""User and admin accounts for Mealwise.

* Users register themselves with age, weight and gender, and log in on the
  "User login" tab.
* Admins log in on the "Admin login" tab. They manage exercise categories,
  activities and accounts, and do not have a food/exercise profile.
* A default admin is created when the database has none. Its username and
  password come from MEALWISE_ADMIN_USERNAME / MEALWISE_ADMIN_PASSWORD, or
  default to admin / admin12345, and it is asked to change the password.

Passwords are stored as salted PBKDF2-SHA256 hashes, never as plain text.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from backend.exercise import MAX_WEIGHT, MIN_WEIGHT, ValidationError

GENDERS = ('male', 'female')
MIN_AGE, MAX_AGE = 10, 120
MIN_PASSWORD = 8
LOGIN_DAYS = 7  # how long a browser stays logged in
PBKDF2_ITERATIONS = 240_000
USERNAME_RE = re.compile(r'^[A-Za-z0-9_.]{3,30}$')
DEFAULT_ADMIN_USERNAME = 'admin'
DEFAULT_ADMIN_PASSWORD = 'admin12345'

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    age INTEGER CHECK (age IS NULL OR age BETWEEN 10 AND 120),
    weight_kg REAL CHECK (weight_kg IS NULL OR weight_kg BETWEEN 20 AND 300),
    gender TEXT CHECK (gender IS NULL OR gender IN ('male', 'female')),
    is_admin INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (is_admin = 1 OR (age IS NOT NULL AND weight_kg IS NOT NULL AND gender IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS login_session (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    expires_at TEXT NOT NULL
);
"""

PUBLIC_FIELDS = ('id', 'username', 'display_name', 'age', 'weight_kg', 'gender', 'is_admin',
                 'must_change_password', 'created_at')


def hash_password(password, salt=None, iterations=PBKDF2_ITERATIONS):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), iterations).hex()
    return f'pbkdf2_sha256${iterations}${salt}${digest}'


def verify_password(password, stored):
    try:
        _, iterations, salt, digest = stored.split('$')
        candidate = hash_password(password, salt, int(iterations)).split('$')[-1]
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(candidate, digest)


def validate_profile(age, weight_kg, gender):
    errors, clean = [], {}
    try:
        age_value = float(age)
        if age_value != int(age_value) or not MIN_AGE <= age_value <= MAX_AGE:
            raise ValueError
        clean['age'] = int(age_value)
    except (TypeError, ValueError):
        errors.append(f'Age must be a whole number between {MIN_AGE} and {MAX_AGE}.')
    try:
        weight = float(weight_kg)
        if weight != weight or not MIN_WEIGHT <= weight <= MAX_WEIGHT:
            raise ValueError
        clean['weight_kg'] = round(weight, 1)
    except (TypeError, ValueError):
        errors.append(f'Weight must be between {MIN_WEIGHT:g} and {MAX_WEIGHT:g} kg.')
    gender = (gender or '').strip().lower()
    if gender not in GENDERS:
        errors.append('Choose a gender: male or female.')
    clean['gender'] = gender
    return errors, clean


def validate_credentials(username, password, confirm):
    errors = []
    if not USERNAME_RE.match((username or '').strip()):
        errors.append('Username must be 3–30 characters: letters, numbers, dots or underscores.')
    errors += validate_new_password(password, confirm)
    return errors


def validate_new_password(password, confirm):
    if len(password or '') < MIN_PASSWORD:
        return [f'Password must be at least {MIN_PASSWORD} characters.']
    if password != confirm:
        return ['The two passwords do not match.']
    return []


class UserStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- schema --------------------------------------------------------------
    def migrate(self):
        with self.connect() as conn:
            columns = {r['name']: r for r in conn.execute('PRAGMA table_info(app_user)')}
            if columns and 'must_change_password' not in columns:
                # Upgrade the first login version, where age/weight/gender were required
                # for every account and the first account was the admin.
                conn.execute('ALTER TABLE app_user RENAME TO app_user_old')
                conn.executescript(SCHEMA)
                conn.execute(
                    'INSERT INTO app_user (id, username, password_hash, display_name, age, weight_kg, gender, is_admin, '
                    'created_at, updated_at) SELECT id, username, password_hash, display_name, age, weight_kg, gender, '
                    'is_admin, created_at, updated_at FROM app_user_old'
                )
                conn.execute('DROP TABLE app_user_old')
            else:
                conn.executescript(SCHEMA)
            if conn.execute('SELECT COUNT(*) FROM app_user WHERE is_admin = 1').fetchone()[0] == 0:
                username = os.environ.get('MEALWISE_ADMIN_USERNAME') or DEFAULT_ADMIN_USERNAME
                password = os.environ.get('MEALWISE_ADMIN_PASSWORD') or DEFAULT_ADMIN_PASSWORD
                now = datetime.now().isoformat(timespec='seconds')
                try:
                    conn.execute(
                        'INSERT INTO app_user (username, password_hash, display_name, is_admin, must_change_password, '
                        'created_at, updated_at) VALUES (?, ?, ?, 1, ?, ?, ?)',
                        (username, hash_password(password), 'Administrator',
                         int(password == DEFAULT_ADMIN_PASSWORD), now, now),
                    )
                except sqlite3.IntegrityError:
                    pass  # a regular user already took that username; an admin can be added from the Users page

    @staticmethod
    def _public(row):
        if row is None:
            return None
        data = {k: row[k] for k in PUBLIC_FIELDS}
        data['is_admin'] = bool(data['is_admin'])
        data['must_change_password'] = bool(data['must_change_password'])
        return data

    # ---- accounts ------------------------------------------------------------
    def register(self, username, password, confirm, age, weight_kg, gender, display_name=None):
        """Create a regular user. Age, weight and gender are required."""
        errors = validate_credentials(username, password, confirm)
        profile_errors, clean = validate_profile(age, weight_kg, gender)
        errors += profile_errors
        if errors:
            raise ValidationError(errors)
        return self._insert(username, password, display_name, clean, is_admin=False)

    def create_admin(self, username, password, confirm, display_name=None):
        errors = validate_credentials(username, password, confirm)
        if errors:
            raise ValidationError(errors)
        return self._insert(username, password, display_name, {'age': None, 'weight_kg': None, 'gender': None}, is_admin=True)

    def _insert(self, username, password, display_name, profile, is_admin):
        username = username.strip()
        now = datetime.now().isoformat(timespec='seconds')
        try:
            with self.connect() as conn:
                user_id = conn.execute(
                    'INSERT INTO app_user (username, password_hash, display_name, age, weight_kg, gender, is_admin, '
                    'created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (username, hash_password(password), (display_name or '').strip() or username, profile['age'],
                     profile['weight_kg'], profile['gender'], int(is_admin), now, now),
                ).lastrowid
        except sqlite3.IntegrityError:
            raise ValidationError(['That username is already taken.']) from None
        return self.get(user_id)

    def authenticate(self, username, password, role='user'):
        """Return (user, error message). ``role`` is 'user' or 'admin'.

        Unknown usernames and wrong passwords get the same message. An account
        must log in on the tab for its own role."""
        with self.connect() as conn:
            row = conn.execute('SELECT * FROM app_user WHERE username = ?', ((username or '').strip(),)).fetchone()
        if row is None or not verify_password(password or '', row['password_hash']):
            return None, 'Wrong username or password.'
        user = self._public(row)
        if role == 'admin' and not user['is_admin']:
            return None, 'This is not an admin account. Use the User login tab.'
        if role == 'user' and user['is_admin']:
            return None, 'This is an admin account. Use the Admin login tab.'
        return user, None

    # ---- staying logged in after a page reload ---------------------------------
    # The browser keeps a random token; only its hash is stored here.
    @staticmethod
    def _token_hash(token):
        return hashlib.sha256((token or '').encode()).hexdigest()

    def start_login(self, user_id):
        token = secrets.token_urlsafe(32)
        now = datetime.now()
        with self.connect() as conn:
            conn.execute('DELETE FROM login_session WHERE expires_at < ?', (now.isoformat(),))
            conn.execute('INSERT INTO login_session VALUES (?, ?, ?)',
                         (self._token_hash(token), user_id, (now + timedelta(days=LOGIN_DAYS)).isoformat()))
        return token

    def login_user(self, token):
        """The user this token belongs to, or None if it is unknown, expired or logged out."""
        with self.connect() as conn:
            row = conn.execute('SELECT user_id FROM login_session WHERE token_hash = ? AND expires_at >= ?',
                               (self._token_hash(token), datetime.now().isoformat())).fetchone()
        return self.get(row['user_id']) if row else None

    def end_login(self, token):
        with self.connect() as conn:
            conn.execute('DELETE FROM login_session WHERE token_hash = ?', (self._token_hash(token),))

    def get(self, user_id):
        with self.connect() as conn:
            return self._public(conn.execute('SELECT * FROM app_user WHERE id = ?', (user_id,)).fetchone())

    def list_users(self):
        with self.connect() as conn:
            return [self._public(r) for r in conn.execute('SELECT * FROM app_user ORDER BY is_admin DESC, id')]

    def update_profile(self, user_id, display_name, age, weight_kg, gender):
        errors, clean = validate_profile(age, weight_kg, gender)
        if errors:
            raise ValidationError(errors)
        user = self.get(user_id)
        with self.connect() as conn:
            conn.execute(
                'UPDATE app_user SET display_name = ?, age = ?, weight_kg = ?, gender = ?, updated_at = ? WHERE id = ?',
                ((display_name or '').strip() or user['display_name'], clean['age'], clean['weight_kg'],
                 clean['gender'], datetime.now().isoformat(timespec='seconds'), user_id),
            )
        return self.get(user_id)

    def update_weight(self, user_id, weight_kg):
        user = self.get(user_id)
        return self.update_profile(user_id, user['display_name'], user['age'], weight_kg, user['gender'])

    def change_password(self, user_id, current, new, confirm):
        with self.connect() as conn:
            row = conn.execute('SELECT password_hash FROM app_user WHERE id = ?', (user_id,)).fetchone()
        errors = []
        if row is None or not verify_password(current or '', row['password_hash']):
            errors.append('Your current password is not correct.')
        errors += validate_new_password(new, confirm)
        if not errors and new == current:
            errors.append('Choose a new password that is different from the current one.')
        if errors:
            raise ValidationError(errors)
        with self.connect() as conn:
            conn.execute('UPDATE app_user SET password_hash = ?, must_change_password = 0, updated_at = ? WHERE id = ?',
                         (hash_password(new), datetime.now().isoformat(timespec='seconds'), user_id))
            conn.execute('DELETE FROM login_session WHERE user_id = ?', (user_id,))  # log out other browsers
        return self.get(user_id)

    def stats(self):
        with self.connect() as conn:
            users = conn.execute('SELECT COUNT(*) FROM app_user WHERE is_admin = 0').fetchone()[0]
            admins = conn.execute('SELECT COUNT(*) FROM app_user WHERE is_admin = 1').fetchone()[0]
            try:
                logs, active = conn.execute(
                    'SELECT COUNT(*), COUNT(DISTINCT user_id) FROM exercise_log').fetchone()
            except sqlite3.OperationalError:
                logs, active = 0, 0
        return {'users': users, 'admins': admins, 'exercise_logs': logs, 'users_with_exercise': active}
