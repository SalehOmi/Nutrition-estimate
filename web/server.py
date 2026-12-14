"""The website: pages from web/static and the data behind them under /api.

Run on your computer:  python3 -m uvicorn web.server:app --reload
All rules and calculations are in backend/, the same code the Streamlit app uses.
"""
from __future__ import annotations

import io
import os
import time
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field

from backend import auth, barcode, db, exercise, food_model
from backend.diary import Diary
from backend.nutrition import FOODS, NUTRIENTS, estimate_nutrients, food_title, nutrition_reference, starting_portion

# Servers use UTC. "Today" should change at midnight in Bangladesh (UTC+6).
if os.environ.get('VERCEL'):
    os.environ['TZ'] = os.environ.get('MEALWISE_TIMEZONE', 'BDT-6')
    time.tzset()

STATIC = Path(__file__).parent / 'static'
SCANNER = Path(__file__).resolve().parents[1] / 'frontend' / 'barcode_scanner'
COOKIE = 'mealwise_session'
MAX_PHOTO = 4_000_000  # bytes; Vercel accepts requests up to 4.5 MB

app = FastAPI(title='Mealwise', docs_url=None, redoc_url=None, openapi_url=None)


# ---- errors ------------------------------------------------------------------
@app.exception_handler(exercise.ValidationError)
def invalid(request, error):
    return JSONResponse({'errors': error.errors}, 422)


@app.exception_handler(exercise.NotFound)
def not_found(request, error):
    return JSONResponse({'errors': [str(error)]}, 404)


@app.exception_handler(HTTPException)
def http_error(request, error):
    return JSONResponse({'errors': [error.detail]}, error.status_code)


@app.exception_handler(Exception)
def unexpected(request, error):
    return JSONResponse({'errors': ['Something went wrong on the server. Please try again in a moment.']}, 500)


# ---- saved data --------------------------------------------------------------
def path():
    if os.environ.get('VERCEL') and not db.online():
        raise HTTPException(503, 'The online database is not connected yet. Add DATABASE_URL in the Vercel project settings.')
    return exercise.default_db_path()


def users():
    return auth.UserStore(path())


def activities():
    return exercise.ExerciseStore(path())


def current_user(mealwise_session: Optional[str] = Cookie(None)):
    user = users().login_user(mealwise_session) if mealwise_session else None
    if not user:
        raise HTTPException(401, 'Please log in.')
    return user


def member(user=Depends(current_user)):
    if user['is_admin']:
        raise HTTPException(403, 'This page is for user accounts.')
    return user


def admin(user=Depends(current_user)):
    if not user['is_admin']:
        raise HTTPException(403, 'This page is for administrators.')
    return user


def my_diary(user=Depends(member)):
    return Diary(path(), user['id'])


def log_in(request, response, user):
    https = request.headers.get('x-forwarded-proto', request.url.scheme) == 'https'
    response.set_cookie(COOKIE, users().start_login(user['id']), max_age=auth.LOGIN_DAYS * 86400,
                        httponly=True, samesite='lax', secure=https)
    return user


# ---- accounts ----------------------------------------------------------------
class Login(BaseModel):
    username: str
    password: str
    role: str = 'user'


class Register(BaseModel):
    username: str
    password: str
    confirm: str
    age: Optional[float] = None
    weight_kg: Optional[float] = None
    gender: str = ''
    display_name: str = ''


class Profile(BaseModel):
    display_name: str = ''
    age: Optional[float] = None
    weight_kg: Optional[float] = None
    gender: str = ''


class Password(BaseModel):
    current: str
    new: str
    confirm: str


@app.post('/api/login')
def login(data: Login, request: Request, response: Response):
    user, error = users().authenticate(data.username, data.password, 'admin' if data.role == 'admin' else 'user')
    if error:
        raise HTTPException(401, error)
    return log_in(request, response, user)


@app.post('/api/register')
def register(data: Register, request: Request, response: Response):
    user = users().register(data.username, data.password, data.confirm, data.age, data.weight_kg, data.gender,
                            data.display_name)
    return log_in(request, response, user)


@app.post('/api/logout')
def logout(response: Response, mealwise_session: Optional[str] = Cookie(None)):
    if mealwise_session:
        users().end_login(mealwise_session)
    response.delete_cookie(COOKIE)
    return {}


@app.get('/api/me')
def me(user=Depends(current_user)):
    return user


@app.put('/api/profile')
def profile(data: Profile, user=Depends(member)):
    return users().update_profile(user['id'], data.display_name, data.age, data.weight_kg, data.gender)


@app.post('/api/password')
def password(data: Password, request: Request, response: Response, user=Depends(current_user)):
    return log_in(request, response, users().change_password(user['id'], data.current, data.new, data.confirm))


# ---- food --------------------------------------------------------------------
class Portion(BaseModel):
    food: str
    grams: float = Field(gt=0, le=1500)


class Meal(BaseModel):
    foods: list[Portion] = Field(min_length=1, max_length=40)


@lru_cache(maxsize=2)
def model(file):
    return food_model.load(file)


@app.get('/api/foods')
def foods():
    values = nutrition_reference()
    return [{'food': f, 'title': food_title(f), 'grams': starting_portion(f), 'per_100': values[f]} for f in FOODS]


@app.post('/api/photo')
def photo(file: UploadFile = File(...), mode: str = Form('several'), user=Depends(member)):
    """Find the foods in a photo. The photo is not saved."""
    content = file.file.read(MAX_PHOTO + 1)
    if len(content) > MAX_PHOTO:
        raise HTTPException(413, 'This photo is too large.')
    try:
        image = Image.open(io.BytesIO(content))
        if image.width * image.height > 40_000_000:
            raise ValueError
        image.load()
    except Exception:
        raise HTTPException(422, 'Could not read this photo. Use a JPG, PNG or WEBP file.') from None
    if mode == 'one':
        names = food_model.name_dish(model(food_model.ONE_DISH), image)
        return {'foods': [{'food': names[0][0], 'title': food_title(names[0][0]), 'confidence': names[0][1],
                           'pieces': 1, 'grams': starting_portion(names[0][0])}],
                'other': [{'title': food_title(n), 'confidence': c} for n, c in names[1:]], 'boxes': []}
    found, drawn = food_model.find_foods(model(food_model.ALL_FOODS), image)
    best = {}
    for food, confidence, _ in found:
        best[food] = max(confidence, best.get(food, 0))
    return {'foods': [{'food': f, 'title': food_title(f), 'confidence': best[f], 'pieces': n,
                       'grams': starting_portion(f, n)} for f, n in food_model.count_foods(found).items()],
            'other': [],
            'boxes': [{'title': food_title(f), 'box': [box[0] / drawn.width, box[1] / drawn.height,
                                                       box[2] / drawn.width, box[3] / drawn.height]}
                      for f, _, box in found]}


@app.post('/api/meals')
def add_meal(data: Meal, diary=Depends(my_diary)):
    portions = {p.food: p.grams for p in data.foods}
    names = list(portions)
    values = estimate_nutrients(names, portions)
    if values is None:
        raise HTTPException(422, 'One of these foods is not in the food list.')
    diary.add_meal({'time': datetime.now().strftime('%I:%M %p'), 'food_label': names[0] if len(names) == 1 else None,
                    'foods': names, 'grams': sum(portions.values()), 'values': values})
    return {}


def meal_line(meal):
    packaged = meal.get('packaged')
    title = f"{packaged['name']} ({packaged['amount']})" if packaged else ', '.join(food_title(f) for f in meal['foods'])
    return {'id': meal['id'], 'time': meal['time'], 'title': title, 'meal_type': meal.get('meal_type'),
            'calories': meal['values'].get('Calorie'), 'values': meal['values']}


def day_summary(meals):
    """Meals of one day with totals. Values that are unknown are left out of the totals."""
    return {'meals': [meal_line(m) for m in meals],
            'totals': {k: sum(m['values'].get(k) or 0 for m in meals) for k in NUTRIENTS}}


@app.get('/api/meals')
def meals(day: Optional[date] = None, diary=Depends(my_diary)):
    return day_summary(diary.meals(day.isoformat() if day else None))


@app.delete('/api/meals/{meal_id}')
def delete_meal(meal_id: int, diary=Depends(my_diary)):
    diary.delete_meal(meal_id)
    return {}


# ---- barcode -----------------------------------------------------------------
class Label(BaseModel):
    code: Optional[str] = None
    name: str = Field(max_length=120)
    brand: str = Field('', max_length=120)
    unit: str = Field('g', pattern='^(g|ml)$')
    per_100: dict[str, Optional[float]]


class Packaged(BaseModel):
    product: Label
    quantity: float = Field(gt=0, le=5000)
    meal_type: str = Field(pattern='^(Breakfast|Lunch|Snacks|Dinner)$')


def label_product(data):
    values = {k: data.per_100.get(k) for k in barcode.NUTRIENTS}
    if any(v is not None and not 0 <= v <= 100000 for v in values.values()):
        raise HTTPException(422, 'Nutrition values must be zero or more.')
    product = barcode.manual_product(data.name, data.brand, data.unit, values, data.code)
    if not product['name']:
        raise HTTPException(422, 'Enter a product name.')
    if not barcode.has_nutrition(product):
        raise HTTPException(422, 'Enter at least one nutrition value from the label.')
    return product


def product_reply(product):
    return {**product, 'has_nutrition': barcode.has_nutrition(product),
            'expected_calories': barcode.calorie_mismatch(product)}


@app.get('/api/barcode/{code}')
def find_product(code: str, any_number: bool = False, user=Depends(member)):
    try:
        code = barcode.normalize_barcode(code, check=not any_number)
    except barcode.CheckDigitError as error:
        return JSONResponse({'errors': [str(error)], 'unusual': True}, 422)
    except barcode.BarcodeError as error:
        raise HTTPException(422, str(error)) from None
    saved = barcode.SavedProducts(path()).get(user['id'], code)
    if saved:
        return product_reply(saved)
    try:
        return product_reply(barcode.fetch_product(code))
    except barcode.ProductNotFound:
        return JSONResponse({'errors': ['This product is not in the Open Food Facts database yet. Enter the values '
                                        'from the label once, and this barcode will work next time.'],
                             'code': code}, 404)
    except barcode.LookupFailed as error:
        raise HTTPException(502, str(error)) from None


@app.post('/api/products')
def save_product(data: Label, user=Depends(member)):
    if data.code:
        try:
            data.code = barcode.normalize_barcode(data.code, check=False)
        except barcode.BarcodeError as error:
            raise HTTPException(422, str(error)) from None
    product = label_product(data)
    if product['code']:
        barcode.SavedProducts(path()).save(user['id'], product)
    return product_reply(product)


@app.post('/api/meals/packaged')
def add_packaged(data: Packaged, diary=Depends(my_diary)):
    product = label_product(data.product)
    diary.add_meal({'time': datetime.now().strftime('%I:%M %p'), 'food_label': None, 'foods': [product['name']],
                    'grams': data.quantity if product['unit'] == 'g' else None,
                    'values': barcode.nutrition_for(product['per_100'], data.quantity), 'meal_type': data.meal_type,
                    'packaged': {'name': product['name'], 'amount': f"{data.quantity:g} {product['unit']}",
                                 'code': product['code']}})
    return {}


# ---- water, notes, dashboard -------------------------------------------------
class Water(BaseModel):
    ml: int = Field(ge=50, le=2000)


class Note(BaseModel):
    note: str = Field(max_length=2000)


@app.get('/api/today')
def today(user=Depends(member), diary=Depends(my_diary)):
    moved = activities().dashboard(str(user['id']))
    return {**day_summary(diary.meals()), 'water': diary.water(), 'weight_kg': user['weight_kg'], 'exercise': moved}


@app.post('/api/water')
def add_water(data: Water, diary=Depends(my_diary)):
    diary.add_water(data.ml)
    return {'water': diary.water()}


@app.delete('/api/water')
def clear_water(diary=Depends(my_diary)):
    diary.clear_water()
    return {'water': 0}


@app.get('/api/notes')
def notes(diary=Depends(my_diary)):
    return diary.notes()


@app.post('/api/notes')
def add_note(data: Note, diary=Depends(my_diary)):
    if not data.note.strip():
        raise HTTPException(422, 'Write something first.')
    diary.add_note(data.note.strip())
    return {}


@app.delete('/api/notes/{note_id}')
def delete_note(note_id: int, diary=Depends(my_diary)):
    diary.delete_note(note_id)
    return {}


# ---- exercise ----------------------------------------------------------------
class Log(BaseModel):
    activity_id: int
    date: str
    duration_minutes: Optional[float] = None
    weight_kg: Optional[float] = None
    intensity: str = 'moderate'
    distance_km: Optional[float] = None
    steps: Optional[float] = None


class Goals(BaseModel):
    daily: Optional[float] = None
    weekly: Optional[float] = None
    steps: Optional[float] = None


@app.get('/api/exercise/activities')
def list_activities(user=Depends(current_user)):
    return activities().activities(include_inactive=user['is_admin'])


@app.get('/api/exercise/logs')
def logs(user=Depends(member)):
    return activities().list_logs(str(user['id']))


@app.post('/api/exercise/logs')
def add_log(data: Log, user=Depends(member)):
    return activities().create_log(str(user['id']), data.activity_id, data.model_dump())


@app.put('/api/exercise/logs/{log_id}')
def edit_log(log_id: int, data: Log, user=Depends(member)):
    return activities().update_log(str(user['id']), log_id, data.activity_id, data.model_dump())


@app.delete('/api/exercise/logs/{log_id}')
def delete_log(log_id: int, user=Depends(member)):
    activities().delete_log(str(user['id']), log_id)
    return {}


@app.get('/api/exercise/goals')
def goals(user=Depends(member)):
    return activities().goal_status(str(user['id']))


@app.put('/api/exercise/goals')
def save_goals(data: Goals, user=Depends(member)):
    activities().save_goals(str(user['id']), data.daily, data.weekly, data.steps)
    return activities().goal_status(str(user['id']))


@app.get('/api/exercise/report')
def report(start: date, end: date, user=Depends(member)):
    return activities().report(str(user['id']), start, end)


# ---- admin -------------------------------------------------------------------
class NewAdmin(BaseModel):
    username: str
    password: str
    confirm: str
    display_name: str = ''


class Category(BaseModel):
    name: str = Field(max_length=100)
    description: str = Field('', max_length=250)
    icon: str = Field('🏅', max_length=16)
    is_active: bool = True


class Activity(BaseModel):
    category_id: int
    name: str = Field(max_length=100)
    icon: str = Field('🏅', max_length=16)
    met_light: Optional[float] = None
    met_moderate: Optional[float] = None
    met_vigorous: Optional[float] = None
    supports_distance: bool = False
    supports_steps: bool = False
    max_speed_kmh: Optional[float] = None
    is_active: bool = True


@app.get('/api/admin/overview')
def overview(user=Depends(admin)):
    return {'stats': users().stats(), 'users': users().list_users(),
            'categories': activities().categories(include_inactive=True),
            'activities': activities().activities(include_inactive=True)}


@app.post('/api/admin/admins')
def new_admin(data: NewAdmin, user=Depends(admin)):
    return users().create_admin(data.username, data.password, data.confirm, data.display_name)


@app.post('/api/admin/categories')
def save_category(data: Category, id: Optional[int] = None, user=Depends(admin)):
    return {'id': activities().save_category(data.name, data.description, data.icon, data.is_active, id)}


@app.post('/api/admin/activities')
def save_activity(data: Activity, id: Optional[int] = None, user=Depends(admin)):
    if data.category_id not in [c['id'] for c in activities().categories(include_inactive=True)]:
        raise HTTPException(422, 'Choose a category.')
    return {'id': activities().save_activity(**data.model_dump(), activity_id=id)}


# ---- pages -------------------------------------------------------------------
@app.get('/api/health')
def health():
    """Shows whether the database answers. No private data."""
    users().stats()
    return {'ok': True, 'database': 'online' if db.online() else 'sqlite'}


@app.get('/')
def index():
    return FileResponse(STATIC / 'index.html')


app.mount('/static', StaticFiles(directory=STATIC), name='static')
app.mount('/scanner', StaticFiles(directory=SCANNER, html=True), name='scanner')
