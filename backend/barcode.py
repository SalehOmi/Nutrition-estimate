"""Packaged-food lookup by barcode, using Open Food Facts.

Like ``exercise.py``, this module holds everything that is not user interface:
barcode validation, the API request, and the nutrition calculation. The pages
are drawn by ``frontend/views/barcode.py``.

Nutrient values use the same keys as a diary meal ('Calorie', 'Protein', 'CHO',
'Fat', 'Fiber') plus 'Sugar' and 'Sodium'. A value that Open Food Facts does not
have is ``None`` (shown as unavailable), never 0.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from contextlib import closing

import requests

API_URL = 'https://world.openfoodfacts.org/api/v2/product/{code}.json'
FIELDS = ('product_name,product_name_en,generic_name,brands,quantity,product_quantity_unit,'
          'serving_quantity,serving_quantity_unit,nutrition_data_per,nutriments,image_front_url')
# Open Food Facts asks apps to identify themselves; add a contact address here if you deploy publicly.
HEADERS = {'User-Agent': 'FoodDiaryApp/1.0'}
TIMEOUT_SECONDS = 12
KJ_PER_KCAL = 4.184

# key: (label, unit, Open Food Facts field, factor from its unit to ours)
NUTRIENTS = {
    'Calorie': ('Calories', 'kcal', 'energy-kcal_100g', 1),
    'Protein': ('Protein', 'g', 'proteins_100g', 1),
    'CHO': ('Carbohydrates', 'g', 'carbohydrates_100g', 1),
    'Fat': ('Fat', 'g', 'fat_100g', 1),
    'Fiber': ('Fiber', 'g', 'fiber_100g', 1),
    'Sugar': ('Sugar', 'g', 'sugars_100g', 1),
    'Sodium': ('Sodium', 'mg', 'sodium_100g', 1000),
}


class BarcodeError(ValueError):
    """The text is not a valid EAN-13, EAN-8 or UPC-A barcode."""


class CheckDigitError(BarcodeError):
    """The last digit does not fit the others: a typing mistake, or a shop's own number."""


class ProductNotFound(LookupError):
    """Open Food Facts has no product with this barcode."""


class LookupFailed(RuntimeError):
    """Open Food Facts could not be reached or gave an unusable answer."""


def normalize_barcode(text, check=True):
    """Return the digits of a valid barcode. UPC-A becomes EAN-13 with a leading 0.

    Some local packets carry a Code 128 barcode whose number has no GS1 check digit.
    Use ``check=False`` for those.
    """
    code = re.sub(r'[\s-]', '', str(text or ''))
    if not check and re.fullmatch(r'[0-9]{8,14}', code):
        return code.zfill(13) if len(code) == 12 else code
    if not re.fullmatch(r'[0-9]+', code) or len(code) not in (8, 12, 13):
        raise BarcodeError('Enter the 8, 12 or 13 digits printed under the barcode.')
    # GS1 check digit: weights 3, 1, 3… going left from the digit before the last.
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(code[:-1])))
    if (10 - total % 10) % 10 != int(code[-1]):
        raise CheckDigitError('That barcode number is not valid. Check the digits and try again.')
    return code.zfill(13) if len(code) == 12 else code


def _number(value):
    """A finite, non-negative float, or None when the value is missing or unusable."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _basis_unit(data):
    """'ml' or 'g': what the per-100 values refer to. None if the record does not say.

    Open Food Facts stores both per-100 g and per-100 ml values in ``*_100g``
    fields, so the unit comes from the serving size or package size.
    """
    if 'ml' in str(data.get('nutrition_data_per') or '').lower():
        return 'ml'
    for field in ('serving_quantity_unit', 'product_quantity_unit'):
        unit = str(data.get(field) or '').strip().lower()
        if unit in ('g', 'ml'):
            return unit
    match = re.search(r'\d\s*(kg|g|ml|cl|l)\b', str(data.get('quantity') or '').lower())
    if match:
        return 'g' if match.group(1) in ('kg', 'g') else 'ml'
    return None


def parse_product(code, data):
    """Turn an Open Food Facts product record into the dict used by the app."""
    nutriments = data.get('nutriments') or {}
    per_100 = {}
    for key, (_, _, field, factor) in NUTRIENTS.items():
        value = _number(nutriments.get(field))
        per_100[key] = None if value is None else value * factor
    if per_100['Calorie'] is None:
        kilojoules = _number(nutriments.get('energy_100g'))  # this field is always in kJ
        per_100['Calorie'] = None if kilojoules is None else kilojoules / KJ_PER_KCAL

    unit = _basis_unit(data)
    serving = _number(data.get('serving_quantity'))
    if str(data.get('serving_quantity_unit') or '').strip().lower() != unit:
        serving = None
    image = str(data.get('image_front_url') or '')
    name = data.get('product_name') or data.get('product_name_en') or data.get('generic_name')
    return {
        'code': code,
        'name': str(name or '').strip() or f'Product {code}',
        'brand': str(data.get('brands') or '').strip(),
        'package': str(data.get('quantity') or '').strip(),
        'image': image if image.startswith('https://') else None,
        'unit': unit or 'g',
        'unit_known': unit is not None,
        'serving': serving or None,
        'per_100': per_100,
        # Alcohol and sweeteners (polyols) have their own calories, so the check below skips them.
        'other_energy': any(_number(nutriments.get(f)) for f in ('alcohol_100g', 'polyols_100g')),
        'source': 'openfoodfacts',
    }


def manual_product(name, brand, unit, per_100, code=None):
    """A product typed in from its label, in the same shape as a scanned one."""
    return {
        'code': code, 'name': name.strip(), 'brand': brand.strip(), 'package': '', 'image': None,
        'unit': unit, 'unit_known': True, 'serving': None,
        'per_100': {key: per_100.get(key) for key in NUTRIENTS}, 'source': 'label',
    }


class SavedProducts:
    """Products a user typed in from the label, so the same barcode works on the next scan."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS saved_product (
                user_id TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, brand TEXT NOT NULL,
                unit TEXT NOT NULL, per_100 TEXT NOT NULL, PRIMARY KEY (user_id, code))""")

    def save(self, user_id, product):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('INSERT OR REPLACE INTO saved_product VALUES (?, ?, ?, ?, ?, ?)',
                         (str(user_id), product['code'], product['name'], product['brand'],
                          product['unit'], json.dumps(product['per_100'])))

    def get(self, user_id, code):
        with closing(sqlite3.connect(self.path)) as conn:
            row = conn.execute('SELECT name, brand, unit, per_100 FROM saved_product WHERE user_id = ? AND code = ?',
                               (str(user_id), code)).fetchone()
        return manual_product(row[0], row[1], row[2], json.loads(row[3]), code) if row else None


def has_nutrition(product):
    return any(value is not None for value in product['per_100'].values())


def calorie_mismatch(product):
    """Return the calories per 100 expected from the macros if the stated calories do not fit, else None.

    Protein and carbohydrates give about 4 kcal per gram, fat 9 and fiber 2.
    """
    values = product['per_100']
    calories, protein, carbs, fat = (values[k] for k in ('Calorie', 'Protein', 'CHO', 'Fat'))
    if None in (calories, protein, carbs, fat) or product.get('other_energy'):
        return None
    fiber = values['Fiber'] or 0
    expected = 4 * protein + 4 * carbs + 9 * fat
    # Some labels count fiber inside carbohydrates and some do not, so allow for both.
    lowest = expected - 4 * min(fiber, carbs)
    highest = expected + 2 * fiber
    # Labels are rounded: only report a gap above 25% and 20 kcal.
    if calories < lowest * 0.75 - 20 or calories > highest * 1.25 + 20:
        return expected
    return None


def fetch_product(code):
    """Look up a normalized barcode. Raises ProductNotFound or LookupFailed."""
    try:
        response = requests.get(API_URL.format(code=code), params={'fields': FIELDS},
                                headers=HEADERS, timeout=TIMEOUT_SECONDS)
        if response.status_code == 429:
            raise LookupFailed('Open Food Facts is receiving too many requests. Wait a minute and try again.')
        if response.status_code == 404:
            raise ProductNotFound(code)
        response.raise_for_status()
        body = response.json()
    except requests.Timeout:
        raise LookupFailed('Open Food Facts took too long to answer. Try again.') from None
    except requests.ConnectionError:
        raise LookupFailed('Could not reach Open Food Facts. Check your internet connection.') from None
    except (requests.RequestException, ValueError):
        raise LookupFailed('Open Food Facts returned an error. Try again later.') from None
    if not isinstance(body, dict):
        raise LookupFailed('Open Food Facts returned an error. Try again later.')
    if not body.get('status') or not isinstance(body.get('product'), dict):
        raise ProductNotFound(code)
    return parse_product(code, body['product'])


def nutrition_for(per_100, quantity):
    """Nutrition = per-100 value × consumed quantity ÷ 100. Missing values stay None."""
    return {key: None if value is None else value * float(quantity) / 100 for key, value in per_100.items()}
