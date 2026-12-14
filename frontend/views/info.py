"""Food list, plans, support and about."""
import pandas as pd
import streamlit as st

from backend.nutrition import FOODS, NUTRITION_REF_PATH, food_title

TEXT = {
    'Plans': 'Mealwise nutrition dashboard · Free',
    'Support': 'Support information will be available here.',
    'About': 'Mealwise helps track estimated nutrition from FoodBD meals.',
}


def foods():
    st.caption(f'{len(FOODS)} foods · approximate values per 100 g')
    table=pd.read_csv(NUTRITION_REF_PATH).drop(columns=['glycemic_load']);table['food_class']=table['food_class'].map(food_title)
    table.columns=['Food','Calories (kcal)','Protein (g)','Carbs (g)','Fat (g)','Fiber (g)','Source']
    st.dataframe(table,hide_index=True,use_container_width=True)


def text(page):
    st.info(TEXT[page])
