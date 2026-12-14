"""Nutrition values, starting portions and the nutrition estimate."""
from functools import lru_cache

import pandas as pd

from backend.paths import DATA

NUTRITION_REF_PATH = DATA / 'nutrition_per_100g.csv'
# Every food with nutrition values; edit data/nutrition_per_100g.csv to add more.
FOODS = pd.read_csv(NUTRITION_REF_PATH)['food_class'].tolist()
NUTRIENTS = {'Calorie': ('Calories','kcal'), 'Protein': ('Protein','g'), 'CHO': ('Carbohydrates','g'), 'Fat': ('Fat','g'), 'Fiber': ('Fiber','g'), 'GL': ('Glycemic load','')}
NUTRIENT_COLUMNS = {
    'Calorie': 'calories_kcal', 'Protein': 'protein_g', 'CHO': 'carbs_g',
    'Fat': 'fat_g', 'Fiber': 'fiber_g', 'GL': 'glycemic_load',
}
# Starting amounts are editable estimates in grams: a photo has no scale to measure weight from.
# Foods counted in pieces use the weight of one piece. Other foods use a usual serving, or 150 g.
SERVING_G = {
    'beef': 100, 'begun-vaji': 80, 'cabbage': 50, 'carrot': 40, 'cauliflower': 80, 'chicken': 100, 'chickpeas': 100,
    'chola': 80, 'cucumber': 40, 'daal': 120, 'fish': 80, 'grapes': 80, 'green-pea': 40, 'hilsha_fish': 80, 'juice': 200,
    'kala_bhuna': 100, 'korola-vaji': 80, 'kumra-vaji': 80, 'lal-shak': 80, 'mashed_potato': 60, 'matha': 200, 'meat': 100,
    'milk': 200, 'potato': 80, 'rice': 200, 'salad': 60, 'shak': 80, 'vaji': 80, 'vegetable': 100,
}
PIECE_G = {
    'achar': 15, 'apple': 150, 'badam': 30, 'banana': 100, 'beguni': 40, 'bread': 30, 'burinda': 50, 'chomchom': 50,
    'chop-alu': 50, 'dates': 8, 'egg': 50, 'egg-boiled': 50, 'egg-poached': 50, 'egg_omlete': 60, 'fuchka': 15,
    'guava': 100, 'jilapi': 40, 'kabab': 50, 'kacha_golla': 40, 'lemon': 15, 'orange': 120, 'peyaju': 25,
    'porota': 80, 'potol': 40, 'puffed-rice': 30, 'puri': 40, 'roll': 100, 'roshgolla': 50, 'roshmalai': 50,
    'ruti': 40, 'singara': 60, 'sweets': 50, 'tomato': 80, 'vorta': 50,
}


def starting_portion(food, pieces=1):
    return min(PIECE_G[food] * pieces, 1500) if food in PIECE_G else SERVING_G.get(food, 150)


def food_title(food):
    return food.replace('_', ' ').replace('-', ' ').title()


@lru_cache(maxsize=1)
def nutrition_reference():
    data = pd.read_csv(NUTRITION_REF_PATH).set_index('food_class')
    return {
        food: {
            key: (float(row[column]) if pd.notna(row[column]) else None)
            for key, column in NUTRIENT_COLUMNS.items()
        }
        for food, row in data.iterrows()
    }


def estimate_nutrients(foods, portions):
    """Value per 100 g x grams / 100, added up over all foods. None if a value is missing."""
    if not foods:
        return None
    reference = nutrition_reference()
    if any(food not in reference for food in foods):
        return None
    values = {}
    for key in NUTRIENTS:
        nutrient_values = [reference[food][key] for food in foods]
        if any(value is None for value in nutrient_values):
            values[key] = None
        else:
            values[key] = sum(
                reference[food][key] * float(portions.get(food, 0)) / 100
                for food in foods
            )
    return values
