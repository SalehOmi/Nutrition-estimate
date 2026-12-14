"""Diary, water, weight, notes and trends."""
from datetime import date

import pandas as pd
import streamlit as st

from frontend.navigation import go, home
from frontend.views import barcode, login


def show(my_diary):
    day=st.date_input('Day',value=date.today(),max_value=date.today(),key='diary_day')
    meals=my_diary.meals(day.isoformat())
    for meal in meals:
        line,remove=st.columns([8,1])
        line.write(barcode.diary_line(meal) if meal.get('packaged') else f"{meal['time']} · {(meal.get('food_label') or ', '.join(meal['foods']) or 'Meal').replace('_',' ').title()} · {meal['values']['Calorie']:.0f} kcal")
        if remove.button('🗑️',key=f"meal_delete_{meal['id']}",help='Delete this meal'): my_diary.delete_meal(meal['id']);st.rerun()
    if meals: st.markdown(f"**Total: {sum(m['values'].get('Calorie') or 0 for m in meals):.0f} kcal**")
    else: st.info('Your diary is empty.' if day==date.today() else 'No meals were logged on this day.')
    if st.button('＋ Add food',type='primary'):go('Add food');st.rerun()


def water(my_diary):
    st.metric('Water logged today',f'{st.session_state.water} ml')
    if st.button('Add water',type='primary'):go('Water entry');st.rerun()
    if st.session_state.water and st.button('Reset today’s water'):my_diary.clear_water();st.rerun()


def add_water(my_diary):
    amount=st.number_input('Water amount (ml)',50,2000,250,50)
    if st.button('Add water',type='primary'):my_diary.add_water(amount);home();st.rerun()


def weight(user):
    w=st.number_input('Weight (kg)',20.0,300.0,float(st.session_state.weight or 68.0),.1)
    if st.button('Save weight',type='primary'):login.refresh_user(login.users().update_weight(user['id'],w));home();st.rerun()


def notes(my_diary):
    if st.session_state.notes:
        for entry in my_diary.notes():
            line,remove=st.columns([8,1])
            line.caption(entry['day']);line.write(entry['note'])
            if remove.button('🗑️',key=f"note_delete_{entry['id']}",help='Delete this note'): my_diary.delete_note(entry['id']);st.rerun()
    else: st.write('No notes yet.')


def add_note(my_diary):
    note=st.text_area('Note')
    if st.button('Save note',type='primary'):
        if note.strip():my_diary.add_note(note.strip())
        home();st.rerun()


def trends(meals):
    if meals:st.line_chart(pd.DataFrame({'Calories':[m['values']['Calorie'] for m in meals]},index=range(1,len(meals)+1),dtype=float))
    else:st.info('Log meals to see your nutrition trends.')
