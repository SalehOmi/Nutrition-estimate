"""The current page, and moving between pages."""
import streamlit as st

# Pages that can be opened again after a browser reload.
PAGES = ['Dashboard','Diary','Barcode','Trends','Foods','Add food','Water','Water entry','Weight','Notes','New note','Account',
         'Exercise','Add exercise','Exercise history','Exercise reports','Exercise goals','Plans','Support','About']
START = {'page': 'Dashboard', 'history': [], 'meals': [], 'water': 0, 'weight': None,
         'profile_name': 'Food Explorer', 'account_saved': False, 'notes': []}


def start():
    """Give every value a start the first time the app opens."""
    for key, value in START.items():
        if key not in st.session_state:
            st.session_state[key] = list(value) if isinstance(value, list) else value


def go(page):
    if page != st.session_state.page:
        st.session_state.history.append(st.session_state.page)
    st.session_state.page = page


def back():
    st.session_state.page = st.session_state.history.pop() if st.session_state.history else 'Dashboard'


def home():
    st.session_state.page = 'Dashboard'
    st.session_state.history = []
