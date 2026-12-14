"""Add food: recognise foods in a photo, set the grams and save the meal."""
from datetime import datetime

import pandas as pd
import streamlit as st
from PIL import Image

from backend import food_model
from backend.nutrition import FOODS, NUTRIENTS, estimate_nutrients, food_title, starting_portion
from frontend.navigation import home


@st.cache_resource
def load_model(path):
    return food_model.load(path)


def show(my_diary):
    c1,c2=st.columns(2)
    with c1:
        photo=st.file_uploader('Meal photo (optional)',type=['jpg','jpeg','png','webp'])
        if photo:
            try: st.image(Image.open(photo),use_container_width=True)
            except Exception: st.error('Could not read this image.')
            several=st.radio('What is in the photo?',['Several foods','One dish'],horizontal=True,key='photo_type')=='Several foods'
            if st.button('Identify food',type='primary'):
                st.session_state.food_prediction=[];st.session_state.food_drawn=None
                try:
                    with st.spinner('Loading the food model and analyzing the image…'):
                        if several and food_model.ALL_FOODS.exists():
                            found,st.session_state.food_drawn=food_model.find_foods(load_model(food_model.ALL_FOODS),Image.open(photo))
                            pieces=food_model.count_foods(found)
                            st.session_state.food_prediction=[(food,max(c for f,c,_ in found if f==food)) for food in pieces]
                        elif several:
                            st.session_state.food_prediction=food_model.name_several(load_model(food_model.ONE_DISH),Image.open(photo))
                            pieces={food:1 for food,_ in st.session_state.food_prediction}
                        else:
                            st.session_state.food_prediction=food_model.name_dish(load_model(food_model.ONE_DISH),Image.open(photo))
                            pieces={st.session_state.food_prediction[0][0]:1}
                        st.session_state.food_selection=list(pieces)
                        for food,count in pieces.items(): st.session_state['portion_'+food]=starting_portion(food,count)
                    if not pieces: st.warning('No food was recognised. Choose the foods from the list, or try a clearer photo.')
                except ImportError:
                    st.error('onnxruntime is not installed. Install the project requirements to enable food recognition.')
                except Exception as exc:
                    st.error(f'Food recognition could not run: {exc}')
            if st.session_state.get('food_prediction'):
                st.markdown('#### Model prediction')
                if st.session_state.get('food_drawn'): st.image(st.session_state.food_drawn,use_container_width=True)
                for rank,(label,confidence) in enumerate(st.session_state.food_prediction,1):
                    st.write(f'{rank}. **{food_title(label)}** · {confidence:.1%}')
                if st.session_state.food_prediction[0][1]<0.5:
                    st.warning('The model is not sure about this photo. Check the food before saving.')
                else: st.caption('The model can be wrong. Remove a wrong food with ✕, or add a missing one from the list.')
        else:
            st.info('Upload a meal photo and choose Identify food to see the model prediction.')
    with c2:
        st.session_state.food_selection = [
            food for food in (st.session_state.get('food_selection') or [])
            if food in FOODS
        ]
        foods=st.multiselect(
            'Food classes in this meal',FOODS,
            placeholder='Search rice, daal, biriyani, singara…',
            format_func=food_title,
            key='food_selection',
        )
        if foods:
            st.caption('Starting portions are rough serving estimates. Adjust each amount to match your meal; nutrition updates automatically.')
        for x in foods: st.session_state.setdefault('portion_'+x,starting_portion(x))
        portions={
            x: st.number_input(
                f'{food_title(x)} · estimated portion (g)',
                min_value=1,
                max_value=1500,
                step=10,
                key='portion_'+x,
                help='This is an editable serving estimate. A photo cannot show how many grams there are.',
            )
            for x in foods
        }
        values=estimate_nutrients(foods,portions)
        if values is not None:
            prediction=st.session_state.get('food_prediction',[])
            detected=foods[0] if len(foods)==1 and prediction and prediction[0][0]==foods[0] else None
            st.session_state.estimate={'food_label':detected,'foods':foods,'portions':portions,'values':values}
        else:
            st.session_state.pop('estimate',None)
        est=st.session_state.get('estimate')
        if est:
            st.markdown('#### Nutrition estimate')
            if len(foods)>1:
                st.dataframe(pd.DataFrame([{'Food':food_title(f),'Grams':portions[f],**{
                    f'{NUTRIENTS[k][0]} ({NUTRIENTS[k][1]})':round(v,1) for k,v in estimate_nutrients([f],portions).items() if v is not None
                }} for f in foods]),hide_index=True,use_container_width=True)
                st.markdown(f'**Total of {len(foods)} foods**')
            cols=st.columns(2)
            for i,(k,(label,unit)) in enumerate(NUTRIENTS.items()):
                value=est['values'][k]
                shown='Not provided' if value is None else (f'{value:.1f} {unit}' if unit else f'{value:.1f}')
                cols[i%2].metric(label,shown)
            if est.get('food_label'):
                st.caption(f"Prediction: {food_title(est['food_label'])} · scaled from the per-100 g chart.")
            else:
                st.caption('Scaled from the per-100 g chart.')
            st.warning('The per-100 g values are approximate. Actual nutrition varies with recipe and cooking method. Glycemic load is not in the chart.')
            if st.button('Save meal to diary',type='primary'):
                my_diary.add_meal({'time':datetime.now().strftime('%I:%M %p'),'food_label':est.get('food_label'),'foods':est['foods'],'grams':sum(est['portions'].values()),'values':est['values']});st.session_state.pop('estimate',None);home();st.rerun()
