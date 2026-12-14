"""Dashboard: today at a glance."""
import pandas as pd
import streamlit as st

from backend.nutrition import NUTRIENTS
from frontend.navigation import go
from frontend.views import exercise as exui


def show():
    with st.container(border=True):
        q=st.columns([1.4,1,1,1,1]);q[0].markdown('**Quick Add to Diary**')
        for i,(label,p) in enumerate([('🍎 FOOD','Add food'),('🏃 EXERCISE','Add exercise'),('💧 WATER','Water entry'),('📝 NOTE','New note')],1):
            if q[i].button(label,use_container_width=True):
                if p=='Add exercise': exui.start_new_log()
                go(p);st.rerun()
    a,b,c=st.columns(3,gap='medium');meals=st.session_state.meals
    totals={k:sum((m['values'].get(k) or 0) for m in meals) for k in NUTRIENTS}
    with a:
        with st.container(border=True):
            st.markdown('### Today’s Nutrition');st.caption('Your logged food at a glance')
            st.markdown(f'<div class="muted">Energy consumed</div><div class="metric">{totals["Calorie"]:.0f} <span class="unit">kcal</span></div>',unsafe_allow_html=True)
            st.progress(min(totals['Calorie']/2000,1),text='of 2,000 kcal daily reference')
            x,y,z=st.columns(3);x.metric('Protein',f'{totals["Protein"]:.0f} g');y.metric('Carbs',f'{totals["CHO"]:.0f} g');z.metric('Fat',f'{totals["Fat"]:.0f} g')
        with st.container(border=True):
            st.markdown('### Daily Overview')
            if meals: st.info(f'{len(meals)} meal(s) logged today.')
            else: st.markdown('<div style="text-align:center;padding:1.2rem;background:#fafbff;border-radius:12px">🍽️<br><b>No meals logged</b><br>Add food to begin your day.</div>',unsafe_allow_html=True)
            if st.button('＋ LOG FOOD',type='primary',use_container_width=True): go('Add food');st.rerun()
        with st.container(border=True):
            st.markdown('### Weight Goal Overview');st.metric('Current weight',f'{st.session_state.weight} kg' if st.session_state.weight else 'Not logged')
            if st.button('LOG WEIGHT',use_container_width=True):go('Weight');st.rerun()
    with b:
        st.markdown('<div class="coach"><h3>✦ Mealwise Coach　🔒</h3><p>Log meals and portions to see your daily nutrition patterns.</p></div>',unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown('### Energy History (kcal)')
            if meals: st.bar_chart(pd.DataFrame({'Consumed':[m['values']['Calorie'] for m in meals]},index=[f'Meal {i+1}' for i in range(len(meals))],dtype=float),color='#00645f')
            else: st.line_chart(pd.DataFrame({'Consumed':[0,0,0,0]},index=['Mon','Tue','Wed','Today']),color='#00645f');st.caption('Log food to see your energy history.')
        with st.container(border=True):
            exui.dashboard_card(go,totals['Calorie'])
    with c:
        with st.container(border=True):
            st.markdown('### Water');st.markdown(f'<div class="metric">{st.session_state.water} <span class="unit">ml</span></div>',unsafe_allow_html=True)
            st.progress(min(st.session_state.water/2000,1),text='of 2,000 ml daily reference')
            if st.button('＋ ADD WATER',use_container_width=True):go('Water entry');st.rerun()
        with st.container(border=True):
            st.markdown('### Your Streaks');st.markdown('<div style="text-align:center;padding:1rem;background:#fafbff;border-radius:12px">🗓️<h2>0 day streak</h2>Start logging to begin your streak.</div>',unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown('### Weight Change');st.info('Log your weight to start tracking.')
        with st.container(border=True):
            st.markdown('### Sleep');st.info('No sleep data available.')
