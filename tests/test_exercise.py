"""Backend tests for the exercise calculation service and storage."""
from datetime import date, timedelta

import pytest

from backend import exercise as ex

TODAY = date(2026, 12, 10)  # a Thursday


@pytest.fixture
def store(isolated_db):
    return ex.ExerciseStore(isolated_db)


def act(store, name):
    return next(a for a in store.activities(include_inactive=True) if a['name'] == name)


def log(store, name, user='alice', **data):
    payload = {'date': TODAY, 'duration_minutes': 30, 'weight_kg': 70, 'intensity': 'moderate', **data}
    return store.create_log(user, act(store, name)['id'], payload, today=TODAY)


# ---- calculations ------------------------------------------------------------
def test_calories_formula():
    # 7.0 x 3.5 x 70 / 200 x 30 = 257.25 -> 257
    assert ex.calculate_calories(7.0, 70, 30) == 257
    assert ex.calculate_calories(3.5, 60, 45) == round(3.5 * 3.5 * 60 / 200 * 45)


@pytest.mark.parametrize('met,weight,minutes', [(0, 70, 30), (7, 0, 30), (7, 70, 0), (7, -1, 30), (None, 70, 30), ('x', 70, 30)])
def test_calories_rejects_bad_input(met, weight, minutes):
    with pytest.raises(ex.ValidationError):
        ex.calculate_calories(met, weight, minutes)


def test_speed():
    assert ex.calculate_speed(5, 30) == 10.0
    assert ex.calculate_speed(3.2, 40) == 4.8


def test_pace():
    assert ex.calculate_pace(30, 5) == 6.0
    assert ex.calculate_pace(25, 4) == 6.25
    assert ex.format_pace(6.25) == '6:15 min/km'
    assert ex.format_pace(None) == '—'


@pytest.mark.parametrize('distance,minutes', [(0, 30), (None, 30), (5, 0), (5, None), (-1, 30)])
def test_speed_and_pace_avoid_division_by_zero(distance, minutes):
    assert ex.calculate_speed(distance, minutes) is None
    assert ex.calculate_pace(minutes, distance) is None


def test_goal_progress():
    assert ex.goal_progress(15, 30) == (0.5, 50)
    assert ex.goal_progress(45, 30) == (1.0, 150)  # bar capped, percent not
    assert ex.goal_progress(10, None) is None
    assert ex.goal_progress(None, 30) == (0.0, 0)


# ---- validation --------------------------------------------------------------
def test_valid_log_is_cleaned(store):
    clean = ex.validate_log(act(store, 'Running'), {'date': TODAY, 'duration_minutes': '30', 'weight_kg': '70',
                                                     'distance_km': '5', 'steps': '', 'intensity': 'vigorous'}, TODAY)
    assert clean['distance_km'] == 5.0 and clean['steps'] is None and clean['intensity'] == 'vigorous'


@pytest.mark.parametrize('field,value,message', [
    ('duration_minutes', 0, 'Duration'),
    ('duration_minutes', 700, 'Duration'),
    ('duration_minutes', None, 'Duration'),
    ('weight_kg', 5, 'weight'),
    ('weight_kg', None, 'weight'),
    ('date', TODAY + timedelta(days=1), 'future'),
    ('date', 'not-a-date', 'valid exercise date'),
    ('intensity', 'extreme', 'intensity'),
    ('steps', 2.5, 'whole number'),
    ('distance_km', -3, 'Distance'),
])
def test_invalid_inputs_rejected(store, field, value, message):
    data = {'date': TODAY, 'duration_minutes': 30, 'weight_kg': 70, 'intensity': 'moderate', field: value}
    with pytest.raises(ex.ValidationError) as err:
        ex.validate_log(act(store, 'Normal Walking'), data, TODAY)
    assert message.lower() in str(err.value).lower()


def test_fields_not_supported_by_activity_are_rejected(store):
    with pytest.raises(ex.ValidationError, match='Distance is not recorded'):
        log(store, 'Yoga', distance_km=3)
    with pytest.raises(ex.ValidationError, match='Steps are not recorded'):
        log(store, 'Outdoor Cycling', steps=1000)


def test_implausible_speed_rejected(store):
    with pytest.raises(ex.ValidationError, match='not realistic'):
        log(store, 'Normal Walking', distance_km=20, duration_minutes=30)  # 40 km/h walk


def test_inactive_activity_rejected(store):
    a = act(store, 'Cricket')
    store.save_activity(a['category_id'], a['name'], a['met_light'], a['met_moderate'], a['met_vigorous'],
                        icon=a['icon'], is_active=False, activity_id=a['id'])
    with pytest.raises(ex.ValidationError, match='not available'):
        log(store, 'Cricket')


def test_goal_validation():
    with pytest.raises(ex.ValidationError):
        ex.validate_goals(0, 150)
    with pytest.raises(ex.ValidationError, match='smaller than the daily'):
        ex.validate_goals(60, 30)
    with pytest.raises(ex.ValidationError, match='step goal'):
        ex.validate_goals(30, 150, 50)
    assert ex.validate_goals(30, 150, None)['daily_step_goal'] is None


# ---- catalogue -----------------------------------------------------------------
def test_default_catalogue_seeded(store):
    cats = [c['name'] for c in store.categories()]
    assert cats == ['Walking', 'Running', 'Cycling', 'Gym', 'Sports', 'Fitness', 'Water Activity']
    assert len(store.activities()) == 16
    walking = act(store, 'Normal Walking')
    assert walking['supports_distance'] and walking['supports_steps']
    assert not act(store, 'Yoga')['supports_distance']


def test_seed_runs_once(store, isolated_db):
    ex.ExerciseStore(isolated_db)  # opening again must not duplicate rows
    assert len(store.activities()) == 16


def test_admin_manage_catalogue(store):
    cid = store.save_category('Martial Arts', 'Combat sports', '🥋')
    aid = store.save_activity(cid, 'Karate', 5.0, 7.0, 10.0, icon='🥋')
    assert act(store, 'Karate')['category_name'] == 'Martial Arts'
    store.save_activity(cid, 'Karate', 5.0, 8.0, 10.0, icon='🥋', activity_id=aid)
    assert act(store, 'Karate')['met_moderate'] == 8.0
    with pytest.raises(ex.ValidationError, match='already exists'):
        store.save_category('martial arts')
    with pytest.raises(ex.ValidationError, match='increase'):
        store.save_activity(cid, 'Judo', 9, 5, 4)


def test_met_change_affects_calculation(store):
    a = act(store, 'Yoga')
    store.save_activity(a['category_id'], 'Yoga', 2.0, 3.0, 4.0, icon=a['icon'], activity_id=a['id'])
    assert log(store, 'Yoga')['estimated_calories'] == ex.calculate_calories(3.0, 70, 30)


# ---- CRUD & permissions --------------------------------------------------------
def test_create_log_stores_calculations(store):
    row = log(store, 'Running', distance_km=5, duration_minutes=30, intensity='moderate')
    assert row['met_value'] == 9.8
    assert row['estimated_calories'] == ex.calculate_calories(9.8, 70, 30)
    assert row['average_speed'] == 10.0
    assert row['pace'] == 6.0
    assert row['steps'] is None


def test_no_distance_means_no_speed_or_pace(store):
    row = log(store, 'Brisk Walking')
    assert row['distance_km'] is None and row['average_speed'] is None and row['pace'] is None


def test_update_and_delete(store):
    row = log(store, 'Normal Walking', steps=4000)
    updated = store.update_log('alice', row['id'], row['activity_id'],
                               {'date': TODAY, 'duration_minutes': 60, 'weight_kg': 70, 'intensity': 'moderate', 'steps': 8000},
                               today=TODAY)
    assert updated['duration_minutes'] == 60 and updated['steps'] == 8000
    assert updated['estimated_calories'] == ex.calculate_calories(3.5, 70, 60)
    store.delete_log('alice', row['id'])
    assert store.list_logs('alice') == []


def test_users_cannot_see_or_change_each_others_logs(store):
    mine = log(store, 'Swimming', user='alice')
    log(store, 'Yoga', user='bob')
    assert [l['activity_name'] for l in store.list_logs('alice')] == ['Swimming']
    with pytest.raises(ex.NotFound):
        store.get_log('bob', mine['id'])
    with pytest.raises(ex.NotFound):
        store.update_log('bob', mine['id'], mine['activity_id'],
                         {'date': TODAY, 'duration_minutes': 1, 'weight_kg': 70}, today=TODAY)
    with pytest.raises(ex.NotFound):
        store.delete_log('bob', mine['id'])
    assert store.get_log('alice', mine['id'])['duration_minutes'] == 30


def test_goals_are_per_user(store):
    store.save_goals('alice', 30, 150, 8000)
    store.save_goals('alice', 45, 200)  # update
    assert store.get_goals('alice')['daily_duration_goal'] == 45
    assert store.get_goals('alice')['daily_step_goal'] is None
    assert store.get_goals('bob') is None


# ---- aggregation -----------------------------------------------------------------
def test_daily_and_weekly_aggregation(store):
    log(store, 'Normal Walking', duration_minutes=30, steps=4000)
    log(store, 'Normal Walking', duration_minutes=20, steps=3000, distance_km=1.5)
    log(store, 'Running', duration_minutes=25, distance_km=5, date=TODAY - timedelta(days=2))
    log(store, 'Yoga', duration_minutes=40, date=TODAY - timedelta(days=7))  # previous week
    dash = store.dashboard('alice', TODAY)
    assert dash['today']['sessions'] == 2
    assert dash['today']['duration_minutes'] == 50
    assert dash['today']['steps'] == 7000
    assert dash['today']['distance_km'] == 1.5
    assert dash['week']['sessions'] == 3
    assert dash['week']['duration_minutes'] == 75
    assert dash['week']['distance_km'] == 6.5
    assert dash['week']['most_frequent_activity'] == 'Normal Walking'

    week = store.weekly_report('alice', TODAY)
    assert week['start'] == date(2026, 12, 7) and week['end'] == date(2026, 12, 13)
    days = {d['date']: d['duration_minutes'] for d in week['daily']}
    assert days[TODAY] == 50 and days[TODAY - timedelta(days=2)] == 25 and len(days) == 7
    assert week['previous']['duration_minutes'] == 40
    # average over Mon..Thu (days up to "today"): 75 / 4
    assert week['summary']['average_daily_minutes'] == round(75 / 4)


def test_steps_and_distance_never_invented(store):
    log(store, 'Football', duration_minutes=90)
    summary = store.dashboard('alice', TODAY)['today']
    assert summary['steps'] is None
    assert summary['distance_km'] is None


def test_monthly_report_and_categories(store):
    log(store, 'Running', distance_km=5, date=date(2026, 12, 1))
    log(store, 'Yoga', date=date(2026, 12, 3))
    log(store, 'Yoga', date=date(2026, 11, 28))
    month = store.monthly_report('alice', TODAY)
    assert month['start'] == date(2026, 12, 1) and month['end'] == date(2026, 12, 31)
    assert month['summary']['sessions'] == 2
    assert {c['category'] for c in month['categories']} == {'Running', 'Fitness'}
    assert sum(w['sessions'] for w in month['weekly']) == 2


def test_report_range_validation(store):
    with pytest.raises(ex.ValidationError):
        store.report('alice', TODAY, TODAY - timedelta(days=1))


def test_goal_progress_from_recorded_activity(store):
    store.save_goals('alice', 60, 150, 10000)
    log(store, 'Normal Walking', duration_minutes=30, steps=5000)
    log(store, 'Yoga', duration_minutes=60, date=TODAY - timedelta(days=1))
    status = store.goal_status('alice', TODAY)
    assert status['daily'] == (0.5, 50)
    assert status['weekly'] == (0.6, 60)
    assert status['steps'] == (0.5, 50)


def test_step_goal_without_recorded_steps(store):
    store.save_goals('alice', 30, 150, 10000)
    log(store, 'Football', duration_minutes=60)
    status = store.goal_status('alice', TODAY)
    assert status['day_steps'] is None and status['steps'] is None
    assert status['daily'] == (1.0, 200)
