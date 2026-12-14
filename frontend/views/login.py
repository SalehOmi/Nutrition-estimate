"""Log in / create account screen and session helpers for Mealwise."""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from backend import auth
from backend import exercise as ex

COOKIE = 'mealwise_login'


@st.cache_resource
def get_users(path: str):
    return auth.UserStore(path)


def users():
    return get_users(str(ex.default_db_path()))


def current_user():
    return st.session_state.get('user')


def is_admin():
    user = current_user()
    return bool(user and user['is_admin'])


def sign_in(user, token=None):
    """Start a fresh app session for ``user``."""
    token = token or users().start_login(user['id'])
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state.login_token = token
    st.session_state.user = user
    st.session_state.user_id = str(user['id'])
    st.session_state.profile_name = user['display_name']
    st.session_state.weight = user['weight_kg']


def sign_out():
    if st.session_state.get('login_token'):
        users().end_login(st.session_state.login_token)
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.query_params.clear()
    st.session_state.logged_out = True


def restore_login():
    """After a page reload, log in again from the browser cookie. True if that worked."""
    if st.session_state.get('logged_out'):
        return False
    token = st.context.cookies.get(COOKIE)
    user = users().login_user(token) if token else None
    if user:
        sign_in(user, token)
    return bool(user)


def save_cookie():
    """Keep the login token in the browser, or remove it after Log out."""
    token = st.session_state.get('login_token')
    if not token and not st.session_state.get('logged_out'):
        return
    age = auth.LOGIN_DAYS * 24 * 3600 if token else 0
    components.html(f"""<script>
        const secure = window.parent.location.protocol === 'https:' ? '; Secure' : '';
        window.parent.document.cookie = '{COOKIE}={token or ''}; Max-Age={age}; Path=/; SameSite=Lax' + secure;
    </script>""", height=0)


def remember_page(key, pages):
    """Keep the open page in the address (?page=…), so a reload shows the same page."""
    if not st.session_state.get('page_restored'):
        st.session_state.page_restored = True
        if st.query_params.get('page') in pages:
            st.session_state[key] = st.query_params['page']
    if st.query_params.get('page') != st.session_state[key]:
        st.query_params['page'] = st.session_state[key]


def refresh_user(user):
    st.session_state.user = user
    st.session_state.profile_name = user['display_name']
    st.session_state.weight = user['weight_kg']


def _login_form(role):
    label = 'Admin' if role == 'admin' else 'User'
    with st.form(f'{role}_login_form'):
        username = st.text_input('Admin username' if role == 'admin' else 'Username', key=f'{role}_login_username')
        password = st.text_input('Password', type='password', key=f'{role}_login_password')
        submitted = st.form_submit_button(f'{label} log in', type='primary', use_container_width=True)
    if submitted:
        user, error = users().authenticate(username, password, role)
        if error:
            st.error(error)
        else:
            sign_in(user)
            st.rerun()


def login_page():
    st.markdown('<div class="brand" style="color:#292c3d;font-size:1.8rem;text-align:center;padding-top:2rem">'
                '<span class="mark">◉</span> meal<b>wise</b></div>', unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        user_tab, admin_tab, register_tab = st.tabs(['👤 User login', '🛡️ Admin login', '📝 Register'])
        with user_tab:
            _login_form('user')
            st.caption('New to Mealwise? Open the Register tab to create an account.')
        with admin_tab:
            _login_form('admin')
            st.caption('For administrators who manage exercise activities and accounts.')
        with register_tab:
            with st.form('signup_form'):
                username = st.text_input('Username', key='signup_username', help='3–30 letters, numbers, dots or underscores.')
                name = st.text_input('Display name (optional)', key='signup_name')
                a, b = st.columns(2)
                password = a.text_input('Password', type='password', key='signup_password', help='At least 8 characters.')
                confirm = b.text_input('Confirm password', type='password', key='signup_confirm')
                c, d = st.columns(2)
                age = c.number_input('Age (years)', min_value=auth.MIN_AGE, max_value=auth.MAX_AGE, value=None, step=1,
                                     key='signup_age', placeholder='e.g. 22')
                weight = d.number_input('Weight (kg)', min_value=ex.MIN_WEIGHT, max_value=ex.MAX_WEIGHT, value=None,
                                        step=0.5, key='signup_weight', placeholder='e.g. 65')
                gender = st.radio('Gender', ['male', 'female'], index=None, horizontal=True, key='signup_gender',
                                  format_func=str.title)
                created = st.form_submit_button('Register', type='primary', use_container_width=True)
            if created:
                try:
                    user = users().register(username, password, confirm, age, weight, gender, name)
                except ex.ValidationError as err:
                    for message in err.errors:
                        st.error(message)
                else:
                    sign_in(user)
                    st.session_state.welcome = True
                    st.rerun()
            st.caption('Registration creates a user account. Your weight is used to estimate exercise calories; '
                       'age and gender are saved to your profile.')
    save_cookie()


def password_form(user):
    """Change-password form, shared by the user Account page and the admin area."""
    with st.form('change_password'):
        st.markdown('**Change password**')
        current = st.text_input('Current password', type='password', key='pw_current')
        a, b = st.columns(2)
        new = a.text_input('New password', type='password', key='pw_new')
        confirm = b.text_input('Confirm new password', type='password', key='pw_confirm')
        changed = st.form_submit_button('Change password')
    if changed:
        try:
            st.session_state.user = users().change_password(user['id'], current, new, confirm)
        except ex.ValidationError as err:
            for message in err.errors:
                st.error(message)
        else:
            st.session_state.login_token = users().start_login(user['id'])  # the old one was removed
            save_cookie()
            st.success('Password changed.')
