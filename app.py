"""Mealwise: start the app with  python3 -m streamlit run app.py

This file only decides which page to show. The pages are in frontend/, the logic is in backend/.
"""
import streamlit as st

from backend.diary import Diary
from backend.exercise import default_db_path
from frontend import layout, navigation, styles
from frontend.navigation import go, home
from frontend.views import account, add_food, admin, barcode, dashboard, diary, exercise, info, login

st.set_page_config(page_title='Mealwise · Dashboard', page_icon='🥗', layout='wide', initial_sidebar_state='expanded')
styles.apply()
navigation.start()

# ---- log in ----
if not login.current_user():
    if login.restore_login():
        st.rerun()
    login.login_page()
    st.stop()
user = login.current_user()
if user['is_admin']:
    admin.render()
    st.stop()

# ---- this user's data: today's meals and water, and all notes ----
login.remember_page('page', navigation.PAGES)
my_diary = Diary(default_db_path(), user['id'])
st.session_state.meals = my_diary.meals()
st.session_state.water = my_diary.water()
st.session_state.notes = [n['note'] for n in my_diary.notes()]
if st.session_state.pop('welcome', False):
    st.toast(f"Welcome to Mealwise, {user['display_name']}!", icon='👋')

# ---- menu and title ----
layout.sidebar(user)
layout.top_bar()
page = st.session_state.page
barcode.on_page(page)
title = {'Dashboard': 'Your Dashboard', 'Exercise': 'Exercise & Activity'}.get(page, page)
st.markdown(f'<div class="page-title">{title}</div>', unsafe_allow_html=True)

# ---- the page ----
if page == 'Dashboard':
    dashboard.show()
elif page == 'Diary':
    diary.show(my_diary)
elif page == 'Barcode':
    barcode.render(on_saved=home, save_meal=my_diary.add_meal)
elif page == 'Add food':
    add_food.show(my_diary)
elif page == 'Foods':
    info.foods()
elif page == 'Trends':
    diary.trends(st.session_state.meals)
elif page == 'Water':
    diary.water(my_diary)
elif page == 'Water entry':
    diary.add_water(my_diary)
elif page == 'Weight':
    diary.weight(user)
elif page == 'Notes':
    diary.notes(my_diary)
elif page == 'New note':
    diary.add_note(my_diary)
elif page == 'Account':
    account.show(user)
elif page == 'Exercise':
    exercise.page_dashboard(go)
elif page == 'Add exercise':
    exercise.page_add(go, st.session_state.weight)
elif page == 'Exercise history':
    exercise.page_history(go)
elif page == 'Exercise reports':
    exercise.page_reports(go)
elif page == 'Exercise goals':
    exercise.page_goals(go)
elif page == 'Manage activities':
    exercise.page_admin(go)  # shows an admin-only message to users
elif page in info.TEXT:
    info.text(page)
