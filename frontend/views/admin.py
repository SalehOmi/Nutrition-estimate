"""Admin area for Mealwise: overview, accounts and exercise activities."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from backend import exercise as ex
from frontend.views import exercise as exui
from frontend.views import login

ADMIN_PAGES = [('📊', 'Admin overview'), ('👥', 'Users'), ('🏃', 'Manage activities'), ('🔑', 'Admin account')]


def go(page):
    st.session_state.admin_page = page


def render():
    user = login.current_user()
    st.session_state.setdefault('admin_page', 'Admin overview')
    login.remember_page('admin_page', [name for _, name in ADMIN_PAGES])
    page = st.session_state.admin_page
    with st.sidebar:
        st.markdown('<div class="brand"><span class="mark">◉</span> meal<b>wise</b> admin</div>', unsafe_allow_html=True)
        for icon, name in ADMIN_PAGES:
            if st.button(f'{icon}  {name}' + ('　●' if page == name else ''), key='admin_nav_' + name, use_container_width=True):
                go(name)
                st.rerun()
        st.markdown('---')
        st.caption(f"Signed in as {user['username']} · admin")
        if st.button('↪  Log out', key='admin_logout', use_container_width=True):
            login.sign_out()
            st.rerun()
        login.save_cookie()

    st.markdown(f'<div class="page-title">{page}</div>', unsafe_allow_html=True)
    if user['must_change_password'] and page != 'Admin account':
        st.warning('You are using the default admin password. Change it on the Admin account page.')

    if page == 'Admin overview':
        stats = login.users().stats()
        c = st.columns(4)
        c[0].metric('Registered users', stats['users'])
        c[1].metric('Admins', stats['admins'])
        c[2].metric('Exercise records', stats['exercise_logs'])
        c[3].metric('Users who logged exercise', stats['users_with_exercise'])
        store = exui.store()
        a = st.columns(2)
        a[0].metric('Exercise categories', len(store.categories(include_inactive=True)))
        a[1].metric('Exercise activities', len(store.activities(include_inactive=True)))
    elif page == 'Users':
        accounts = login.users().list_users()
        st.dataframe(pd.DataFrame([{
            'Username': u['username'], 'Display name': u['display_name'], 'Role': 'Admin' if u['is_admin'] else 'User',
            'Age': u['age'] if u['age'] is not None else '—',
            'Weight (kg)': u['weight_kg'] if u['weight_kg'] is not None else '—',
            'Gender': (u['gender'] or '—').title(), 'Joined': u['created_at'][:10],
        } for u in accounts]), hide_index=True, use_container_width=True)
        st.caption('Users create their own accounts on the Register tab. Admin accounts can only be added here.')
        with st.form('create_admin'):
            st.markdown('**Add an admin account**')
            a, b = st.columns(2)
            username = a.text_input('Username', key='new_admin_username')
            name = b.text_input('Display name (optional)', key='new_admin_name')
            c, d = st.columns(2)
            password = c.text_input('Password', type='password', key='new_admin_password')
            confirm = d.text_input('Confirm password', type='password', key='new_admin_confirm')
            created = st.form_submit_button('Create admin', type='primary')
        if created:
            try:
                new = login.users().create_admin(username, password, confirm, name)
            except ex.ValidationError as err:
                for message in err.errors:
                    st.error(message)
            else:
                st.success(f"Admin account {new['username']} created.")
    elif page == 'Manage activities':
        exui.page_admin(go, show_nav=False)
    elif page == 'Admin account':
        st.caption(f"Username: {user['username']} · Administrator")
        login.password_form(user)
