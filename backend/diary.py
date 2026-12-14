"""Saves meals, water and notes in the SQLite database, separately for each user."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS diary_meal (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, day TEXT NOT NULL, meal TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS diary_water (
    user_id TEXT NOT NULL, day TEXT NOT NULL, ml INTEGER NOT NULL, PRIMARY KEY (user_id, day));
CREATE TABLE IF NOT EXISTS diary_note (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, day TEXT NOT NULL, note TEXT NOT NULL);
"""


def today():
    return date.today().isoformat()


class Diary:
    """One user's diary. Every query only touches rows of ``user_id``."""

    def __init__(self, path, user_id):
        self.path, self.user_id = path, str(user_id)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript(SCHEMA)

    def _read(self, sql, *values):
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute(sql, (self.user_id, *values)).fetchall()

    def _write(self, sql, *values):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(sql, (self.user_id, *values))

    # ---- meals ----
    def add_meal(self, meal):
        self._write('INSERT INTO diary_meal (user_id, day, meal) VALUES (?, ?, ?)', today(), json.dumps(meal))

    def meals(self, day=None):
        rows = self._read('SELECT id, meal FROM diary_meal WHERE user_id = ? AND day = ? ORDER BY id', day or today())
        return [{**json.loads(meal), 'id': meal_id} for meal_id, meal in rows]

    def delete_meal(self, meal_id):
        self._write('DELETE FROM diary_meal WHERE user_id = ? AND id = ?', meal_id)

    # ---- water ----
    def add_water(self, ml):
        self._write('INSERT INTO diary_water (user_id, day, ml) VALUES (?, ?, ?) '
                    'ON CONFLICT (user_id, day) DO UPDATE SET ml = ml + excluded.ml', today(), int(ml))

    def water(self):
        rows = self._read('SELECT ml FROM diary_water WHERE user_id = ? AND day = ?', today())
        return rows[0][0] if rows else 0

    def clear_water(self):
        self._write('DELETE FROM diary_water WHERE user_id = ? AND day = ?', today())

    # ---- notes ----
    def add_note(self, note):
        self._write('INSERT INTO diary_note (user_id, day, note) VALUES (?, ?, ?)', today(), note)

    def notes(self):
        rows = self._read('SELECT id, day, note FROM diary_note WHERE user_id = ? ORDER BY id DESC')
        return [{'id': note_id, 'day': day, 'note': note} for note_id, day, note in rows]

    def delete_note(self, note_id):
        self._write('DELETE FROM diary_note WHERE user_id = ? AND id = ?', note_id)
