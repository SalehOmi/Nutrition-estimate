"""Exercise & Activity Tracking for Mealwise.

This module holds everything that is not user interface:

* the default exercise catalogue with MET values (structured configuration),
* the calculation service (calories, speed, pace, goal progress, summaries),
* input validation,
* SQLite storage with per-user filtering for logs and goals.

The Streamlit pages in ``app.py`` only call into this module, so every number
shown on screen is calculated here.

Calorie formula (as specified):
    Calories = MET x 3.5 x weight (kg) / 200 x duration (minutes)

All calorie values are ESTIMATES. MET values are approximate figures based on
the Compendium of Physical Activities and differ from person to person.
"""
from __future__ import annotations

import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.paths import DATA

INTENSITIES = ('light', 'moderate', 'vigorous')
INTENSITY_LABELS = {'light': 'Light', 'moderate': 'Moderate', 'vigorous': 'Vigorous'}

# Input limits used by validation.
MIN_DURATION, MAX_DURATION = 1, 600          # minutes per session
MIN_WEIGHT, MAX_WEIGHT = 20.0, 300.0         # kg
MAX_DISTANCE = 300.0                          # km per session
MAX_STEPS = 100_000                           # per session
EARLIEST_DATE = date(2000, 1, 1)

# --------------------------------------------------------------------------
# Default catalogue (structured configuration).
# met = (light, moderate, vigorous). Approximate values based on the
# Compendium of Physical Activities. Administrators can change them on the
# "Manage activities" page; the defaults are only inserted into an empty DB.
# inputs: which optional fields the activity uses ("distance", "steps").
# max_speed: sanity limit (km/h) to reject implausible distance entries.
# --------------------------------------------------------------------------
DEFAULT_CATALOGUE = [
    {'category': 'Walking', 'icon': '🚶', 'description': 'Everyday and brisk walking.', 'activities': [
        {'name': 'Normal Walking', 'icon': '🚶', 'met': (2.8, 3.5, 4.3), 'inputs': ('distance', 'steps'), 'max_speed': 10},
        {'name': 'Brisk Walking', 'icon': '🚶‍♂️', 'met': (4.3, 5.0, 7.0), 'inputs': ('distance', 'steps'), 'max_speed': 10},
    ]},
    {'category': 'Running', 'icon': '🏃', 'description': 'Jogging and running.', 'activities': [
        {'name': 'Jogging', 'icon': '🏃', 'met': (6.0, 7.0, 8.0), 'inputs': ('distance', 'steps'), 'max_speed': 25},
        {'name': 'Running', 'icon': '🏃‍♂️', 'met': (8.3, 9.8, 11.0), 'inputs': ('distance', 'steps'), 'max_speed': 30},
    ]},
    {'category': 'Cycling', 'icon': '🚴', 'description': 'Outdoor and indoor cycling.', 'activities': [
        {'name': 'Outdoor Cycling', 'icon': '🚴', 'met': (5.8, 8.0, 10.0), 'inputs': ('distance',), 'max_speed': 70},
        {'name': 'Stationary Cycling', 'icon': '🚲', 'met': (3.5, 6.8, 8.8), 'inputs': ('distance',), 'max_speed': 70},
    ]},
    {'category': 'Gym', 'icon': '🏋️', 'description': 'Strength and machine workouts.', 'activities': [
        {'name': 'Weight Training', 'icon': '🏋️', 'met': (3.5, 5.0, 6.0), 'inputs': (), 'max_speed': None},
        {'name': 'Treadmill', 'icon': '🏃‍♀️', 'met': (4.3, 6.0, 9.0), 'inputs': ('distance', 'steps'), 'max_speed': 30},
    ]},
    {'category': 'Sports', 'icon': '⚽', 'description': 'Team and racket sports.', 'activities': [
        {'name': 'Football', 'icon': '⚽', 'met': (5.0, 7.0, 10.0), 'inputs': (), 'max_speed': None},
        {'name': 'Cricket', 'icon': '🏏', 'met': (3.3, 4.8, 6.0), 'inputs': (), 'max_speed': None},
        {'name': 'Badminton', 'icon': '🏸', 'met': (4.5, 5.5, 7.0), 'inputs': (), 'max_speed': None},
        {'name': 'Basketball', 'icon': '🏀', 'met': (4.5, 6.5, 8.0), 'inputs': (), 'max_speed': None},
    ]},
    {'category': 'Fitness', 'icon': '🧘', 'description': 'Flexibility and aerobic classes.', 'activities': [
        {'name': 'Yoga', 'icon': '🧘', 'met': (2.0, 2.5, 4.0), 'inputs': (), 'max_speed': None},
        {'name': 'Stretching', 'icon': '🤸', 'met': (2.0, 2.3, 2.8), 'inputs': (), 'max_speed': None},
        {'name': 'Aerobics', 'icon': '💃', 'met': (5.0, 7.3, 8.5), 'inputs': (), 'max_speed': None},
    ]},
    {'category': 'Water Activity', 'icon': '🏊', 'description': 'Swimming.', 'activities': [
        {'name': 'Swimming', 'icon': '🏊', 'met': (6.0, 8.3, 9.8), 'inputs': ('distance',), 'max_speed': 10},
    ]},
]


class ValidationError(ValueError):
    """Raised with a list of readable messages when input is invalid."""

    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__('; '.join(self.errors))


class NotFound(LookupError):
    """Raised when a record does not exist for the current user."""


# --------------------------------------------------------------------------
# Calculation service (pure functions, no database).
# --------------------------------------------------------------------------
def _positive(value, name):
    if value is None:
        raise ValidationError([f'{name} is required.'])
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValidationError([f'{name} must be a number.']) from None
    if value != value or value <= 0:  # NaN or non-positive
        raise ValidationError([f'{name} must be greater than zero.'])
    return value


def calculate_calories(met, weight_kg, duration_minutes):
    """Estimated kcal = MET x 3.5 x weight / 200 x minutes, rounded to a whole kcal."""
    met = _positive(met, 'MET value')
    weight_kg = _positive(weight_kg, 'Weight')
    duration_minutes = _positive(duration_minutes, 'Duration')
    return round(met * 3.5 * weight_kg / 200 * duration_minutes)


def calculate_speed(distance_km, duration_minutes):
    """Average speed in km/h, or None when distance or duration is missing/zero."""
    if not distance_km or not duration_minutes or distance_km <= 0 or duration_minutes <= 0:
        return None
    return round(float(distance_km) / (float(duration_minutes) / 60), 1)


def calculate_pace(duration_minutes, distance_km):
    """Pace in minutes per km, or None when distance or duration is missing/zero."""
    if not distance_km or not duration_minutes or distance_km <= 0 or duration_minutes <= 0:
        return None
    return round(float(duration_minutes) / float(distance_km), 2)


def format_pace(pace):
    """6.5 -> '6:30 min/km'."""
    if pace is None:
        return '—'
    minutes = int(pace)
    seconds = int(round((pace - minutes) * 60))
    if seconds == 60:
        minutes, seconds = minutes + 1, 0
    return f'{minutes}:{seconds:02d} min/km'


def goal_progress(actual, goal):
    """Return (fraction for a progress bar capped at 1, percent uncapped) or None without a goal."""
    if not goal or goal <= 0:
        return None
    actual = actual or 0
    return min(actual / goal, 1.0), round(actual / goal * 100)


def week_bounds(day):
    start = day - timedelta(days=day.weekday())  # Monday
    return start, start + timedelta(days=6)


def month_bounds(day):
    start = day.replace(day=1)
    next_month = (start + timedelta(days=32)).replace(day=1)
    return start, next_month - timedelta(days=1)


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def validate_log(activity, data, today=None):
    """Validate and clean a log entry for ``activity`` (a dict from the store).

    Returns a clean dict. Raises ValidationError listing every problem.
    Fields the activity does not support must be left empty.
    """
    today = today or date.today()
    errors = []
    clean = {}

    if activity is None:
        raise ValidationError(['Choose an activity.'])
    if not activity.get('is_active', True):
        errors.append(f"{activity['name']} is not available right now.")

    try:
        day = _as_date(data.get('date'))
        if day > today:
            errors.append('Exercise date cannot be in the future.')
        elif day < EARLIEST_DATE:
            errors.append('Exercise date is too far in the past.')
        clean['date'] = day
    except (TypeError, ValueError):
        errors.append('Enter a valid exercise date.')

    def number(key, label, low, high, integer=False, required=True):
        raw = data.get(key)
        if raw in (None, ''):
            if required:
                errors.append(f'{label} is required.')
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            errors.append(f'{label} must be a number.')
            return None
        if value != value:
            errors.append(f'{label} must be a number.')
            return None
        if integer and value != int(value):
            errors.append(f'{label} must be a whole number.')
            return None
        if not low <= value <= high:
            errors.append(f'{label} must be between {low:g} and {high:g}.')
            return None
        return int(value) if integer else value

    clean['duration_minutes'] = number('duration_minutes', 'Duration (minutes)', MIN_DURATION, MAX_DURATION)
    clean['weight_kg'] = number('weight_kg', 'Body weight (kg)', MIN_WEIGHT, MAX_WEIGHT)

    intensity = data.get('intensity') or 'moderate'
    if intensity not in INTENSITIES:
        errors.append('Choose light, moderate or vigorous intensity.')
    clean['intensity'] = intensity

    supports_distance = bool(activity.get('supports_distance'))
    supports_steps = bool(activity.get('supports_steps'))

    distance = data.get('distance_km')
    if distance in (None, '', 0, 0.0):
        clean['distance_km'] = None
    elif not supports_distance:
        errors.append(f"Distance is not recorded for {activity['name']}.")
        clean['distance_km'] = None
    else:
        clean['distance_km'] = number('distance_km', 'Distance (km)', 0.01, MAX_DISTANCE, required=False)

    steps = data.get('steps')
    if steps in (None, '', 0):
        clean['steps'] = None
    elif not supports_steps:
        errors.append(f"Steps are not recorded for {activity['name']}.")
        clean['steps'] = None
    else:
        clean['steps'] = number('steps', 'Steps', 1, MAX_STEPS, integer=True, required=False)

    speed = calculate_speed(clean.get('distance_km'), clean.get('duration_minutes'))
    max_speed = activity.get('max_speed_kmh')
    if speed is not None and max_speed and speed > max_speed:
        errors.append(
            f"{clean['distance_km']:g} km in {clean['duration_minutes']:g} min is {speed:g} km/h, "
            f"which is not realistic for {activity['name']} (max {max_speed:g} km/h). Check distance and duration."
        )

    if errors:
        raise ValidationError(errors)
    return clean


def validate_goals(daily_duration_goal, weekly_duration_goal, daily_step_goal=None):
    errors = []
    clean = {}
    for key, label, value, low, high in [
        ('daily_duration_goal', 'Daily exercise goal (minutes)', daily_duration_goal, 1, 600),
        ('weekly_duration_goal', 'Weekly exercise goal (minutes)', weekly_duration_goal, 1, 4200),
    ]:
        try:
            value = int(value)
            if not low <= value <= high:
                raise ValueError
            clean[key] = value
        except (TypeError, ValueError):
            errors.append(f'{label} must be a whole number between {low} and {high}.')
    if daily_step_goal in (None, '', 0):
        clean['daily_step_goal'] = None
    else:
        try:
            value = int(daily_step_goal)
            if not 100 <= value <= MAX_STEPS:
                raise ValueError
            clean['daily_step_goal'] = value
        except (TypeError, ValueError):
            errors.append(f'Daily step goal must be a whole number between 100 and {MAX_STEPS:,}, or left empty.')
    if not errors and clean['weekly_duration_goal'] < clean['daily_duration_goal']:
        errors.append('Weekly goal should not be smaller than the daily goal.')
    if errors:
        raise ValidationError(errors)
    return clean


def summarize(logs, start=None, end=None, today=None):
    """Aggregate a list of log dicts.

    Distance and steps totals only include sessions where they were recorded,
    and are None when nothing was recorded (never invented from duration).
    Average daily duration is divided by the days in the range, counting only
    days up to today for ranges that end in the future.
    """
    today = today or date.today()
    distances = [l['distance_km'] for l in logs if l.get('distance_km')]
    steps = [l['steps'] for l in logs if l.get('steps')]
    total_duration = sum(l['duration_minutes'] for l in logs)
    total_distance = round(sum(distances), 2) if distances else None
    distance_duration = sum(l['duration_minutes'] for l in logs if l.get('distance_km'))

    counts = Counter(l['activity_name'] for l in logs)
    minutes_by_activity = defaultdict(float)
    for l in logs:
        minutes_by_activity[l['activity_name']] += l['duration_minutes']
    most_frequent = None
    if counts:
        most_frequent = sorted(counts, key=lambda n: (-counts[n], -minutes_by_activity[n], n))[0]

    days = None
    if start and end:
        last = min(end, today) if start <= today else end
        days = max((last - start).days + 1, 1)

    return {
        'sessions': len(logs),
        'duration_minutes': round(total_duration),
        'calories': round(sum(l['estimated_calories'] for l in logs)),
        'distance_km': total_distance,
        'steps': sum(steps) if steps else None,
        'average_speed': calculate_speed(total_distance, distance_duration),
        'average_daily_minutes': round(total_duration / days) if days else None,
        'most_frequent_activity': most_frequent,
        'most_frequent_count': counts[most_frequent] if most_frequent else 0,
        'days': days,
    }


def daily_series(logs, start, end):
    """One row per calendar day in [start, end] with minutes, kcal and steps."""
    rows = {}
    day = start
    while day <= end:
        rows[day] = {'date': day, 'duration_minutes': 0, 'calories': 0, 'steps': 0, 'sessions': 0}
        day += timedelta(days=1)
    for l in logs:
        d = _as_date(l['date'])
        if d in rows:
            rows[d]['duration_minutes'] += l['duration_minutes']
            rows[d]['calories'] += l['estimated_calories']
            rows[d]['steps'] += l.get('steps') or 0
            rows[d]['sessions'] += 1
    return list(rows.values())


def weekly_series(logs, start, end):
    """One row per Monday-based week overlapping [start, end]."""
    rows = {}
    week = week_bounds(start)[0]
    while week <= end:
        rows[week] = {'week_start': week, 'duration_minutes': 0, 'calories': 0, 'sessions': 0, 'distance_km': 0.0}
        week += timedelta(days=7)
    for l in logs:
        d = _as_date(l['date'])
        if start <= d <= end:
            key = week_bounds(d)[0]
            rows[key]['duration_minutes'] += l['duration_minutes']
            rows[key]['calories'] += l['estimated_calories']
            rows[key]['sessions'] += 1
            rows[key]['distance_km'] += l.get('distance_km') or 0
    return list(rows.values())


def category_distribution(logs):
    """Minutes and sessions per category."""
    totals = defaultdict(lambda: {'duration_minutes': 0, 'sessions': 0})
    for l in logs:
        totals[l['category_name']]['duration_minutes'] += l['duration_minutes']
        totals[l['category_name']]['sessions'] += 1
    return [{'category': k, **v} for k, v in sorted(totals.items(), key=lambda kv: -kv[1]['duration_minutes'])]


# --------------------------------------------------------------------------
# SQLite storage.
# --------------------------------------------------------------------------
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS exercise_category (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT '',
    icon TEXT NOT NULL DEFAULT '🏅',
    is_active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS exercise_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES exercise_category(id) ON DELETE RESTRICT,
    name TEXT NOT NULL COLLATE NOCASE,
    icon TEXT NOT NULL DEFAULT '🏅',
    met_light REAL NOT NULL CHECK (met_light > 0 AND met_light <= 25),
    met_moderate REAL NOT NULL CHECK (met_moderate > 0 AND met_moderate <= 25),
    met_vigorous REAL NOT NULL CHECK (met_vigorous > 0 AND met_vigorous <= 25),
    supports_distance INTEGER NOT NULL DEFAULT 0,
    supports_steps INTEGER NOT NULL DEFAULT 0,
    max_speed_kmh REAL,
    is_active INTEGER NOT NULL DEFAULT 1,
    UNIQUE (category_id, name)
);
CREATE TABLE IF NOT EXISTS exercise_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    activity_id INTEGER NOT NULL REFERENCES exercise_activity(id) ON DELETE RESTRICT,
    date TEXT NOT NULL,
    duration_minutes REAL NOT NULL CHECK (duration_minutes > 0),
    weight_kg REAL NOT NULL CHECK (weight_kg > 0),
    distance_km REAL CHECK (distance_km IS NULL OR distance_km > 0),
    steps INTEGER CHECK (steps IS NULL OR steps > 0),
    intensity TEXT NOT NULL CHECK (intensity IN ('light', 'moderate', 'vigorous')),
    met_value REAL NOT NULL,
    estimated_calories INTEGER NOT NULL CHECK (estimated_calories >= 0),
    average_speed REAL,
    pace REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exercise_log_user_date ON exercise_log (user_id, date);
CREATE INDEX IF NOT EXISTS idx_exercise_log_activity ON exercise_log (activity_id);
CREATE TABLE IF NOT EXISTS exercise_goal (
    user_id TEXT PRIMARY KEY,
    daily_duration_goal INTEGER NOT NULL CHECK (daily_duration_goal > 0),
    weekly_duration_goal INTEGER NOT NULL CHECK (weekly_duration_goal > 0),
    daily_step_goal INTEGER CHECK (daily_step_goal IS NULL OR daily_step_goal > 0),
    updated_at TEXT NOT NULL
);
"""
SCHEMA_VERSION = 1

LOG_SELECT = """
SELECT l.*, a.name AS activity_name, a.icon AS activity_icon,
       c.id AS category_id, c.name AS category_name
FROM exercise_log l
JOIN exercise_activity a ON a.id = l.activity_id
JOIN exercise_category c ON c.id = a.category_id
"""


def default_db_path():
    return Path(os.environ.get('MEALWISE_DB_PATH') or DATA / 'mealwise.db')


@dataclass
class ExerciseStore:
    """All database access. Every log and goal method takes ``user_id`` and
    only ever reads or changes rows that belong to that user."""

    path: Path

    def __post_init__(self):
        self.path = Path(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.migrate()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---- migrations / seed ------------------------------------------------
    def migrate(self):
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            row = conn.execute('SELECT MAX(version) FROM schema_version').fetchone()
            if not row[0]:
                conn.execute('INSERT INTO schema_version (version) VALUES (?)', (SCHEMA_VERSION,))
            if conn.execute('SELECT COUNT(*) FROM exercise_category').fetchone()[0] == 0:
                self._seed(conn)

    def _seed(self, conn):
        for cat in DEFAULT_CATALOGUE:
            cur = conn.execute(
                'INSERT INTO exercise_category (name, description, icon) VALUES (?, ?, ?)',
                (cat['category'], cat['description'], cat['icon']),
            )
            for act in cat['activities']:
                conn.execute(
                    'INSERT INTO exercise_activity (category_id, name, icon, met_light, met_moderate, met_vigorous, '
                    'supports_distance, supports_steps, max_speed_kmh) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (cur.lastrowid, act['name'], act['icon'], *act['met'],
                     int('distance' in act['inputs']), int('steps' in act['inputs']), act['max_speed']),
                )

    # ---- catalogue (admin) -----------------------------------------------
    def categories(self, include_inactive=False):
        sql = 'SELECT * FROM exercise_category' + ('' if include_inactive else ' WHERE is_active = 1') + ' ORDER BY id'
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql)]

    def activities(self, category_id=None, include_inactive=False):
        sql = ('SELECT a.*, c.name AS category_name FROM exercise_activity a '
               'JOIN exercise_category c ON c.id = a.category_id WHERE 1=1')
        params = []
        if not include_inactive:
            sql += ' AND a.is_active = 1 AND c.is_active = 1'
        if category_id is not None:
            sql += ' AND a.category_id = ?'
            params.append(category_id)
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql + ' ORDER BY a.category_id, a.id', params)]

    def activity(self, activity_id):
        with self.connect() as conn:
            row = conn.execute(
                'SELECT a.*, c.name AS category_name, (a.is_active AND c.is_active) AS available '
                'FROM exercise_activity a JOIN exercise_category c ON c.id = a.category_id WHERE a.id = ?',
                (activity_id,),
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data['is_active'] = bool(data.pop('available'))
        return data

    def save_category(self, name, description='', icon='🏅', is_active=True, category_id=None):
        name = (name or '').strip()
        if not name:
            raise ValidationError(['Category name is required.'])
        try:
            with self.connect() as conn:
                if category_id is None:
                    return conn.execute(
                        'INSERT INTO exercise_category (name, description, icon, is_active) VALUES (?, ?, ?, ?)',
                        (name, description.strip(), icon or '🏅', int(is_active)),
                    ).lastrowid
                cur = conn.execute(
                    'UPDATE exercise_category SET name = ?, description = ?, icon = ?, is_active = ? WHERE id = ?',
                    (name, description.strip(), icon or '🏅', int(is_active), category_id),
                )
                if cur.rowcount == 0:
                    raise NotFound('Category not found.')
                return category_id
        except sqlite3.IntegrityError:
            raise ValidationError([f'A category named "{name}" already exists.']) from None

    def save_activity(self, category_id, name, met_light, met_moderate, met_vigorous, supports_distance=False,
                      supports_steps=False, icon='🏅', max_speed_kmh=None, is_active=True, activity_id=None):
        errors = []
        name = (name or '').strip()
        if not name:
            errors.append('Activity name is required.')
        mets = []
        for label, value in [('Light', met_light), ('Moderate', met_moderate), ('Vigorous', met_vigorous)]:
            try:
                value = float(value)
                if not 0.9 <= value <= 25:
                    raise ValueError
                mets.append(value)
            except (TypeError, ValueError):
                errors.append(f'{label} MET must be between 0.9 and 25.')
        if len(mets) == 3 and not mets[0] <= mets[1] <= mets[2]:
            errors.append('MET values should increase from light to moderate to vigorous.')
        if max_speed_kmh in ('', 0):
            max_speed_kmh = None
        if errors:
            raise ValidationError(errors)
        values = (category_id, name, icon or '🏅', *mets, int(bool(supports_distance)),
                  int(bool(supports_steps)), max_speed_kmh, int(bool(is_active)))
        try:
            with self.connect() as conn:
                if activity_id is None:
                    return conn.execute(
                        'INSERT INTO exercise_activity (category_id, name, icon, met_light, met_moderate, met_vigorous, '
                        'supports_distance, supports_steps, max_speed_kmh, is_active) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        values,
                    ).lastrowid
                cur = conn.execute(
                    'UPDATE exercise_activity SET category_id = ?, name = ?, icon = ?, met_light = ?, met_moderate = ?, '
                    'met_vigorous = ?, supports_distance = ?, supports_steps = ?, max_speed_kmh = ?, is_active = ? '
                    'WHERE id = ?', (*values, activity_id),
                )
                if cur.rowcount == 0:
                    raise NotFound('Activity not found.')
                return activity_id
        except sqlite3.IntegrityError:
            raise ValidationError([f'"{name}" already exists in this category, or the category is invalid.']) from None

    # ---- logs ----------------------------------------------------------------
    @staticmethod
    def met_for(activity, intensity):
        return activity[f'met_{intensity}']

    def _computed(self, activity, clean):
        met = self.met_for(activity, clean['intensity'])
        return {
            'met_value': met,
            'estimated_calories': calculate_calories(met, clean['weight_kg'], clean['duration_minutes']),
            'average_speed': calculate_speed(clean['distance_km'], clean['duration_minutes']),
            'pace': calculate_pace(clean['duration_minutes'], clean['distance_km']),
        }

    def create_log(self, user_id, activity_id, data, today=None):
        activity = self.activity(activity_id)
        clean = validate_log(activity, data, today)
        calc = self._computed(activity, clean)
        now = datetime.now().isoformat(timespec='seconds')
        with self.connect() as conn:
            log_id = conn.execute(
                'INSERT INTO exercise_log (user_id, activity_id, date, duration_minutes, weight_kg, distance_km, steps, '
                'intensity, met_value, estimated_calories, average_speed, pace, created_at, updated_at) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (user_id, activity_id, clean['date'].isoformat(), clean['duration_minutes'], clean['weight_kg'],
                 clean['distance_km'], clean['steps'], clean['intensity'], calc['met_value'],
                 calc['estimated_calories'], calc['average_speed'], calc['pace'], now, now),
            ).lastrowid
        return self.get_log(user_id, log_id)

    def get_log(self, user_id, log_id):
        with self.connect() as conn:
            row = conn.execute(LOG_SELECT + ' WHERE l.id = ? AND l.user_id = ?', (log_id, user_id)).fetchone()
        if row is None:
            raise NotFound('Exercise record not found.')
        data = dict(row)
        data['date'] = _as_date(data['date'])
        return data

    def update_log(self, user_id, log_id, activity_id, data, today=None):
        existing = self.get_log(user_id, log_id)  # raises NotFound for other users' rows
        activity = self.activity(activity_id)
        if activity is not None and activity_id == existing['activity_id']:
            activity = {**activity, 'is_active': True}  # allow editing a log of a since-retired activity
        clean = validate_log(activity, data, today)
        calc = self._computed(activity, clean)
        with self.connect() as conn:
            conn.execute(
                'UPDATE exercise_log SET activity_id = ?, date = ?, duration_minutes = ?, weight_kg = ?, distance_km = ?, '
                'steps = ?, intensity = ?, met_value = ?, estimated_calories = ?, average_speed = ?, pace = ?, '
                'updated_at = ? WHERE id = ? AND user_id = ?',
                (activity_id, clean['date'].isoformat(), clean['duration_minutes'], clean['weight_kg'],
                 clean['distance_km'], clean['steps'], clean['intensity'], calc['met_value'],
                 calc['estimated_calories'], calc['average_speed'], calc['pace'],
                 datetime.now().isoformat(timespec='seconds'), log_id, user_id),
            )
        return self.get_log(user_id, log_id)

    def delete_log(self, user_id, log_id):
        with self.connect() as conn:
            cur = conn.execute('DELETE FROM exercise_log WHERE id = ? AND user_id = ?', (log_id, user_id))
        if cur.rowcount == 0:
            raise NotFound('Exercise record not found.')

    def list_logs(self, user_id, start=None, end=None, category_id=None):
        sql = LOG_SELECT + ' WHERE l.user_id = ?'
        params = [user_id]
        if start:
            sql += ' AND l.date >= ?'
            params.append(_as_date(start).isoformat())
        if end:
            sql += ' AND l.date <= ?'
            params.append(_as_date(end).isoformat())
        if category_id:
            sql += ' AND c.id = ?'
            params.append(category_id)
        with self.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql + ' ORDER BY l.date DESC, l.id DESC', params)]
        for r in rows:
            r['date'] = _as_date(r['date'])
        return rows

    # ---- goals ---------------------------------------------------------------
    def get_goals(self, user_id):
        with self.connect() as conn:
            row = conn.execute('SELECT * FROM exercise_goal WHERE user_id = ?', (user_id,)).fetchone()
        return dict(row) if row else None

    def save_goals(self, user_id, daily_duration_goal, weekly_duration_goal, daily_step_goal=None):
        clean = validate_goals(daily_duration_goal, weekly_duration_goal, daily_step_goal)
        with self.connect() as conn:
            conn.execute(
                'INSERT INTO exercise_goal (user_id, daily_duration_goal, weekly_duration_goal, daily_step_goal, updated_at) '
                'VALUES (?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET '
                'daily_duration_goal = excluded.daily_duration_goal, weekly_duration_goal = excluded.weekly_duration_goal, '
                'daily_step_goal = excluded.daily_step_goal, updated_at = excluded.updated_at',
                (user_id, clean['daily_duration_goal'], clean['weekly_duration_goal'], clean['daily_step_goal'],
                 datetime.now().isoformat(timespec='seconds')),
            )
        return self.get_goals(user_id)

    # ---- dashboard / reports -----------------------------------------------
    def goal_status(self, user_id, day=None):
        """Progress toward goals using only recorded activities."""
        day = day or date.today()
        goals = self.get_goals(user_id)
        week_start, week_end = week_bounds(day)
        week_logs = self.list_logs(user_id, week_start, week_end)
        day_logs = [l for l in week_logs if l['date'] == day]
        day_minutes = sum(l['duration_minutes'] for l in day_logs)
        week_minutes = sum(l['duration_minutes'] for l in week_logs)
        recorded_steps = [l['steps'] for l in day_logs if l.get('steps')]
        day_steps = sum(recorded_steps) if recorded_steps else None
        return {
            'goals': goals,
            'day_minutes': round(day_minutes),
            'week_minutes': round(week_minutes),
            'day_steps': day_steps,
            'daily': goal_progress(day_minutes, goals and goals['daily_duration_goal']),
            'weekly': goal_progress(week_minutes, goals and goals['weekly_duration_goal']),
            'steps': goal_progress(day_steps, goals and goals['daily_step_goal']) if day_steps is not None else None,
        }

    def dashboard(self, user_id, day=None):
        day = day or date.today()
        week_start, week_end = week_bounds(day)
        today_logs = self.list_logs(user_id, day, day)
        week_logs = self.list_logs(user_id, week_start, week_end)
        return {
            'day': day,
            'today': summarize(today_logs, day, day, today=day),
            'week': summarize(week_logs, week_start, week_end, today=day),
            'goals': self.goal_status(user_id, day),
        }

    def report(self, user_id, start, end, today=None):
        start, end = _as_date(start), _as_date(end)
        if end < start:
            raise ValidationError(['The end date must be on or after the start date.'])
        if (end - start).days > 366 * 2:
            raise ValidationError(['Choose a date range of two years or less.'])
        logs = self.list_logs(user_id, start, end)
        length = (end - start).days + 1
        prev_end = start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=length - 1)
        previous = summarize(self.list_logs(user_id, prev_start, prev_end), prev_start, prev_end, today=today)
        return {
            'start': start,
            'end': end,
            'summary': summarize(logs, start, end, today=today),
            'previous': previous,
            'previous_range': (prev_start, prev_end),
            'daily': daily_series(logs, start, end),
            'weekly': weekly_series(logs, start, end),
            'categories': category_distribution(logs),
            'logs': logs,
        }

    def weekly_report(self, user_id, day=None):
        start, end = week_bounds(day or date.today())
        return self.report(user_id, start, end, today=day)

    def monthly_report(self, user_id, day=None):
        start, end = month_bounds(day or date.today())
        return self.report(user_id, start, end, today=day)
