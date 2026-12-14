"""Meals, water and notes are saved in the database."""
from backend import diary
from test_app import button, fresh, metric, open_page

MEAL = {'time': '08:00 AM', 'food_label': 'porota', 'foods': ['porota'], 'grams': 100, 'values': {'Calorie': 300.0}}


def test_saved_per_user_and_day(isolated_db, monkeypatch):
    omi, other = diary.Diary(isolated_db, 1), diary.Diary(isolated_db, 2)
    monkeypatch.setattr(diary, 'today', lambda: '2026-12-13')
    omi.add_meal(MEAL); omi.add_water(250); omi.add_water(500); omi.add_note('hello')
    assert omi.water() == 750 and omi.meals()[0]['foods'] == ['porota']
    assert other.meals() == [] and other.water() == 0 and other.notes() == []
    other.delete_meal(omi.meals()[0]['id']); other.delete_note(omi.notes()[0]['id'])  # not theirs: nothing happens

    monkeypatch.setattr(diary, 'today', lambda: '2026-12-14')  # a new day starts empty
    assert omi.meals() == [] and omi.water() == 0
    assert len(omi.meals('2026-12-13')) == 1 and omi.notes()[0]['note'] == 'hello'


def reload(at, page):
    """A new browser session: only the login is kept, as after a page reload."""
    for key in ('meals', 'water', 'notes'):
        del at.session_state[key]
    return fresh(at, page)


def test_meal_water_and_note_survive_a_reload():
    at = open_page('Add food')
    at.multiselect[0].set_value(['biriyani']).run()
    button(at, 'Save meal to diary').click().run()
    at = reload(at, 'Water entry')
    button(at, 'Add water').click().run()
    at = reload(at, 'New note')
    at.text_area[0].input('Ate late')
    button(at, 'Save note').click().run()
    at = reload(at, 'Dashboard')
    assert metric(at, 'Food consumed') == '255 kcal'
    assert at.session_state.water == 250 and at.session_state.notes == ['Ate late']

    at = reload(at, 'Diary')
    next(b for b in at.button if b.key.startswith('meal_delete_')).click().run()
    assert fresh(at, 'Dashboard').session_state.meals == []
