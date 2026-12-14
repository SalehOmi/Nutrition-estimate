# Mealwise

Mealwise is a Streamlit food diary and nutrition dashboard built around the FoodBD dataset.

## Project structure

```
app.py                  starts the Streamlit app and chooses the page
web/                    the website version, for Vercel
  server.py             FastAPI server: the pages and the /api data
  static/               HTML, CSS and JavaScript
frontend/               what the user sees (Streamlit)
  styles.py             colours, fonts and layout rules
  layout.py             sidebar menu and top bar
  navigation.py         current page, back and home
  views/                one file per page: login, admin, dashboard, add_food, diary, barcode, exercise, account, info
  barcode_scanner/      camera scanner (HTML and JavaScript)
backend/                logic and saved data, no page code
  auth.py               accounts, passwords, staying logged in
  food_model.py         finds foods in a photo
  nutrition.py          portions and nutrition estimate
  barcode.py            product lookup and saved products
  diary.py              meals, water and notes
  exercise.py           activities, calories burned and goals
  db.py                 SQLite on your computer, MySQL or TiDB online
  paths.py              where the data and model folders are
models/                 trained YOLO models (ONNX)
data/                   nutrition values, mealwise.db (created on first run), reference tables
notebooks/              Kaggle training notebooks
dataset/                labelled photos for training (not in the project zip)
training/               older scripts for training on this computer
tests/                  automated tests
```

There are two versions of the app, and both use the same `backend/`: the Streamlit app (`app.py` and `frontend/`) and the website (`web/`).

## Run in VS Code

Open this project folder in VS Code, open **Terminal → New Terminal**, then run:

    python3 -m pip install -r requirements-streamlit.txt
    python3 -m streamlit run app.py

Open the localhost URL shown in the terminal, usually http://localhost:8501.

The three-dot menu in the top bar contains Account, Preferences, and About. Account settings are stored for the current app session. Use the Back button to return to the previous section.

Food entries can be selected manually and portions adjusted. Nutrition numbers are rough comparisons to similar whole meals in FoodBD; they are not per-ingredient lab values.

## Website on Vercel

Run it on your computer, then open http://localhost:8000:

    python3 -m pip install -r requirements.txt uvicorn
    python3 -m uvicorn web.server:app --reload

Vercel reads `pyproject.toml` and runs `web/server.py`. Set these under **Project Settings → Environment Variables**:

| Name | Value |
|---|---|
| `DATABASE_URL` | `mysql://user:password@host:4000/database` from TiDB Cloud or another MySQL server. Required: Vercel does not keep files. The tables are created on first use. |
| `MEALWISE_ADMIN_PASSWORD` | Password of the first admin account. Without it no admin is created online, because the default password is public. |
| `MEALWISE_TIMEZONE` | Optional. Decides when a new day starts. Default `BDT-6`, Bangladesh time. |

`/api/health` shows whether the database is connected. Photos are made smaller in the browser and are not saved.

## Food photo recognition

On **Add food**, upload a photo and choose **Identify food**. The code is in `backend/food_model.py`; both models are YOLO models in ONNX format.

* **Several foods** (`models/all_foods.onnx`, made from `multi_food_best.pt`): draws a box around every food it finds, out of 83 foods. YOLO11s, trained for 15 epochs on Kaggle with `notebooks/yolo_multi_food_prediction.ipynb`. On the 1400 test photos: mAP50 0.72, precision 0.78, recall 0.66 (each the average over the 83 foods). Weak on foods with few photos, such as green-pea, mango, apple, lemon and guava.
* **One dish** (`models/one_dish.onnx`, made from `yolo_food_best.pt`): names the dish out of 19 Bangladeshi dishes. On 817 photos it was not trained on, it was right 75% of the time.

Nutrition per food = value per 100 g × grams ÷ 100, and the total is the sum. Foods counted in pieces start at pieces × weight of one piece, other foods at a usual serving. If two names cover the same item, only the surer one is counted.

To train the model again, run `notebooks/yolo_multi_food_prediction.ipynb` on Kaggle with `dataset/multi_food_dataset.zip` and copy `all_foods.onnx` from its output to `models/`.

The foods and grams can always be changed before saving. `data/nutrition_per_100g.csv` has approximate values for every food: `supplied chart` rows come from the project's chart, `typical value` rows are general estimates for the cooked food, not laboratory values. Totals are `per-100 g value × grams / 100`. Glycemic load is not in the chart, so it is shown as unavailable.

## Barcode scanner

Open **Barcode** in the sidebar to read the barcode of a packaged food (EAN-13, EAN-8, UPC-A, or an all-digit Code 128 as on some local packets) with the device camera, or type the number. The product name, brand, image and nutrition come from [Open Food Facts](https://world.openfoodfacts.org/). Set the amount eaten and the meal, then choose **Add to diary**.

* Nutrition = per-100 value × consumed quantity ÷ 100, in grams or millilitres depending on the product. Missing values are shown as unavailable, not 0, and are left out of the daily total.
* If the stated calories do not fit the protein, carbohydrates and fat (4, 4 and 9 kcal per gram), a warning asks you to check the label and lets you type its values.
* If a product is not found, or has no nutrition data, its label values can be entered by hand. They are saved for that user and barcode in `data/mealwise.db`, so the next scan finds the product. Many Bangladeshi products are not in Open Food Facts yet.
* Browsers only allow the camera on `localhost` or `https://` addresses. On another address, such as a phone opening `http://<computer-ip>:8501`, type the number instead.
* `backend/barcode.py` holds the lookup and calculations, `frontend/views/barcode.py` the page, and `frontend/barcode_scanner/` the camera component with the [ZXing](https://github.com/zxing-js/browser) library (MIT licence).

## Accounts: user login, admin login and register

Mealwise opens on a screen with three tabs:

* **User login**: for regular users.
* **Admin login**: for administrators. It opens the admin area (overview, users, manage exercise activities, change password) instead of the food and exercise tracker.
* **Register**: creates a user account. It asks for a username, a password (8+ characters), **age**, **weight (kg)** and **gender (male/female)**, plus an optional display name.

Each account can only log in on the tab for its own role. Passwords are stored as salted PBKDF2-SHA256 hashes in `data/mealwise.db`.

**Default admin:** on first run the app creates the admin account `admin` with password `admin12345`, and keeps reminding you until you change the password under **Admin account**. To choose your own credentials, set `MEALWISE_ADMIN_USERNAME` and `MEALWISE_ADMIN_PASSWORD` before the first run. Further admin accounts can only be added by an admin on the **Users** page, never through Register.

For users: profile weight fills in the exercise form. The Weight page and the Account page (age, weight, gender, password) update the profile. Exercise records and goals are private to each user. Meals, water and notes are saved for each user too. You stay logged in after a page reload for up to 7 days: the browser keeps a random token in a cookie and the database keeps only its hash. **Log out** removes it, and changing the password logs out other browsers. Use Log out on a shared computer.

## Exercise & Activity tracking

Open **Exercise** in the sidebar (or **🏃 EXERCISE** on the dashboard) to log activities, see charts, set goals and view reports.

* **Add exercise**: choose a category card, then an activity card. Only the fields that fit the activity are shown (distance for walking, running, cycling, treadmill and swimming; steps for walking, running and treadmill). Body weight is filled from the Weight page when you have logged it, and can be changed for one activity.
* **Calculations** live in `backend/exercise.py`, not in the page code:
  * Calories (estimate) = MET × 3.5 × weight (kg) ÷ 200 × minutes, rounded to a whole kcal
  * Speed (km/h) = distance ÷ hours, Pace (min/km) = minutes ÷ distance. Both are left empty when no distance is entered.
  * Steps and distance are never estimated from duration.
* **MET values** (light / moderate / vigorous) are approximate figures from the Compendium of Physical Activities. They are stored in the database and can be changed on **Exercise → Manage activities**, where categories and activities can also be added or switched off.
* **Data storage**: user accounts, meals, water, notes, exercise records and goals are saved in a SQLite database at `data/mealwise.db`, created on first run. Set `MEALWISE_DB_PATH` to use another file. `backend/diary.py` saves the meals, water and notes. The dashboard shows today; the Diary page can open earlier days.
* The main dashboard shows **Food consumed**, **Exercise burned (est.)** and **Net calories**. Net calories is a simple tracking number, not total daily energy expenditure.

## Tests

    python3 -m pip install -r requirements-streamlit.txt -r requirements-dev.txt
    python3 -m pytest tests -q

`tests/test_exercise.py` covers the calculations, validation, per-user access, CRUD, aggregation and goals. `tests/test_app.py` drives the real Streamlit pages with Streamlit's AppTest. Each test uses its own temporary database.
# Nutrition-estimate
# Nutrition-estimate
