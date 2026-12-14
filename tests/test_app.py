"""Automated UI tests for MealWise using Streamlit AppTest and pytest."""
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def app(username="tester", weight=70.0):
    """Return an AppTest that is already logged in as a regular user."""
    from backend import auth, exercise
    users = auth.UserStore(exercise.default_db_path())
    user = users.register(username, "password123", "password123", 25, weight, "female")
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.user = user
    at.session_state.user_id = str(user["id"])
    at.session_state.weight = user["weight_kg"]
    at.session_state.profile_name = user["display_name"]
    return at.run()


def admin_app(page="Admin overview"):
    """Log in through the Admin login tab with the default admin account."""
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="admin_login_username").input("admin")
    at.text_input(key="admin_login_password").input("admin12345")
    button(at, "Admin log in").click().run()
    at.session_state.admin_page = page
    return at.run()


def uid(at):
    return at.session_state.user_id


def open_page(page):
    at = app()
    at.session_state.page = page
    return at.run()


def fresh(at, page=None):
    """Redraw the app with the same session.

    After st.rerun(), AppTest still lists widgets that are no longer on the page and
    then fails to read them, so continue in a new AppTest instead.
    """
    new = AppTest.from_file(APP, default_timeout=60)
    for key in ('user', 'user_id', 'weight', 'profile_name', 'page', 'meals', 'barcode', 'barcode_count'):
        if key in at.session_state:
            new.session_state[key] = at.session_state[key]
    if page:
        new.session_state.page = page
    new.run()
    assert not new.exception
    return new


def metric(at, label):
    return next(m.value for m in at.metric if m.label == label)


def button(at, text):
    return next(b for b in at.button if text in b.label)


def test_dashboard_loads():
    at = app()
    assert not at.exception
    assert any("Your Dashboard" in m.value for m in at.markdown)


def test_single_food_nutrition():
    at = open_page("Add food")
    at.multiselect[0].set_value(["biriyani"]).run()
    assert metric(at, "Calories") == "255.0 kcal"
    assert metric(at, "Protein") == "10.5 g"


def test_multiple_foods_are_summed():
    at = open_page("Add food")
    at.multiselect[0].set_value(["biriyani", "kabab"]).run()
    at.number_input(key="portion_kabab").set_value(100).run()
    assert metric(at, "Calories") == "505.0 kcal"


def test_portion_change_recalculates():
    at = open_page("Add food")
    at.multiselect[0].set_value(["khichuri"]).run()
    at.number_input(key="portion_khichuri").set_value(200).run()
    assert metric(at, "Calories") == "250.0 kcal"


def test_glycemic_load_not_provided():
    at = open_page("Add food")
    at.multiselect[0].set_value(["haleem"]).run()
    assert metric(at, "Glycemic load") == "Not provided"


def test_save_meal_to_diary():
    at = open_page("Add food")
    at.multiselect[0].set_value(["biriyani"]).run()
    button(at, "Save meal to diary").click().run()
    assert at.session_state.page == "Dashboard"
    assert len(at.session_state.meals) == 1
    at = fresh(at, "Diary")
    assert any("Biriyani" in str(m.value) for m in at.markdown)


def test_trends_page_with_meals():
    at = open_page("Add food")
    at.multiselect[0].set_value(["porota"]).run()
    button(at, "Save meal to diary").click().run()
    at = fresh(at, "Trends")
    assert not at.exception


def test_add_water():
    at = open_page("Water entry")
    at.number_input[0].set_value(500).run()
    button(at, "Add water").click().run()
    assert at.session_state.water == 500


def test_log_weight():
    at = open_page("Weight")
    at.number_input[0].set_value(70.5).run()
    button(at, "Save weight").click().run()
    assert at.session_state.weight == pytest.approx(70.5)


def add_exercise(at, category, activity, minutes=30, weight=70.0, distance=None, steps=None):
    """Drive the Add exercise page through category and activity cards."""
    if at.session_state.page != "Add exercise":
        at.session_state.page = "Add exercise"
        at.run()
    button(at, category).click().run()
    button(at, activity).click().run()
    at.number_input(key="ex_duration").set_value(float(minutes)).run()
    at.number_input(key="ex_weight").set_value(float(weight)).run()
    if distance is not None:
        at.number_input(key="ex_distance").set_value(float(distance)).run()
    if steps is not None:
        at.number_input(key="ex_steps").set_value(steps).run()
    button(at, "Save exercise").click().run()
    return at


def test_log_exercise_saves_to_database():
    at = app()
    add_exercise(at, "Running", "Jogging", minutes=30, distance=5)
    assert not at.exception
    assert at.session_state.page == "Exercise"
    from backend import exercise
    logs = exercise.ExerciseStore(exercise.default_db_path()).list_logs(uid(at))
    assert len(logs) == 1
    assert logs[0]["activity_name"] == "Jogging"
    assert logs[0]["estimated_calories"] == exercise.calculate_calories(7.0, 70, 30)
    assert logs[0]["average_speed"] == 10.0
    assert any("Saved Jogging" in s.value for s in at.success)


def test_only_relevant_fields_shown():
    at = open_page("Add exercise")
    button(at, "Fitness").click().run()
    button(at, "Yoga").click().run()
    keys = {n.key for n in at.number_input}
    assert "ex_distance" not in keys and "ex_steps" not in keys
    button(at, "Walking").click().run()
    button(at, "Normal Walking").click().run()
    keys = {n.key for n in at.number_input}
    assert {"ex_distance", "ex_steps"} <= keys


def test_profile_weight_prefills_exercise_form():
    at = open_page("Weight")
    at.number_input[0].set_value(72.5).run()
    button(at, "Save weight").click().run()
    at.session_state.page = "Add exercise"
    at.session_state.ex_form_for = None
    at.run()
    button(at, "Gym").click().run()
    button(at, "Weight Training").click().run()
    assert at.number_input(key="ex_weight").value == pytest.approx(72.5)
    from backend import auth, exercise
    assert auth.UserStore(exercise.default_db_path()).get(int(uid(at)))["weight_kg"] == pytest.approx(72.5)


def test_profile_weight_used_without_logging_weight():
    at = open_page("Add exercise")
    button(at, "Fitness").click().run()
    button(at, "Yoga").click().run()
    assert at.number_input(key="ex_weight").value == pytest.approx(70.0)


def test_login_required():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("User log in" in b.label for b in at.button)
    assert any("Admin log in" in b.label for b in at.button)
    assert not any("Your Dashboard" in m.value for m in at.markdown)


def test_sign_up_collects_age_weight_gender():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="signup_username").input("omi")
    at.text_input(key="signup_password").input("secret123")
    at.text_input(key="signup_confirm").input("secret123")
    at.number_input(key="signup_age").set_value(23)
    at.number_input(key="signup_weight").set_value(58.5)
    at.radio(key="signup_gender").set_value("female")
    button(at, "Register").click().run()
    assert not at.exception
    user = at.session_state.user
    assert (user["username"], user["age"], user["weight_kg"], user["gender"]) == ("omi", 23, 58.5, "female")
    assert not user["is_admin"]  # registration only creates users
    assert any("Your Dashboard" in m.value for m in at.markdown)


def test_sign_up_requires_gender_age_weight():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="signup_username").input("omi")
    at.text_input(key="signup_password").input("secret123")
    at.text_input(key="signup_confirm").input("secret123")
    button(at, "Register").click().run()
    errors = " ".join(e.value for e in at.error)
    assert "Age" in errors and "Weight" in errors and "gender" in errors
    assert "user" not in at.session_state


def test_log_in_and_log_out():
    from backend import auth, exercise
    auth.UserStore(exercise.default_db_path()).register("omi", "secret123", "secret123", 23, 58, "female")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="user_login_username").input("omi")
    at.text_input(key="user_login_password").input("wrongpass")
    button(at, "User log in").click().run()
    assert any("Wrong username or password" in e.value for e in at.error)
    at.text_input(key="user_login_username").input("omi")
    at.text_input(key="user_login_password").input("secret123")
    button(at, "User log in").click().run()
    assert at.session_state.user["username"] == "omi"
    assert at.session_state.weight == 58
    at.session_state.page = "Account"
    at.run()
    at.button(key="account_logout").click().run()
    assert "user" not in at.session_state


def test_account_page_updates_profile():
    at = open_page("Account")
    at.number_input[0].set_value(30)
    at.number_input[1].set_value(66.0)
    at.radio[0].set_value("male")
    button(at, "Save account").click().run()
    user = at.session_state.user
    assert (user["age"], user["weight_kg"], user["gender"]) == (30, 66.0, "male")


def test_non_admin_cannot_manage_activities():
    at = app()
    at.session_state.page = "Manage activities"
    at.run()
    assert any("Only an administrator" in e.value for e in at.error)
    assert not any("Manage activities" in b.label for b in at.button)


def test_users_see_only_their_own_exercise():
    at = app()
    add_exercise(at, "Fitness", "Yoga", minutes=20)
    other = app("other")
    other.session_state.page = "Exercise history"
    other.run()
    assert not any(b.key and b.key.startswith("ex_edit_") for b in other.button)


def test_invalid_exercise_shows_error_and_does_not_save():
    at = open_page("Add exercise")
    button(at, "Walking").click().run()
    button(at, "Normal Walking").click().run()
    at.number_input(key="ex_weight").set_value(70.0).run()
    at.number_input(key="ex_distance").set_value(25.0).run()  # 25 km in 30 min walking
    button(at, "Save exercise").click().run()
    assert any("not realistic" in e.value for e in at.error)
    assert at.session_state.page == "Add exercise"


def test_edit_and_delete_from_history():
    at = app()
    add_exercise(at, "Fitness", "Yoga", minutes=20)
    at.session_state.page = "Exercise history"
    at.run()
    log_id = at.session_state.page and next(b.key for b in at.button if b.key and b.key.startswith("ex_edit_")).split("_")[-1]
    at.button(key=f"ex_edit_{log_id}").click().run()
    assert at.session_state.page == "Add exercise"
    assert at.number_input(key="ex_duration").value == 20
    at.number_input(key="ex_duration").set_value(45.0).run()
    button(at, "Update exercise").click().run()
    from backend import exercise
    store = exercise.ExerciseStore(exercise.default_db_path())
    assert store.get_log(uid(at), int(log_id))["duration_minutes"] == 45
    at.session_state.page = "Exercise history"
    at.run()
    at.button(key=f"ex_del_{log_id}").click().run()
    at.button(key=f"ex_del_yes_{log_id}").click().run()
    assert store.list_logs(uid(at)) == []


def test_exercise_pages_load_with_and_without_data():
    at = app()
    for page in ["Exercise", "Exercise history", "Exercise reports", "Exercise goals", "Manage activities"]:
        at.session_state.page = page
        at.run()
        assert not at.exception, page
    add_exercise(at, "Cycling", "Outdoor Cycling", minutes=60, distance=20)
    for page in ["Exercise", "Exercise history", "Exercise reports", "Exercise goals", "Manage activities"]:
        at.session_state.page = page
        at.run()
        assert not at.exception, page
    at.session_state.page = "Exercise reports"
    at.run()
    for kind in ["Monthly", "Custom range"]:
        at.radio(key="ex_report_kind").set_value(kind).run()
        assert not at.exception, kind


def test_goals_saved_and_progress_shown():
    at = open_page("Exercise goals")
    at.number_input[0].set_value(40)
    at.number_input[1].set_value(200)
    button(at, "Save goals").click().run()
    from backend import exercise
    goals = exercise.ExerciseStore(exercise.default_db_path()).get_goals(uid(at))
    assert goals["daily_duration_goal"] == 40 and goals["weekly_duration_goal"] == 200


def test_dashboard_shows_net_calories():
    at = open_page("Add food")
    at.multiselect[0].set_value(["biriyani"]).run()
    button(at, "Save meal to diary").click().run()
    at = fresh(at)
    add_exercise(at, "Fitness", "Yoga", minutes=60, weight=70)
    home_at = at
    home_at.session_state.page = "Dashboard"
    home_at.run()
    burned = round(2.5 * 3.5 * 70 / 200 * 60)
    assert metric(home_at, "Food consumed") == "255 kcal"
    assert metric(home_at, "Exercise burned (est.)") == f"≈ {burned} kcal"
    assert metric(home_at, "Net calories") == f"{255 - burned} kcal"
    # nutrition card is unchanged
    assert any("Energy consumed" in m.value for m in home_at.markdown)


def test_admin_can_add_activity():
    at = admin_app("Manage activities")
    at.text_input[0].input("Martial Arts")
    next(b for b in at.button if "Save category" in b.label).click().run()
    from backend import exercise
    store = exercise.ExerciseStore(exercise.default_db_path())
    assert "Martial Arts" in [c["name"] for c in store.categories()]


def test_add_note():
    at = open_page("New note")
    at.text_area[0].input("Ate late lunch").run()
    button(at, "Save note").click().run()
    assert at.session_state.notes == ["Ate late lunch"]


def test_account_name_saved():
    at = open_page("Account")
    at.text_input[0].input("Iftekhar")
    next(b for b in at.button if "Save account" in b.label).click().run()
    assert at.session_state.profile_name == "Iftekhar"


def test_back_navigation():
    at = app()
    next(b for b in at.button if "Diary" in b.label).click().run()
    assert at.session_state.page == "Diary"
    next(b for b in at.button if b.label == "←").click().run()
    assert at.session_state.page == "Dashboard"


def test_admin_login_opens_admin_area():
    at = admin_app()
    assert not at.exception
    assert at.session_state.user["is_admin"]
    assert any("Admin overview" in m.value for m in at.markdown)
    assert any("default admin password" in w.value for w in at.warning)
    assert not any("Your Dashboard" in m.value for m in at.markdown)
    for page in ["Users", "Manage activities", "Admin account"]:
        at.session_state.admin_page = page
        at.run()
        assert not at.exception, page


def test_user_cannot_use_admin_login_and_admin_cannot_use_user_login():
    from backend import auth, exercise
    auth.UserStore(exercise.default_db_path()).register("omi", "secret123", "secret123", 23, 58, "female")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input(key="admin_login_username").input("omi")
    at.text_input(key="admin_login_password").input("secret123")
    button(at, "Admin log in").click().run()
    assert any("not an admin account" in e.value for e in at.error)
    at.text_input(key="user_login_username").input("admin")
    at.text_input(key="user_login_password").input("admin12345")
    button(at, "User log in").click().run()
    assert any("admin account" in e.value for e in at.error)
    assert "user" not in at.session_state


def test_admin_creates_another_admin():
    at = admin_app("Users")
    at.text_input(key="new_admin_username").input("omi_admin")
    at.text_input(key="new_admin_password").input("strongpass1")
    at.text_input(key="new_admin_confirm").input("strongpass1")
    button(at, "Create admin").click().run()
    from backend import auth, exercise
    user, error = auth.UserStore(exercise.default_db_path()).authenticate("omi_admin", "strongpass1", "admin")
    assert error is None and user["is_admin"]


def test_admin_changes_default_password():
    at = admin_app("Admin account")
    at.text_input(key="pw_current").input("admin12345")
    at.text_input(key="pw_new").input("newadminpass")
    at.text_input(key="pw_confirm").input("newadminpass")
    button(at, "Change password").click().run()
    assert any("Password changed" in m.value for m in at.success)
    assert not at.session_state.user["must_change_password"]
    at.session_state.admin_page = "Admin overview"
    at.run()
    assert not any("default admin password" in w.value for w in at.warning)
