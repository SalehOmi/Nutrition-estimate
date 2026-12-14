"""The sidebar menu and the top bar."""
import streamlit as st

from frontend.navigation import back, go
from frontend.views import exercise as exui
from frontend.views import login


def sidebar(user):
    with st.sidebar:
        st.markdown('<div class="brand"><span class="mark">◉</span> meal<b>wise</b></div>',unsafe_allow_html=True)
        for icon,item in [('▦','Dashboard'),('▤','Diary'),('📷','Barcode')]:
            if st.button(f'{icon}  {item}'+('　●' if st.session_state.page==item else ''),key='nav_'+item,use_container_width=True): go(item);st.rerun()
        with st.expander('▥  Trends'):
            for x in ['Energy','Macros','Weight trend']:
                if st.button(x,key='trend_'+x,use_container_width=True): go('Trends');st.rerun()
        with st.expander('♡  Foods'):
            for x in ['Food list','Add food']:
                if st.button(x,key='foods_'+x,use_container_width=True): go('Foods' if x=='Food list' else 'Add food');st.rerun()
        with st.expander('•••  More'):
            for x,p in [('Water','Water'),('Weight','Weight'),('Notes','Notes'),('Settings','Account')]:
                if st.button(x,key='more_'+x,use_container_width=True): go(p);st.rerun()
        with st.expander('🏃  Exercise'):
            for x,p in [('Overview','Exercise'),('Add exercise','Add exercise'),('History','Exercise history'),('Reports','Exercise reports'),('Goals','Exercise goals')]:
                if st.button(x,key='exercise_'+p,use_container_width=True):
                    if p=='Add exercise': exui.start_new_log()
                    go(p);st.rerun()
        if st.button('ⓢ  Plans',use_container_width=True): go('Plans');st.rerun()
        if st.button('ⓘ  Support',use_container_width=True): go('Support');st.rerun()
        with st.expander('ⓘ  About'):
            st.caption('Mealwise nutrition tracking')
            for label, target in [('About Mealwise','About'),('How estimates work','About')]:
                if st.button(label,key='about_'+label,use_container_width=True): go(target);st.rerun()
        st.markdown('---');st.caption(f"Signed in as {user['username']}"+(' · admin' if user['is_admin'] else ''))
        login.save_cookie()


def top_bar():
    with st.container():
        st.markdown('<div class="topbar"></div>',unsafe_allow_html=True)
        back_col,_,bell_col,menu_col=st.columns([1,12,1,1])
        if back_col.button('←',key='go_back',help='Back · return to the previous page'): back();st.rerun()
        bell_col.markdown('<div style="padding:.55rem 0;text-align:right;color:#ff633d">◖))</div>',unsafe_allow_html=True)
        with menu_col.popover('⋮',help='Account and app options'):
            st.markdown(f'**{st.session_state.profile_name}**');st.caption('Account menu')
            if st.button('👤  Account',key='menu_account',use_container_width=True): go('Account');st.rerun()
            if st.button('⚙️  Preferences',key='menu_preferences',use_container_width=True): go('Account');st.rerun()
            if st.button('ⓘ  About Mealwise',key='menu_about',use_container_width=True): go('About');st.rerun()
            if st.button('↪  Log out',key='menu_logout',use_container_width=True): login.sign_out();st.rerun()
