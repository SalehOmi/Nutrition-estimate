"""The database connection.

On your own computer the data is in a SQLite file. Online, set DATABASE_URL to a MySQL or
TiDB Cloud address (mysql://user:password@host:4000/database) and the same code uses that.
The SQL in this project is written for SQLite; ``to_mysql`` changes the few parts that differ.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urlparse

try:
    import pymysql
    IntegrityError = (sqlite3.IntegrityError, pymysql.err.IntegrityError)
    MissingTable = (sqlite3.OperationalError, pymysql.err.ProgrammingError)
except ImportError:  # only needed online
    pymysql = None
    IntegrityError = (sqlite3.IntegrityError,)
    MissingTable = (sqlite3.OperationalError,)

LONG_TEXT = ('meal', 'note', 'per_100')  # columns that can be longer than 255 characters
_local = threading.local()
_ready = set()


def online():
    return bool(os.environ.get('DATABASE_URL'))


def to_mysql(sql):
    if re.match(r'\s*PRAGMA', sql):
        return ''
    if re.match(r'\s*CREATE TABLE', sql):
        sql = sql.replace('INTEGER PRIMARY KEY AUTOINCREMENT', 'BIGINT PRIMARY KEY AUTO_INCREMENT')
        sql = sql.replace('COLLATE NOCASE', 'COLLATE utf8mb4_general_ci').replace(' REAL', ' DOUBLE')
        sql = re.sub(r'(\w+) TEXT', lambda m: f"{m[1]} {'LONGTEXT' if m[1] in LONG_TEXT else 'VARCHAR(255)'}", sql)
    sql = sql.replace('INSERT OR REPLACE', 'REPLACE')
    sql = re.sub(r'ON CONFLICT\s*\([^)]*\) DO UPDATE SET', 'ON DUPLICATE KEY UPDATE', sql)
    sql = re.sub(r'excluded\.(\w+)', r'VALUES(\1)', sql)
    return sql.replace('?', '%s')


class Row:
    """A result row that works like sqlite3.Row: row[0], row['name'], dict(row) and a, b = row."""

    def __init__(self, names, values):
        self._names, self._values = names, values

    def keys(self):
        return list(self._names)

    def __getitem__(self, key):
        return self._values[key if isinstance(key, int) else self._names.index(key)]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)


class Result:
    def __init__(self, cursor):
        self.lastrowid, self.rowcount = cursor.lastrowid, cursor.rowcount
        names = [column[0] for column in cursor.description or ()]
        self._rows = [Row(names, values) for values in cursor.fetchall()] if names else []

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class MySQL:
    def __init__(self):
        import ssl

        import certifi
        url = urlparse(os.environ['DATABASE_URL'])
        local = url.hostname in ('localhost', '127.0.0.1')
        self.raw = pymysql.connect(
            host=url.hostname, port=url.port or 4000, user=unquote(url.username or ''),
            password=unquote(url.password or ''), database=url.path.strip('/') or 'test', charset='utf8mb4',
            ssl=None if local else ssl.create_default_context(cafile=certifi.where()), connect_timeout=10,
            client_flag=pymysql.constants.CLIENT.FOUND_ROWS)  # rowcount = rows found, as in SQLite

    def execute(self, sql, values=()):
        sql = to_mysql(sql)
        with self.raw.cursor() as cursor:
            if sql:
                cursor.execute(sql, tuple(values) or None)
            return Result(cursor)

    def executescript(self, script):
        for statement in script.split(';'):
            if statement.strip():
                self.execute(statement)


@contextmanager
def connect(path):
    """Open the database, save the changes at the end, or undo them after an error."""
    if online():
        # Connecting takes a moment, so each thread keeps its connection for the next request.
        conn = getattr(_local, 'conn', None)
        if conn is None:
            conn = _local.conn = MySQL()
        else:
            conn.raw.ping(reconnect=True)
        try:
            yield conn
            conn.raw.commit()
        except Exception:
            conn.raw.rollback()
            raise
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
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


def first_use(tables):
    """True when these tables still have to be created. Online this is checked once per server start."""
    if not online():
        return True
    if tables in _ready:
        return False
    _ready.add(tables)
    return True
