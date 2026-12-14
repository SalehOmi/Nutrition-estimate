"""Account: profile, password and log out."""
import streamlit as st

from backend.exercise import ValidationError
from frontend.views import login


def show(user):
    st.markdown('<div class="muted">Manage your Mealwise profile and preferences.</div>',unsafe_allow_html=True)
    st.caption(f"Username: {user['username']}"+(' · Administrator' if user['is_admin'] else ''))
    with st.form('account_settings'):
        name=st.text_input('Display name',value=st.session_state.profile_name)
        a1,a2=st.columns(2)
        age=a1.number_input('Age (years)',10,120,int(user['age']),1)
        weight=a2.number_input('Weight (kg)',20.0,300.0,float(user['weight_kg']),0.5)
        gender=st.radio('Gender',['male','female'],index=['male','female'].index(user['gender']),horizontal=True,format_func=str.title)
        units=st.selectbox('Units',['Metric (kg, cm, ml)','US customary (lb, in, fl oz)'])
        saved=st.form_submit_button('Save account settings',type='primary')
    if saved:
        try: login.refresh_user(login.users().update_profile(user['id'],name,age,weight,gender));st.session_state.account_saved=True;st.rerun()
        except ValidationError as err:
            for m in err.errors: st.error(m)
    if st.session_state.account_saved: st.success('Account settings saved.')
    login.password_form(user)
    if st.button('Log out',key='account_logout'): login.sign_out();st.rerun()
