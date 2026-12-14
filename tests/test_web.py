"""The website API (web/server.py) and the database translation."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import web.server as server
from backend import barcode, db

PERSON = dict(password='password123', confirm='password123', age=25, weight_kg=60, gender='male')


def member(name='omi'):
    client = TestClient(server.app)
    assert client.post('/api/register', json={'username': name, **PERSON}).status_code == 200
    return client


def admin():
    client = TestClient(server.app)
    assert client.post('/api/login', json={'username': 'admin', 'password': 'admin12345', 'role': 'admin'}).status_code == 200
    return client


def test_login_is_required():
    client = TestClient(server.app)
    for method, url in [('get', '/api/me'), ('get', '/api/today'), ('get', '/api/notes'), ('get', '/api/exercise/logs'),
                        ('get', '/api/admin/overview'), ('get', '/api/barcode/3017620422003'), ('delete', '/api/meals/1')]:
        assert getattr(client, method)(url).status_code == 401, url


def test_register_login_logout():
    client = member()
    assert 'password_hash' not in client.get('/api/me').json()
    client.post('/api/logout')
    assert client.get('/api/me').status_code == 401
    assert client.post('/api/login', json={'username': 'omi', 'password': 'wrong'}).json()['errors'] == ['Wrong username or password.']
    reply = client.post('/api/login', json={'username': 'omi', 'password': 'password123'})
    assert 'httponly' in reply.headers['set-cookie'].lower()
    assert client.post('/api/register', json={'username': 'x', **PERSON}).status_code == 422


def test_roles_are_separate():
    assert member().get('/api/admin/overview').status_code == 403
    boss = admin()
    assert boss.get('/api/today').status_code == 403
    assert boss.get('/api/admin/overview').json()['stats']['users'] == 1
    assert boss.post('/api/admin/categories', json={'name': 'Dance'}).status_code == 200
    bad = {'category_id': 999, 'name': 'X', 'met_light': 2, 'met_moderate': 3, 'met_vigorous': 4}
    assert boss.post('/api/admin/activities', json=bad).status_code == 422


def test_meal_totals_and_privacy():
    omi, other = member(), member('other')
    assert omi.post('/api/meals', json={'foods': [{'food': 'rice', 'grams': 200}, {'food': 'daal', 'grams': 100}]}).status_code == 200
    day = omi.get('/api/today').json()
    assert day['totals']['Calorie'] == 2 * 130 + 75
    assert day['meals'][0]['title'] == 'Rice, Daal'
    assert omi.post('/api/meals', json={'foods': [{'food': 'pizza', 'grams': 100}]}).status_code == 422
    assert omi.post('/api/meals', json={'foods': [{'food': 'rice', 'grams': -5}]}).status_code == 422
    other.delete(f"/api/meals/{day['meals'][0]['id']}")  # not theirs: nothing happens
    assert len(omi.get('/api/meals').json()['meals']) == 1 and other.get('/api/meals').json()['meals'] == []


def test_water_notes_and_profile():
    omi = member()
    omi.post('/api/water', json={'ml': 250})
    assert omi.post('/api/water', json={'ml': 500}).json() == {'water': 750}
    assert omi.post('/api/water', json={'ml': 99999}).status_code == 422
    omi.post('/api/notes', json={'note': '<b>hi</b>'})
    note = omi.get('/api/notes').json()[0]
    omi.delete(f"/api/notes/{note['id']}")
    assert omi.get('/api/notes').json() == []
    assert omi.put('/api/profile', json={'display_name': 'Omi', 'age': 26, 'weight_kg': 61, 'gender': 'male'}).json()['weight_kg'] == 61


def test_password_change_keeps_this_browser_logged_in():
    omi = member()
    phone = TestClient(server.app)
    phone.post('/api/login', json={'username': 'omi', 'password': 'password123'})
    data = {'current': 'password123', 'new': 'newpass456', 'confirm': 'newpass456'}
    assert omi.post('/api/password', json=data).status_code == 200
    assert omi.get('/api/me').status_code == 200 and phone.get('/api/me').status_code == 401


def test_exercise():
    omi, other = member(), member('other')
    yoga = next(a for a in omi.get('/api/exercise/activities').json() if a['name'] == 'Yoga')
    today = server.date.today().isoformat()
    log = {'activity_id': yoga['id'], 'date': today, 'duration_minutes': 60, 'weight_kg': 70}
    saved = omi.post('/api/exercise/logs', json=log).json()
    assert saved['estimated_calories'] == round(2.5 * 3.5 * 70 / 200 * 60)
    assert other.put(f"/api/exercise/logs/{saved['id']}", json=log).status_code == 404
    assert other.delete(f"/api/exercise/logs/{saved['id']}").status_code == 404
    assert omi.put('/api/exercise/goals', json={'daily': 30, 'weekly': 150}).json()['daily'][1] == 200
    assert omi.get(f'/api/exercise/report?start={today}&end={today}').json()['summary']['sessions'] == 1
    assert omi.post('/api/exercise/logs', json={**log, 'duration_minutes': None}).status_code == 422


def test_photo(monkeypatch):
    omi = member()
    picture = io.BytesIO()
    Image.new('RGB', (200, 100), 'white').save(picture, 'JPEG')
    monkeypatch.setattr(server, 'model', lambda file: None)
    monkeypatch.setattr(server.food_model, 'find_foods', lambda m, i, **k: (
        [('singara', .9, [0, 0, 100, 50]), ('singara', .6, [100, 50, 200, 100])], i))
    reply = omi.post('/api/photo', files={'file': ('a.jpg', picture.getvalue())}).json()
    assert reply['foods'] == [{'food': 'singara', 'title': 'Singara', 'confidence': .9, 'pieces': 2, 'grams': 120}]
    assert reply['boxes'][1]['box'] == [.5, .5, 1, 1]
    assert omi.post('/api/photo', files={'file': ('a.jpg', b'not a photo')}).status_code == 422


def test_real_models_run():
    omi = member()
    picture = io.BytesIO()
    Image.new('RGB', (200, 100), 'white').save(picture, 'JPEG')
    assert omi.post('/api/photo', files={'file': ('a.jpg', picture.getvalue())}).json()['foods'] == []
    assert len(omi.post('/api/photo', files={'file': ('a.jpg', picture.getvalue())}, data={'mode': 'one'}).json()['other']) == 2


def test_barcode(monkeypatch):
    omi, other = member(), member('other')

    def missing(code):
        raise barcode.ProductNotFound(code)
    monkeypatch.setattr(server.barcode, 'fetch_product', missing)
    assert omi.get('/api/barcode/894116003536').json()['unusual'] is True
    assert omi.get('/api/barcode/894116003536?any_number=true').json()['code'] == '0894116003536'
    label = {'code': '0894116003536', 'name': 'Biscuit', 'per_100': {'Calorie': 480, 'Protein': None}}
    assert omi.post('/api/products', json=label).status_code == 200
    product = omi.get('/api/barcode/894116003536?any_number=true').json()
    assert product['name'] == 'Biscuit' and product['per_100']['Protein'] is None
    assert other.get('/api/barcode/894116003536?any_number=true').status_code == 404
    assert omi.post('/api/meals/packaged', json={'product': label, 'quantity': 50, 'meal_type': 'Snacks'}).status_code == 200
    meal = omi.get('/api/meals').json()['meals'][0]
    assert (meal['title'], meal['calories'], meal['values']['Protein']) == ('Biscuit (50 g)', 240, None)


def test_online_safety(monkeypatch, isolated_db):
    monkeypatch.setenv('VERCEL', '1')
    assert TestClient(server.app).get('/api/health').status_code == 503  # no database connected yet
    from backend import auth
    assert auth.UserStore(isolated_db).list_users() == []  # the public default password is not used
    monkeypatch.setenv('MEALWISE_ADMIN_PASSWORD', 'a-long-secret')
    assert auth.UserStore(isolated_db).authenticate('admin', 'a-long-secret', 'admin')[1] is None


@pytest.mark.parametrize('sql, expected', [
    ('SELECT * FROM t WHERE a = ?', 'SELECT * FROM t WHERE a = %s'),
    ('PRAGMA foreign_keys = ON', ''),
    ('INSERT OR REPLACE INTO t VALUES (?)', 'REPLACE INTO t VALUES (%s)'),
    ('INSERT INTO w VALUES (?) ON CONFLICT (user_id, day) DO UPDATE SET ml = ml + excluded.ml',
     'INSERT INTO w VALUES (%s) ON DUPLICATE KEY UPDATE ml = ml + VALUES(ml)'),
    ('CREATE TABLE x (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL COLLATE NOCASE, meal TEXT, w REAL)',
     'CREATE TABLE x (id BIGINT PRIMARY KEY AUTO_INCREMENT, name VARCHAR(255) NOT NULL COLLATE utf8mb4_general_ci, '
     'meal LONGTEXT, w DOUBLE)'),
])
def test_mysql_translation(sql, expected):
    assert db.to_mysql(sql) == expected


def test_row_works_like_sqlite():
    row = db.Row(['id', 'name'], (1, 'a'))
    number, name = row
    assert (number, name, row[0], row['name'], dict(row)) == (1, 'a', 1, 'a', {'id': 1, 'name': 'a'})
