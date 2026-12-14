"""Barcode page: scan a packaged food and add it to the diary.

Numbers and API calls come from ``backend/barcode.py``; this file only draws widgets.
The camera runs in the browser, in the small component in ``frontend/barcode_scanner/``.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from backend import barcode as bc
from backend import exercise as ex

MEAL_TYPES = ['Breakfast', 'Lunch', 'Snacks', 'Dinner']
_scanner = components.declare_component('barcode_scanner', path=str(Path(__file__).resolve().parents[1] / 'barcode_scanner'))


@st.cache_data(ttl=3600, max_entries=500, show_spinner=False)
def cached_product(code):
    return bc.fetch_product(code)  # errors are raised, so they are never cached


def saved_products():
    return bc.SavedProducts(ex.default_db_path())


def plain(text):
    """Escape Markdown: product names are written by the public."""
    return re.sub(r'([\\`*_{}\[\]()#+\-.!|<>~$:])', r'\\\1', ' '.join(str(text).split()))


def _show(view, **values):
    """Switch the panel. A new id gives every widget (and the camera) a fresh start."""
    st.session_state.barcode = {'view': view, 'id': st.session_state.get('barcode_count', 0) + 1, **values}
    st.session_state.barcode_count = st.session_state.barcode['id']


def close():
    st.session_state.pop('barcode', None)


def on_page(page):
    """Called on every run: closes the scanner off the page and shows the saved message."""
    if page != 'Barcode':
        close()
    message = st.session_state.pop('barcode_flash', None)
    if message:
        st.toast(message, icon='✅')


def diary_line(meal):
    """Diary text for a packaged food saved from this panel."""
    calories = meal['values']['Calorie']
    energy = 'calories unavailable' if calories is None else f'{calories:.0f} kcal'
    return f"{meal['time']} · {meal['meal_type']} · {plain(meal['packaged']['name'])} ({meal['packaged']['amount']}) · {energy}"


def _look_up(code):
    saved = saved_products().get(st.session_state.user_id, code)  # the user's own label values come first
    if saved:
        _show('product', product=saved)
        st.rerun()
    try:
        with st.spinner('Looking up the product…'):
            product = cached_product(code)
    except bc.ProductNotFound:
        _show('problem', code=code, message=(
            f'No product was found for barcode {code}. Many local products are not in the Open Food Facts database yet. '
            'Enter the values from the label once, and this barcode will work the next time you scan it.'))
    except bc.LookupFailed as err:
        _show('problem', message=str(err), retry=code, code=code)
    else:
        if bc.has_nutrition(product):
            _show('product', product=product)
        else:
            _show('problem', product=product, message=(
                'The barcode was read and the product was found, but the Open Food Facts database has no nutrition '
                'information for it. Enter the values from the label once, and they will show on every later scan.'))
    st.rerun()


def _scan_view(state):
    st.caption('Point the camera at the barcode on the package, or type its number.')
    scanned = _scanner(key=f"barcode_camera_{state['id']}", default=None)
    with st.form(f"barcode_form_{state['id']}", border=False):
        typed = st.text_input('Barcode number', key='barcode_number', placeholder='e.g. 3017620422003', max_chars=20)
        submitted = st.form_submit_button('Find product', type='primary')
    # The camera sends {'code': '…', 'format': 'CODE_128'}. Code 128 has its own built-in check.
    text = typed if submitted else (scanned or {}).get('code')
    check = submitted or (scanned or {}).get('format') != 'CODE_128'
    if text or submitted:
        state.pop('unusual', None)
        try:
            code = bc.normalize_barcode(text, check)
        except bc.CheckDigitError:
            state['unusual'] = text
        except bc.BarcodeError as err:
            st.error(str(err))
        else:
            _look_up(code)
    if state.get('unusual'):
        st.error(f"{state['unusual']} is not valid as a standard barcode number. Check the digits. "
                 'Some local packets use their own numbers: if it matches the packet, use it anyway.')
        if st.button('Use this number anyway', key='barcode_unusual'):
            _look_up(bc.normalize_barcode(state['unusual'], check=False))


def _problem_view(state):
    if state.get('product'):
        st.info(state['message'])  # the scan worked; only the nutrition values are missing
        _product_header(state['product'])
    else:
        st.error(state['message'])
    a, b, c = st.columns(3)
    if state.get('retry') and a.button('Try again', key='barcode_retry', type='primary', use_container_width=True):
        _look_up(state['retry'])
    if b.button('Scan again', key='barcode_again', use_container_width=True):
        _show('scan'); st.rerun()
    if c.button('Enter details manually', key='barcode_manual', use_container_width=True,
                type='secondary' if state.get('retry') else 'primary'):
        _show('manual', product=state.get('product'), code=state.get('code')); st.rerun()


def _manual_view(state):
    found = state.get('product') or {}
    typed = found['per_100'] if found.get('source') == 'label' else {}  # keep numbers the user already typed
    st.caption('Copy the values from the nutrition label. Leave a value empty if the label does not show it.')
    with st.form(f"barcode_manual_{state['id']}", border=False):
        a, b = st.columns(2)
        name = a.text_input('Product name', value=found.get('name', ''), key='barcode_m_name', max_chars=120)
        brand = b.text_input('Brand (optional)', value=found.get('brand', ''), key='barcode_m_brand', max_chars=120)
        unit = st.radio('Label values are', ['g', 'ml'], index=1 if found.get('unit') == 'ml' else 0, horizontal=True,
                        format_func=lambda u: f'per 100 {u}', key='barcode_m_unit')
        cols = st.columns(2)
        per_100 = {}
        for i, (key, (label, measure, _, _)) in enumerate(bc.NUTRIENTS.items()):
            limit = {'kcal': 1000.0, 'g': 100.0, 'mg': 100000.0}[measure]
            per_100[key] = cols[i % 2].number_input(f'{label} ({measure})', min_value=0.0, max_value=limit, value=typed.get(key),
                                                    key='barcode_m_' + key, placeholder='—')
        done = st.form_submit_button('Continue', type='primary')
    if done:
        product = bc.manual_product(name, brand, unit, per_100, state.get('code') or found.get('code'))
        if not product['name']:
            st.error('Enter a product name.')
        elif not bc.has_nutrition(product):
            st.error('Enter at least one nutrition value from the label.')
        else:
            if product['code']:
                saved_products().save(st.session_state.user_id, product)
            _show('product', product=product); st.rerun()


def _product_header(product):
    if product['image']:
        left, right = st.columns([1, 3])
        left.image(product['image'], width=140)
    else:
        right = st.container()
    right.markdown(f"#### {plain(product['name'])}")
    details = [plain(x) for x in (product['brand'], product['package']) if x]
    if product['code']:
        details.append(f"Barcode {product['code']}")
    if details:
        right.caption(' · '.join(details))


def _product_view(state, on_saved, save_meal):
    product, unit = state['product'], state['product']['unit']
    if product['source'] == 'openfoodfacts':
        st.success('Product found.')
    elif product['code']:
        st.success('These are your saved label values. They are used each time you scan this barcode.')
    _product_header(product)
    a, b = st.columns(2)
    quantity = a.number_input(f'Consumed quantity ({unit})', min_value=1.0, max_value=5000.0, step=10.0, format='%g',
                              value=min(max(product['serving'] or 100.0, 1.0), 5000.0), key=f"barcode_qty_{state['id']}")
    meal_type = b.selectbox('Meal', MEAL_TYPES, key=f"barcode_meal_{state['id']}")
    if not product['unit_known']:
        st.caption('The product record does not say whether its values are per 100 g or 100 ml, so grams are assumed.')

    values = bc.nutrition_for(product['per_100'], quantity)
    st.markdown(f'#### Nutrition for {quantity:g} {unit}')
    cols = st.columns(4)
    for i, (key, (label, measure, _, _)) in enumerate(bc.NUTRIENTS.items()):
        cols[i % 4].metric(label, 'N/A' if values[key] is None else f'{values[key]:.1f} {measure}')
    source = ('Product data from Open Food Facts, written by volunteers. Compare it with the package label.'
              if product['source'] == 'openfoodfacts' else 'Values entered from the package label.')
    st.caption(f'Scaled from values per 100 {unit}. {source}')
    if None in values.values():
        st.caption('N/A = unavailable: the product record or label has no value for it. It does not mean zero.')
    expected = bc.calorie_mismatch(product)
    edit_label = 'Edit saved values' if product['source'] == 'label' else None
    if expected is not None:
        edit_label = edit_label or 'Enter values from the label'
        st.warning(f"The calories may be wrong. This product says {product['per_100']['Calorie']:.0f} kcal per 100 {unit}, "
                   f'but its protein, carbohydrates and fat add up to about {expected:.0f} kcal. '
                   'Check the package label before adding it.', icon='⚠️')
    if edit_label and st.button(edit_label, key='barcode_fix'):
        _show('manual', product=product); st.rerun()
    missing = [bc.NUTRIENTS[k][0].lower() for k in ('Calorie', 'Protein', 'CHO', 'Fat') if values[k] is None]
    if missing:
        st.warning(f"Not available for this product: {', '.join(missing)}. Your daily total will not include it.")

    a, b = st.columns(2)
    if a.button('Add to diary', key='barcode_save', type='primary', use_container_width=True):
        # Same record as a meal saved from the food list, plus what the diary shows for a package.
        save_meal({
            'time': datetime.now().strftime('%I:%M %p'), 'food_label': None, 'foods': [product['name']],
            'grams': quantity if unit == 'g' else None, 'values': values, 'meal_type': meal_type,
            'packaged': {'name': product['name'], 'amount': f'{quantity:g} {unit}', 'code': product['code']},
        })
        st.session_state.barcode_flash = f"{plain(product['name'])} added to {meal_type}."
        close(); on_saved(); st.rerun()
    if b.button('Scan another', key='barcode_another', use_container_width=True):
        _show('scan'); st.rerun()


def render(on_saved, save_meal):
    """The Barcode page. It opens with the scanner ready."""
    if not st.session_state.get('barcode'):
        _show('scan')
    state = st.session_state.barcode
    with st.container(border=True):
        st.markdown('### Scan Barcode')
        if state['view'] == 'scan':
            _scan_view(state)
        elif state['view'] == 'problem':
            _problem_view(state)
        elif state['view'] == 'manual':
            _manual_view(state)
        else:
            _product_view(state, on_saved, save_meal)
