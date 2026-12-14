"""Food recognition and the food list."""
import numpy as np
import pandas as pd
from PIL import Image

from backend import food_model
from backend.paths import DATA
from test_app import open_page

FOODS = set(pd.read_csv(DATA / 'nutrition_per_100g.csv')['food_class'])


def test_every_food_has_complete_values():
    data = pd.read_csv(DATA / 'nutrition_per_100g.csv')
    assert len(data) == len(FOODS) == 83
    assert not data.drop(columns='glycemic_load').isna().any().any()


def test_every_model_food_has_nutrition():
    for path in (food_model.ONE_DISH, food_model.ALL_FOODS):
        if path.exists():
            assert set(food_model.load(path)[1].values()) <= FOODS


def test_one_dish_returns_three_names():
    result = food_model.name_dish(food_model.load(food_model.ONE_DISH), Image.new('RGB', (300, 200), 'white'))
    assert len(result) == 3 and result[0][1] >= result[1][1] >= result[2][1]


class FakeDetector:
    """Finds one singara in the middle of the photo, and something it is not sure about."""
    def get_inputs(self):
        return [type('Input', (), {'name': 'images', 'shape': [1, 3, 512, 512]})]

    def run(self, _, inputs):
        assert next(iter(inputs.values())).shape == (1, 3, 512, 512)
        return [np.array([[[128, 192, 384, 320, 0.9, 0], [0, 0, 9, 9, 0.1, 0]]], dtype=np.float32)]


def test_boxes_are_placed_on_the_original_photo():
    found, drawn = food_model.find_foods((FakeDetector(), {0: 'singara'}), Image.new('RGB', (1024, 512)))
    assert drawn.size == (1024, 512)
    assert [(f[0], f[2]) for f in found] == [('singara', [256, 128, 768, 384])]
    assert food_model.count_foods(found) == {'singara': 1}


def test_all_foods_can_be_chosen():
    at = open_page('Add food')
    assert len(at.multiselect[0].options) == 83
    at.multiselect[0].set_value(['rice', 'daal', 'singara']).run()
    assert not at.exception
    assert at.number_input(key='portion_singara').value == 60
    assert not open_page_again('Foods').exception


def open_page_again(page):
    from test_app import app
    at = app('second')
    at.session_state.page = page
    return at.run()


class FakeNamer:
    """Says 'haleem' for a mostly dark picture and 'porota' for a mostly bright one."""
    def get_inputs(self):
        return [type('Input', (), {'name': 'images', 'shape': [1, 3, 224, 224]})]

    def run(self, _, inputs):
        bright = next(iter(inputs.values())).mean()
        return [np.array([[1 - bright, bright]], dtype=np.float32)]


def test_several_foods_are_found_in_parts_of_the_photo():
    photo = Image.new('RGB', (400, 400), 'black')
    photo.paste('white', (200, 0, 400, 400))
    found = food_model.name_several((FakeNamer(), {0: 'haleem', 1: 'porota'}), photo)
    assert {food for food, _ in found} == {'haleem', 'porota'}


def test_total_and_diary_name_for_several_foods():
    from test_app import button, fresh
    at = open_page('Add food')
    at.session_state.food_prediction = [('haleem', 0.9), ('singara', 0.8)]
    at.multiselect[0].set_value(['haleem', 'singara']).run()
    assert not at.exception
    table = at.dataframe[0].value
    assert list(table['Food']) == ['Haleem', 'Singara']
    total = next(m.value for m in at.metric if m.label == 'Calories')
    assert total == f"{table['Calories (kcal)'].sum():.1f} kcal" == '444.0 kcal'
    button(at, 'Save meal to diary').click().run()
    at = fresh(at, 'Diary')
    assert any('Haleem, Singara' in m.value for m in at.markdown)


def test_two_names_for_one_item_are_counted_once():
    class Twice(FakeDetector):
        def run(self, _, inputs):
            return [np.array([[[100, 100, 300, 300, 0.5, 1], [102, 101, 300, 302, 0.8, 0],
                               [320, 100, 500, 300, 0.7, 0]]], dtype=np.float32)]
    found, _ = food_model.find_foods((Twice(), {0: 'vegetable', 1: 'vaji'}), Image.new('RGB', (512, 512)))
    assert [(food, round(score, 1)) for food, score, _ in found] == [('vegetable', 0.8), ('vegetable', 0.7)]


def test_all_foods_model_knows_83_foods():
    assert set(food_model.load(food_model.ALL_FOODS)[1].values()) == FOODS
