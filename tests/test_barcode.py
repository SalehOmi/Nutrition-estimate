"""Tests for the packaged-food barcode scanner. No test uses the network."""
import pytest
import requests

from backend import barcode as bc
from test_app import button, fresh, metric, open_page

NUTELLA = {
    'product_name': 'Nutella', 'brands': 'Ferrero', 'quantity': '400 g', 'product_quantity_unit': 'g',
    'nutriments': {'energy-kcal_100g': 539, 'energy_100g': 2252, 'proteins_100g': 6.3, 'carbohydrates_100g': 57.5,
                   'fat_100g': 30.9, 'sugars_100g': 56.3, 'sodium_100g': 0.0428},
}
CODE = '3017620422003'


class Reply:
    def __init__(self, body=None, status=200):
        self.body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        if self.body is None:
            raise ValueError('not JSON')
        return self.body


@pytest.fixture
def api(monkeypatch):
    """Set ``api.reply`` to a Reply or an exception; ``api.urls`` lists the URLs asked for."""
    from frontend.views import barcode as barcode_ui
    barcode_ui.cached_product.clear()

    class Api:
        reply = Reply({'status': 1, 'product': NUTELLA})
        urls = []

    Api.urls = []

    def get(url, **kwargs):
        Api.urls.append(url)
        if isinstance(Api.reply, Exception):
            raise Api.reply
        return Api.reply

    monkeypatch.setattr(bc.requests, 'get', get)
    return Api


# ---- barcode.py -------------------------------------------------------------
@pytest.mark.parametrize('text, expected', [
    ('3017620422003', '3017620422003'), (' 3017 6204-22003 ', '3017620422003'),
    ('96385074', '96385074'), ('036000291452', '0036000291452'),
])
def test_valid_barcodes(text, expected):
    assert bc.normalize_barcode(text) == expected


@pytest.mark.parametrize('text', ['', None, 'abc', '12345', '3017620422004', '../../etc', '٣٠١٧٦٢٠٤٢٢٠٠٣'])
def test_invalid_barcodes(text):
    with pytest.raises(bc.BarcodeError):
        bc.normalize_barcode(text)


def test_missing_values_are_none_and_zero_is_kept():
    product = bc.parse_product(CODE, {'nutriments': {'fat_100g': 0, 'proteins_100g': '', 'sugars_100g': -1}})
    assert product['per_100']['Fat'] == 0
    for key in ('Calorie', 'Protein', 'CHO', 'Fiber', 'Sugar', 'Sodium'):
        assert product['per_100'][key] is None
    assert bc.nutrition_for(product['per_100'], 250)['Protein'] is None


def test_sodium_in_mg_and_energy_from_kilojoules():
    per_100 = bc.parse_product(CODE, {'nutriments': {'sodium_100g': 0.0428, 'energy_100g': 418.4}})['per_100']
    assert per_100['Sodium'] == pytest.approx(42.8)
    assert per_100['Calorie'] == pytest.approx(100)


@pytest.mark.parametrize('data, unit, known', [
    ({'serving_quantity_unit': 'ml'}, 'ml', True), ({'product_quantity_unit': 'ml'}, 'ml', True),
    ({'quantity': '1.5 L'}, 'ml', True), ({'quantity': '2 kg'}, 'g', True),
    ({'nutrition_data_per': '100ml'}, 'ml', True), ({'quantity': '1 unit'}, 'g', False), ({}, 'g', False),
])
def test_basis_unit(data, unit, known):
    product = bc.parse_product(CODE, data)
    assert (product['unit'], product['unit_known']) == (unit, known)


def test_fetch_errors(api):
    for reply in (Reply({'status': 0}), Reply({}, 404)):
        api.reply = reply
        with pytest.raises(bc.ProductNotFound):
            bc.fetch_product(CODE)
    for reply in (Reply({}, 429), Reply({}, 500), Reply(None), Reply([]), requests.Timeout(), requests.ConnectionError()):
        api.reply = reply
        with pytest.raises(bc.LookupFailed):
            bc.fetch_product(CODE)


def per_100(calories, protein, carbs, fat, fiber=None, **extra):
    nutriments = {'energy-kcal_100g': calories, 'proteins_100g': protein, 'carbohydrates_100g': carbs,
                  'fat_100g': fat, 'fiber_100g': fiber, **extra}
    return bc.parse_product(CODE, {'nutriments': nutriments})


@pytest.mark.parametrize('product, expected', [
    (per_100(58, 24, 10, 15), 271),                     # the wrong Nescafe Gold record
    (per_100(2252, 6.3, 57.5, 30.9), 533.3),            # kJ typed as kcal
    (per_100(539, 6.3, 57.5, 30.9), None),              # Nutella
    (per_100(42, 0, 10.6, 0), None),                    # cola
    (per_100(0, 0, 0, 0), None),                        # water
    (per_100(216, 14, 64, 4, 43), None),                # bran, fiber counted inside carbohydrates
    (per_100(85, 0.1, 2.6, 0, alcohol_100g=12), None),  # wine
    (per_100(58, None, 10, 15), None),                  # not enough data to check
])
def test_calorie_mismatch(product, expected):
    assert bc.calorie_mismatch(product) == (None if expected is None else pytest.approx(expected))


# ---- Barcode page ------------------------------------------------------------
def find(code=CODE):
    at = open_page('Barcode')
    at.text_input(key='barcode_number').input(code)
    button(at, 'Find product').click().run()
    assert not at.exception
    return at if at.error and 'not valid' in at.error[0].value else fresh(at)


def quantity(at):
    return next(n for n in at.number_input if n.label.startswith('Consumed quantity'))


def test_scan_calculate_and_save(api):
    at = find()
    assert metric(at, 'Calories') == '539.0 kcal'
    assert metric(at, 'Fiber') == 'N/A'
    assert not any('calories may be wrong' in w.value for w in at.warning)
    quantity(at).set_value(30.0).run()
    assert metric(at, 'Calories') == '161.7 kcal'
    assert metric(at, 'Sodium') == '12.8 mg'
    next(s for s in at.selectbox if s.label == 'Meal').set_value('Snacks').run()
    button(at, 'Add to diary').click().run()
    assert not at.exception
    assert at.session_state.page == 'Dashboard'
    at = fresh(at)
    assert metric(at, 'Food consumed') == '162 kcal'
    meal = at.session_state.meals[0]
    assert meal['meal_type'] == 'Snacks' and meal['values']['Fiber'] is None
    at = fresh(at, 'Diary')
    assert any('Snacks' in m.value and 'Nutella' in m.value and '162 kcal' in m.value for m in at.markdown)


def test_product_without_calories_works_on_every_page(api):
    api.reply = Reply({'status': 1, 'product': {'product_name': 'A_b *c*', 'nutriments': {'proteins_100g': 5}}})
    at = find()
    button(at, 'Add to diary').click().run()
    for page in ('Dashboard', 'Trends', 'Diary'):
        at = fresh(at, page)
    assert any('calories unavailable' in m.value for m in at.markdown)


def test_not_found_then_manual_entry(api):
    api.reply = Reply({'status': 0})
    at = find()
    assert any('No product was found' in e.value for e in at.error)
    button(at, 'Enter details manually').click().run()
    at = fresh(at)
    button(at, 'Continue').click().run()
    assert any('product name' in e.value for e in at.error)
    at.text_input(key='barcode_m_name').input('Local biscuit')
    at.number_input(key='barcode_m_Calorie').set_value(480.0)
    button(at, 'Continue').click().run()
    at = fresh(at)
    assert metric(at, 'Calories') == '480.0 kcal' and metric(at, 'Protein') == 'N/A'


def test_network_error_can_be_retried(api):
    api.reply = requests.ConnectionError()
    at = find()
    assert any('internet connection' in e.value for e in at.error)
    api.reply = Reply({'status': 1, 'product': NUTELLA})
    button(at, 'Try again').click().run()
    at = fresh(at)
    assert metric(at, 'Calories') == '539.0 kcal'


def test_invalid_number_makes_no_request(api):
    at = find('3017620422004')
    assert any('not valid' in e.value for e in at.error)
    assert api.urls == []


def test_barcode_is_its_own_sidebar_page(api):
    at = open_page('Dashboard')
    button(at, 'Barcode').click().run()
    assert not at.exception
    assert at.session_state.page == 'Barcode' and at.session_state.barcode['view'] == 'scan'
    assert at.text_input(key='barcode_number')
    at = fresh(at, 'Add food')  # leaving the page closes the scanner
    assert 'barcode' not in at.session_state
    assert not any('Scan Barcode' in b.label for b in at.button)
    assert api.urls == []


def test_wrong_calories_warn_and_can_be_corrected(api):
    api.reply = Reply({'status': 1, 'product': {'product_name': 'Coffee', 'nutriments': {
        'energy-kcal_100g': 58, 'proteins_100g': 24, 'carbohydrates_100g': 10, 'fat_100g': 15}}})
    at = find('46204813')
    assert any('58 kcal' in w.value and '271 kcal' in w.value for w in at.warning)
    button(at, 'Enter values from the label').click().run()
    at = fresh(at)
    assert at.text_input(key='barcode_m_name').value == 'Coffee'
    assert at.number_input(key='barcode_m_Calorie').value is None


def test_label_values_are_remembered_for_the_barcode(api):
    api.reply = Reply({'status': 0})
    at = find('8941161130248')
    assert any('Many local products' in e.value for e in at.error)
    button(at, 'Enter details manually').click().run()
    at = fresh(at)
    at.text_input(key='barcode_m_name').input('Local biscuit')
    at.number_input(key='barcode_m_Calorie').set_value(480.0)
    button(at, 'Continue').click().run()
    asked = len(api.urls)

    at = fresh(at, 'Dashboard')  # scan the same packet again
    at = fresh(at, 'Barcode')
    at.text_input(key='barcode_number').input('8941161130248')
    button(at, 'Find product').click().run()
    at = fresh(at)
    assert metric(at, 'Calories') == '480.0 kcal' and len(api.urls) == asked
    button(at, 'Edit saved values').click().run()
    assert fresh(at).number_input(key='barcode_m_Calorie').value == 480.0


def test_saved_products_are_private(tmp_path):
    store = bc.SavedProducts(tmp_path / 'p.db')
    product = bc.manual_product('Biscuit', '', 'g', {'Calorie': 480.0}, CODE)
    store.save(1, product)
    assert store.get(1, CODE) == product
    assert store.get(2, CODE) is None


def test_code_128_number_without_check_digit(api):
    """A real local biscuit packet: Code 128 barcode, 12 digits, no GS1 check digit."""
    with pytest.raises(bc.CheckDigitError):
        bc.normalize_barcode('894116003536')
    assert bc.normalize_barcode('894116003536', check=False) == '0894116003536'
    with pytest.raises(bc.BarcodeError):
        bc.normalize_barcode('12345', check=False)

    api.reply = Reply({'status': 1, 'product': {'product_name': 'Digestive'}})
    at = find('894116003536')
    assert api.urls == [] and any('not valid' in e.value for e in at.error)
    button(at, 'Use this number anyway').click().run()
    assert api.urls[0].endswith('/0894116003536.json')
    at = fresh(at)
    assert any('no nutrition information' in i.value for i in at.info)
    button(at, 'Enter details manually').click().run()
    assert fresh(at).text_input(key='barcode_m_name').value == 'Digestive'


@pytest.mark.parametrize('scan, asked', [
    ({'code': '894116003536', 'format': 'CODE_128'}, '0894116003536'), ({'code': CODE, 'format': 'EAN_13'}, CODE)])
def test_camera_result(api, monkeypatch, scan, asked):
    from frontend.views import barcode as barcode_ui
    monkeypatch.setattr(barcode_ui, '_scanner', lambda **kwargs: scan)
    open_page('Barcode')
    assert api.urls[0].endswith(f'/{asked}.json')
