"""Streamlit pages for the Exercise & Activity module.

All numbers come from ``backend/exercise.py``; this file only draws widgets.
"""
from __future__ import annotations

from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

from backend import exercise as ex

TEAL, ORANGE = '#00645f', '#ff633d'
PAGES = ['Exercise', 'Add exercise', 'Exercise history', 'Exercise reports', 'Exercise goals']
ESTIMATE_NOTE = ('Calories burned are estimates from MET values (MET × 3.5 × weight ÷ 200 × minutes). '
                 'Real energy use varies with fitness, terrain, technique and effort.')


@st.cache_resource
def get_store(path: str):
    return ex.ExerciseStore(path)


def store():
    return get_store(str(ex.default_db_path()))


def user_id():
    # Set at log in (login.sign_in). Every log and goal query is filtered by it.
    return st.session_state['user_id']


def is_admin():
    user = st.session_state.get('user')
    return bool(user and user['is_admin'])


# ---- small formatting helpers ---------------------------------------------
def fmt_minutes(value):
    value = value or 0
    return f'{value:.0f}' if float(value).is_integer() else f'{value:.1f}'


def fmt_distance(value):
    return '—' if value is None else f'{value:.2f}'.rstrip('0').rstrip('.')


def fmt_speed(value):
    return '—' if value is None else f'{value:.1f} km/h'


def activity_label(log):
    return f"{log['activity_icon']} {log['activity_name']}"


def flash(message):
    st.session_state.exercise_flash = message


def show_flash():
    message = st.session_state.pop('exercise_flash', None)
    if message:
        st.success(message)
        st.toast(message, icon='✅')


def nav_row(go, current):
    pages = PAGES
    cols = st.columns(len(pages))
    labels = {'Exercise': '📊 Overview', 'Add exercise': '＋ Add', 'Exercise history': '🗂 History',
              'Exercise reports': '📈 Reports', 'Exercise goals': '🎯 Goals', 'Manage activities': '⚙️ Activities'}
    for col, page in zip(cols, pages):
        if col.button(labels[page], key=f'exnav_{page}', use_container_width=True,
                      type='primary' if page == current else 'secondary'):
            if page == 'Add exercise':
                start_new_log()
            go(page)
            st.rerun()


def start_new_log():
    st.session_state.exercise_edit_id = None
    st.session_state.ex_form_for = None


def start_edit_log(log_id):
    st.session_state.exercise_edit_id = log_id
    st.session_state.ex_form_for = None


def summary_cards(summary, caption):
    c = st.columns(4)
    c[0].metric('Calories burned (est.)', f"≈ {summary['calories']:,} kcal")
    c[1].metric('Exercise duration', f"{fmt_minutes(summary['duration_minutes'])} min")
    c[2].metric('Total distance', 'Not recorded' if summary['distance_km'] is None else f"{fmt_distance(summary['distance_km'])} km")
    c[3].metric('Total steps', 'Not recorded' if summary['steps'] is None else f"{summary['steps']:,}")
    st.caption(caption)


def progress_bar(label, progress, actual_text, goal_text):
    if progress is None:
        return
    fraction, percent = progress
    st.progress(fraction, text=f'{label}: {actual_text} of {goal_text} · {percent}%')


def goal_bars(status):
    goals = status['goals']
    if not goals:
        st.info('No exercise goals set yet. Set a daily and weekly target to see your progress here.')
        return False
    progress_bar('Today', status['daily'], f"{status['day_minutes']} min", f"{goals['daily_duration_goal']} min")
    progress_bar('This week', status['weekly'], f"{status['week_minutes']} min", f"{goals['weekly_duration_goal']} min")
    if goals['daily_step_goal']:
        if status['day_steps'] is None:
            st.caption(f"Step goal: {goals['daily_step_goal']:,} steps. No steps recorded today, so step progress is not shown.")
        else:
            progress_bar('Steps today', status['steps'], f"{status['day_steps']:,}", f"{goals['daily_step_goal']:,}")
    return True


def bar_chart(df, x, y, title, color=TEAL, x_title=None, y_title=None, time_unit=None):
    enc_x = alt.X(f'{x}:T', title=x_title, timeUnit=time_unit) if time_unit else alt.X(f'{x}:O', title=x_title)
    chart = alt.Chart(df).mark_bar(color=color, cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=enc_x, y=alt.Y(f'{y}:Q', title=y_title), tooltip=list(df.columns),
    ).properties(title=title, height=230)
    st.altair_chart(chart, use_container_width=True)


def category_chart(rows, title='Exercise by category (minutes)'):
    if not rows:
        st.caption('No activities in this period.')
        return
    df = pd.DataFrame(rows)
    chart = alt.Chart(df).mark_arc(innerRadius=55).encode(
        theta=alt.Theta('duration_minutes:Q'),
        color=alt.Color('category:N', legend=alt.Legend(title=None, orient='bottom')),
        tooltip=['category', alt.Tooltip('duration_minutes:Q', title='minutes'), 'sessions'],
    ).properties(title=title, height=260)
    st.altair_chart(chart, use_container_width=True)


def daily_df(rows):
    df = pd.DataFrame(rows)
    df['day'] = pd.to_datetime(df['date']).dt.strftime('%a %d %b')
    return df


# ---- pages -------------------------------------------------------------------
def page_dashboard(go):
    s, uid = store(), user_id()
    show_flash()
    nav_row(go, 'Exercise')
    today = date.today()
    data = s.dashboard(uid, today)

    view = st.radio('Show', ['Today', 'This week'], horizontal=True, label_visibility='collapsed', key='ex_dash_view')
    if view == 'Today':
        summary_cards(data['today'], f"Today, {today:%d %b %Y}. {ESTIMATE_NOTE}")
    else:
        start, end = ex.week_bounds(today)
        summary_cards(data['week'], f"{start:%d %b} – {end:%d %b %Y}. {ESTIMATE_NOTE}")

    with st.container(border=True):
        st.markdown('### Goal progress')
        if not goal_bars(data['goals']):
            if st.button('🎯 Set goals', key='ex_dash_set_goals'):
                go('Exercise goals')
                st.rerun()

    recent = s.list_logs(uid, today - timedelta(days=55), today)
    if not s.list_logs(uid):
        st.markdown('<div style="text-align:center;padding:1.5rem;background:#fafbff;border-radius:12px">🏃<br>'
                    '<b>No exercise logged yet</b><br>Add your first activity to see charts and reports.</div>',
                    unsafe_allow_html=True)
        if st.button('＋ Add exercise', type='primary', key='ex_dash_empty_add'):
            start_new_log()
            go('Add exercise')
            st.rerun()
        return

    left, right = st.columns(2, gap='medium')
    with left:
        with st.container(border=True):
            df = daily_df(ex.daily_series(recent, today - timedelta(days=13), today))
            bar_chart(df[['day', 'duration_minutes']], 'day', 'duration_minutes', 'Daily exercise duration (last 14 days)',
                      y_title='minutes', x_title=None)
        with st.container(border=True):
            df = daily_df(ex.daily_series(recent, today - timedelta(days=29), today))
            chart = alt.Chart(df).mark_line(point=True, color=ORANGE).encode(
                x=alt.X('date:T', title=None), y=alt.Y('calories:Q', title='kcal (estimated)'),
                tooltip=['day', alt.Tooltip('calories:Q', title='kcal (est.)')],
            ).properties(title='Calories burned trend (last 30 days)', height=230)
            st.altair_chart(chart, use_container_width=True)
    with right:
        with st.container(border=True):
            week_start = ex.week_bounds(today)[0] - timedelta(weeks=7)
            weeks = pd.DataFrame(ex.weekly_series(recent, week_start, today))
            weeks['week'] = pd.to_datetime(weeks['week_start']).dt.strftime('Wk of %d %b')
            bar_chart(weeks[['week', 'duration_minutes', 'sessions']], 'week', 'duration_minutes',
                      'Weekly activity (last 8 weeks)', color='#3f7cac', y_title='minutes')
        with st.container(border=True):
            category_chart(ex.category_distribution(s.list_logs(uid, today - timedelta(days=29), today)),
                           'Exercise by category, last 30 days (minutes)')

    with st.container(border=True):
        st.markdown('### Recent activity')
        history_table(s.list_logs(uid)[:5])
        if st.button('See full history', key='ex_dash_history'):
            go('Exercise history')
            st.rerun()


def history_table(logs):
    if not logs:
        st.info('No exercise records for this filter.')
        return
    st.dataframe(pd.DataFrame([{
        'Activity': activity_label(l),
        'Date': l['date'].strftime('%d %b %Y'),
        'Duration (min)': fmt_minutes(l['duration_minutes']),
        'Intensity': ex.INTENSITY_LABELS[l['intensity']],
        'Distance (km)': fmt_distance(l['distance_km']),
        'Steps': '—' if l['steps'] is None else f"{l['steps']:,}",
        'Avg speed': fmt_speed(l['average_speed']),
        'Pace': ex.format_pace(l['pace']),
        'Calories (est. kcal)': f"≈ {l['estimated_calories']}",
    } for l in logs]), hide_index=True, use_container_width=True)


def page_add(go, profile_weight):
    s, uid = store(), user_id()
    nav_row(go, 'Add exercise')
    edit_id = st.session_state.get('exercise_edit_id')
    existing = None
    if edit_id:
        try:
            existing = s.get_log(uid, edit_id)
        except ex.NotFound:
            st.error('That exercise record no longer exists.')
            start_new_log()
            return

    form_for = edit_id or 'new'
    if st.session_state.get('ex_form_for') != form_for:
        # Prefill widgets once per record being edited (or once for a new entry).
        st.session_state.ex_form_for = form_for
        if existing:
            activity = s.activity(existing['activity_id'])
            st.session_state.ex_category = activity['category_id']
            st.session_state.ex_activity = existing['activity_id']
            st.session_state.ex_date = existing['date']
            st.session_state.ex_duration = float(existing['duration_minutes'])
            st.session_state.ex_intensity = existing['intensity']
            st.session_state.ex_weight = float(existing['weight_kg'])
            st.session_state.ex_distance = existing['distance_km']
            st.session_state.ex_steps = existing['steps']
        else:
            for key in ['ex_category', 'ex_activity', 'ex_distance', 'ex_steps']:
                st.session_state[key] = None
            st.session_state.ex_date = date.today()
            st.session_state.ex_duration = 30.0
            st.session_state.ex_intensity = 'moderate'
            st.session_state.ex_weight = float(profile_weight) if profile_weight else None

    if existing:
        st.info(f"Editing {activity_label(existing)} on {existing['date']:%d %b %Y}.")

    categories = s.categories()
    if not categories:
        st.warning('No exercise categories are available. Add one on the Activities page.')
        return
    st.markdown('#### 1. Choose a category')
    cols = st.columns(min(len(categories), 7))
    for i, cat in enumerate(categories):
        selected = st.session_state.ex_category == cat['id']
        if cols[i % len(cols)].button(f"{cat['icon']}  {cat['name']}", key=f"excat_{cat['id']}",
                                      use_container_width=True, type='primary' if selected else 'secondary'):
            if not selected:
                st.session_state.ex_category = cat['id']
                st.session_state.ex_activity = None
            st.rerun()
    if st.session_state.ex_category is None:
        st.caption('Pick a category to see its activities.')
        return

    activities = s.activities(st.session_state.ex_category)
    if existing and existing['activity_id'] not in [a['id'] for a in activities] \
            and s.activity(existing['activity_id'])['category_id'] == st.session_state.ex_category:
        activities.append(s.activity(existing['activity_id']))  # keep a retired activity editable
    st.markdown('#### 2. Choose an activity')
    if not activities:
        st.info('This category has no active activities yet.')
        return
    cols = st.columns(min(len(activities), 4))
    for i, act in enumerate(activities):
        selected = st.session_state.ex_activity == act['id']
        if cols[i % len(cols)].button(f"{act['icon']}  {act['name']}", key=f"exact_{act['id']}",
                                      use_container_width=True, type='primary' if selected else 'secondary'):
            st.session_state.ex_activity = act['id']
            st.rerun()
    activity = next((a for a in activities if a['id'] == st.session_state.ex_activity), None)
    if activity is None:
        st.caption('Pick an activity to enter its details.')
        return

    st.markdown(f"#### 3. {activity['icon']} {activity['name']} details")
    a, b = st.columns(2)
    with a:
        st.date_input('Exercise date', key='ex_date', max_value=date.today(), min_value=ex.EARLIEST_DATE, format='DD/MM/YYYY')
        st.number_input('Duration (minutes)', min_value=1.0, max_value=float(ex.MAX_DURATION), step=5.0, key='ex_duration')
        st.selectbox('Intensity', ex.INTENSITIES, key='ex_intensity', format_func=lambda i: (
            f"{ex.INTENSITY_LABELS[i]} · MET {activity['met_' + i]:g}"))
    with b:
        st.number_input('Body weight (kg)', min_value=ex.MIN_WEIGHT, max_value=ex.MAX_WEIGHT, step=0.5, key='ex_weight',
                        placeholder='Enter your weight',
                        help='Filled from your profile weight when you have logged one. Change it here for this activity only.')
        if not profile_weight:
            st.caption('Tip: log your weight on the Weight page and it will be filled in automatically.')
        if activity['supports_distance']:
            st.number_input('Distance (km, optional)', min_value=0.0, max_value=ex.MAX_DISTANCE, step=0.1, key='ex_distance',
                            placeholder='Leave empty if unknown')
        if activity['supports_steps']:
            st.number_input('Steps (optional)', min_value=0, max_value=ex.MAX_STEPS, step=100, key='ex_steps',
                            placeholder='From your phone or watch')

    data = {
        'date': st.session_state.ex_date,
        'duration_minutes': st.session_state.ex_duration,
        'intensity': st.session_state.ex_intensity,
        'weight_kg': st.session_state.ex_weight,
        'distance_km': st.session_state.ex_distance if activity['supports_distance'] else None,
        'steps': st.session_state.ex_steps if activity['supports_steps'] else None,
    }

    errors = []
    try:
        clean = ex.validate_log({**activity, 'is_active': True}, data)
    except ex.ValidationError as err:
        errors = err.errors
    else:
        met = activity['met_' + clean['intensity']]
        kcal = ex.calculate_calories(met, clean['weight_kg'], clean['duration_minutes'])
        speed = ex.calculate_speed(clean['distance_km'], clean['duration_minutes'])
        pace = ex.calculate_pace(clean['duration_minutes'], clean['distance_km'])
        with st.container(border=True):
            st.markdown('**Estimate preview**')
            p = st.columns(3)
            p[0].metric('Calories burned (est.)', f'≈ {kcal} kcal')
            p[1].metric('Average speed', fmt_speed(speed))
            p[2].metric('Pace', ex.format_pace(pace))
            st.caption(ESTIMATE_NOTE + (' Speed and pace need a distance.' if activity['supports_distance'] and speed is None else ''))

    for message in errors:
        st.error(message)

    save_col, cancel_col, _ = st.columns([1, 1, 3])
    if save_col.button('Update exercise' if existing else 'Save exercise', type='primary', key='ex_save', use_container_width=True):
        try:
            if existing:
                log = s.update_log(uid, existing['id'], activity['id'], data)
                flash(f"Updated {log['activity_name']} · ≈ {log['estimated_calories']} kcal (estimate).")
            else:
                log = s.create_log(uid, activity['id'], data)
                flash(f"Saved {log['activity_name']} · {fmt_minutes(log['duration_minutes'])} min · ≈ {log['estimated_calories']} kcal (estimate).")
        except ex.ValidationError as err:
            for message in err.errors:
                st.error(message)
        except ex.NotFound as err:
            st.error(str(err))
        else:
            start_new_log()
            go('Exercise')
            st.rerun()
    if cancel_col.button('Cancel', key='ex_cancel', use_container_width=True):
        start_new_log()
        go('Exercise history' if existing else 'Exercise')
        st.rerun()


def page_history(go):
    s, uid = store(), user_id()
    show_flash()
    nav_row(go, 'Exercise history')
    today = date.today()
    f1, f2 = st.columns([2, 1])
    picked = f1.date_input('Date range', value=(today - timedelta(days=29), today), max_value=today, key='ex_hist_range',
                           format='DD/MM/YYYY')
    categories = s.categories(include_inactive=True)
    cat_names = {c['id']: f"{c['icon']} {c['name']}" for c in categories}
    category = f2.selectbox('Category', [None] + list(cat_names), format_func=lambda c: 'All categories' if c is None else cat_names[c],
                            key='ex_hist_cat')
    if not isinstance(picked, (tuple, list)) or len(picked) != 2:
        st.info('Choose both a start and an end date.')
        return
    start, end = picked
    logs = s.list_logs(uid, start, end, category)
    st.caption(f'{len(logs)} record(s) from {start:%d %b %Y} to {end:%d %b %Y}.')
    if not logs:
        st.markdown('<div style="text-align:center;padding:1.2rem;background:#fafbff;border-radius:12px">🗂<br>'
                    '<b>No exercise records</b><br>Try a wider date range or add an activity.</div>', unsafe_allow_html=True)
        if st.button('＋ Add exercise', type='primary', key='ex_hist_add'):
            start_new_log()
            go('Add exercise')
            st.rerun()
        return

    pending = st.session_state.get('ex_pending_delete')
    for log in logs:
        with st.container(border=True):
            info, edit_col, del_col = st.columns([6, 1, 1])
            details = [f"{log['date']:%a %d %b %Y}", f"{fmt_minutes(log['duration_minutes'])} min",
                       ex.INTENSITY_LABELS[log['intensity']]]
            if log['distance_km']:
                details.append(f"{fmt_distance(log['distance_km'])} km · {fmt_speed(log['average_speed'])} · {ex.format_pace(log['pace'])}")
            if log['steps']:
                details.append(f"{log['steps']:,} steps")
            info.markdown(f"**{activity_label(log)}** · ≈ {log['estimated_calories']} kcal (est.)  \n"
                          f"<span class='muted'>{' · '.join(details)}</span>", unsafe_allow_html=True)
            if edit_col.button('Edit', key=f"ex_edit_{log['id']}", use_container_width=True):
                start_edit_log(log['id'])
                go('Add exercise')
                st.rerun()
            if del_col.button('Delete', key=f"ex_del_{log['id']}", use_container_width=True):
                st.session_state.ex_pending_delete = log['id']
                st.rerun()
            if pending == log['id']:
                st.warning('Delete this record? This cannot be undone.')
                y, n, _ = st.columns([1, 1, 4])
                if y.button('Yes, delete', key=f"ex_del_yes_{log['id']}", type='primary'):
                    try:
                        s.delete_log(uid, log['id'])
                        flash(f"Deleted {log['activity_name']} on {log['date']:%d %b %Y}.")
                    except ex.NotFound as err:
                        st.session_state.exercise_flash = None
                        st.error(str(err))
                    st.session_state.ex_pending_delete = None
                    st.rerun()
                if n.button('Cancel', key=f"ex_del_no_{log['id']}"):
                    st.session_state.ex_pending_delete = None
                    st.rerun()


def delta(current, previous, unit=''):
    if previous is None or current is None:
        return None
    diff = current - previous
    if diff == 0:
        return None
    return f'{diff:+,.0f}{unit}' if isinstance(diff, int) or float(diff).is_integer() else f'{diff:+,.2f}{unit}'


def page_reports(go):
    s, uid = store(), user_id()
    nav_row(go, 'Exercise reports')
    today = date.today()
    kind = st.radio('Report', ['Weekly', 'Monthly', 'Custom range'], horizontal=True, key='ex_report_kind')
    try:
        if kind == 'Weekly':
            day = st.date_input('Any day in the week', value=today, max_value=today, key='ex_rep_week', format='DD/MM/YYYY')
            report = s.weekly_report(uid, day)
        elif kind == 'Monthly':
            day = st.date_input('Any day in the month', value=today, max_value=today, key='ex_rep_month', format='DD/MM/YYYY')
            report = s.monthly_report(uid, day)
        else:
            picked = st.date_input('Date range', value=(today - timedelta(days=29), today), max_value=today,
                                   key='ex_rep_range', format='DD/MM/YYYY')
            if not isinstance(picked, (tuple, list)) or len(picked) != 2:
                st.info('Choose both a start and an end date.')
                return
            report = s.report(uid, picked[0], picked[1])
    except ex.ValidationError as err:
        for message in err.errors:
            st.error(message)
        return

    summary, prev = report['summary'], report['previous']
    ps, pe = report['previous_range']
    st.markdown(f"**{report['start']:%d %b %Y} – {report['end']:%d %b %Y}** "
                f"<span class='muted'>· compared with {ps:%d %b} – {pe:%d %b %Y}</span>", unsafe_allow_html=True)
    if summary['sessions'] == 0:
        st.info('No exercise recorded in this period.')
        if prev['sessions']:
            st.caption(f"Previous period: {prev['sessions']} session(s), {prev['duration_minutes']} min.")
        return

    r1 = st.columns(4)
    r1[0].metric('Sessions', summary['sessions'], delta(summary['sessions'], prev['sessions']))
    r1[1].metric('Total duration', f"{summary['duration_minutes']} min", delta(summary['duration_minutes'], prev['duration_minutes'], ' min'))
    r1[2].metric('Calories burned (est.)', f"≈ {summary['calories']:,} kcal", delta(summary['calories'], prev['calories'], ' kcal'))
    r1[3].metric('Total distance', 'Not recorded' if summary['distance_km'] is None else f"{fmt_distance(summary['distance_km'])} km")
    r2 = st.columns(4)
    r2[0].metric('Avg daily activity', f"{summary['average_daily_minutes']} min/day",
                 help=f"Total minutes ÷ {summary['days']} day(s) in the period up to today.")
    r2[1].metric('Most frequent activity', summary['most_frequent_activity'] or '—',
                 f"{summary['most_frequent_count']} session(s)", delta_color='off')
    r2[2].metric('Total steps', 'Not recorded' if summary['steps'] is None else f"{summary['steps']:,}")
    r2[3].metric('Average speed', fmt_speed(summary['average_speed']), help='Over sessions with a recorded distance.')
    st.caption(ESTIMATE_NOTE)

    left, right = st.columns(2, gap='medium')
    with left:
        with st.container(border=True):
            if kind == 'Monthly' or (report['end'] - report['start']).days > 31:
                weeks = pd.DataFrame(report['weekly'])
                weeks['week'] = pd.to_datetime(weeks['week_start']).dt.strftime('Wk of %d %b')
                bar_chart(weeks[['week', 'duration_minutes', 'calories', 'sessions']], 'week', 'duration_minutes',
                          'Weekly progress (minutes)', y_title='minutes')
                table = weeks.rename(columns={'week': 'Week', 'sessions': 'Sessions', 'duration_minutes': 'Minutes',
                                              'calories': 'Calories (est. kcal)', 'distance_km': 'Distance (km)'})
                table = table[['Week', 'Sessions', 'Minutes', 'Calories (est. kcal)', 'Distance (km)']]
            else:
                days = daily_df(report['daily'])
                bar_chart(days[['day', 'duration_minutes', 'calories', 'sessions']], 'day', 'duration_minutes',
                          'Daily progress (minutes)', y_title='minutes')
                table = days.rename(columns={'day': 'Day', 'sessions': 'Sessions', 'duration_minutes': 'Minutes',
                                             'calories': 'Calories (est. kcal)'})[['Day', 'Sessions', 'Minutes', 'Calories (est. kcal)']]
            st.dataframe(table, hide_index=True, use_container_width=True)
    with right:
        with st.container(border=True):
            category_chart(report['categories'])
    with st.container(border=True):
        st.markdown('### Sessions in this period')
        history_table(report['logs'])
        csv = pd.DataFrame([{k: l[k] for k in ['date', 'activity_name', 'category_name', 'duration_minutes', 'intensity',
                                               'weight_kg', 'distance_km', 'steps', 'average_speed', 'pace',
                                               'estimated_calories']} for l in report['logs']]).to_csv(index=False)
        st.download_button('Download CSV', csv, file_name=f"exercise-{report['start']}-{report['end']}.csv", mime='text/csv')


def page_goals(go):
    s, uid = store(), user_id()
    show_flash()
    nav_row(go, 'Exercise goals')
    goals = s.get_goals(uid) or {}
    st.markdown('<div class="muted">Progress uses only the activities you record. Steps count only when you enter them; '
                'they are never estimated from exercise time.</div>', unsafe_allow_html=True)
    with st.form('exercise_goals'):
        a, b, c = st.columns(3)
        daily = a.number_input('Daily exercise goal (minutes)', 1, 600, int(goals.get('daily_duration_goal') or 30), 5)
        weekly = b.number_input('Weekly exercise goal (minutes)', 1, 4200, int(goals.get('weekly_duration_goal') or 150), 10,
                                help='Many health guidelines suggest at least 150 minutes of moderate activity a week.')
        steps = c.number_input('Daily step goal (optional)', min_value=0, max_value=ex.MAX_STEPS,
                               value=goals.get('daily_step_goal'), step=500, placeholder='No step goal')
        submitted = st.form_submit_button('Save goals', type='primary')
    if submitted:
        try:
            s.save_goals(uid, daily, weekly, steps or None)
        except ex.ValidationError as err:
            for message in err.errors:
                st.error(message)
        else:
            flash('Exercise goals saved.')
            st.rerun()
    with st.container(border=True):
        st.markdown('### Current progress')
        goal_bars(s.goal_status(uid))


def page_admin(go, show_nav=True):
    s = store()
    if show_nav:
        nav_row(go, 'Exercise')
    if not is_admin():
        st.error('Only an administrator can manage exercise categories and activities.')
        return
    show_flash()
    st.caption('Manage exercise categories, activities and MET values. Changing a MET value affects new and edited '
               'records only; saved records keep the MET they were calculated with.')

    categories = s.categories(include_inactive=True)
    st.markdown('### Categories')
    st.dataframe(pd.DataFrame([{'Icon': c['icon'], 'Name': c['name'], 'Description': c['description'],
                                'Active': bool(c['is_active'])} for c in categories]), hide_index=True, use_container_width=True)
    cat_options = {c['id']: c for c in categories}
    pick = st.selectbox('Edit category', [None] + list(cat_options), key='admin_cat_pick',
                        format_func=lambda i: '＋ New category' if i is None else f"{cat_options[i]['icon']} {cat_options[i]['name']}")
    current = cat_options.get(pick, {})
    with st.form(f'admin_category_{pick}'):
        a, b, c = st.columns([2, 3, 1])
        name = a.text_input('Name', current.get('name', ''))
        desc = b.text_input('Description', current.get('description', ''))
        icon = c.text_input('Icon', current.get('icon', '🏅'), max_chars=4)
        active = st.checkbox('Active', bool(current.get('is_active', 1)))
        if st.form_submit_button('Save category', type='primary'):
            try:
                s.save_category(name, desc, icon, active, category_id=pick)
                flash(f'Category "{name.strip()}" saved.')
                st.rerun()
            except (ex.ValidationError, ex.NotFound) as err:
                st.error(str(err))

    st.markdown('### Activities')
    activities = s.activities(include_inactive=True)
    st.dataframe(pd.DataFrame([{
        'Icon': a['icon'], 'Activity': a['name'], 'Category': a['category_name'],
        'MET light': a['met_light'], 'MET moderate': a['met_moderate'], 'MET vigorous': a['met_vigorous'],
        'Distance': bool(a['supports_distance']), 'Steps': bool(a['supports_steps']),
        'Max speed (km/h)': a['max_speed_kmh'], 'Active': bool(a['is_active']),
    } for a in activities]), hide_index=True, use_container_width=True)
    act_options = {a['id']: a for a in activities}
    pick = st.selectbox('Edit activity', [None] + list(act_options), key='admin_act_pick',
                        format_func=lambda i: '＋ New activity' if i is None else f"{act_options[i]['icon']} {act_options[i]['name']}")
    current = act_options.get(pick, {})
    with st.form(f'admin_activity_{pick}'):
        a, b, c = st.columns([2, 2, 1])
        name = a.text_input('Name', current.get('name', ''))
        category_id = b.selectbox('Category', list(cat_options), format_func=lambda i: cat_options[i]['name'],
                                  index=list(cat_options).index(current['category_id']) if current else 0)
        icon = c.text_input('Icon', current.get('icon', '🏅'), max_chars=4)
        m1, m2, m3, m4 = st.columns(4)
        light = m1.number_input('MET light', 0.9, 25.0, float(current.get('met_light', 3.0)), 0.1)
        moderate = m2.number_input('MET moderate', 0.9, 25.0, float(current.get('met_moderate', 5.0)), 0.1)
        vigorous = m3.number_input('MET vigorous', 0.9, 25.0, float(current.get('met_vigorous', 7.0)), 0.1)
        max_speed = m4.number_input('Max speed km/h (optional)', min_value=0.0, max_value=200.0,
                                    value=current.get('max_speed_kmh'), step=1.0, placeholder='None')
        f1, f2, f3 = st.columns(3)
        distance = f1.checkbox('Records distance', bool(current.get('supports_distance', 0)))
        steps = f2.checkbox('Records steps', bool(current.get('supports_steps', 0)))
        active = f3.checkbox('Active', bool(current.get('is_active', 1)))
        if st.form_submit_button('Save activity', type='primary'):
            try:
                s.save_activity(category_id, name, light, moderate, vigorous, distance, steps, icon,
                                max_speed or None, active, activity_id=pick)
                flash(f'Activity "{name.strip()}" saved.')
                st.rerun()
            except (ex.ValidationError, ex.NotFound) as err:
                st.error(str(err))


def dashboard_card(go, food_calories):
    """Activity & net calories card for the main Mealwise dashboard."""
    s, uid = store(), user_id()
    today = s.dashboard(uid)
    burned = today['today']['calories']
    st.markdown('### Activity & Net Calories')
    a, b, c = st.columns(3)
    a.metric('Food consumed', f'{food_calories:.0f} kcal')
    b.metric('Exercise burned (est.)', f'≈ {burned:,} kcal')
    c.metric('Net calories', f'{food_calories - burned:.0f} kcal')
    st.caption('Net calories = food calories − estimated exercise calories. It is a simple tracking number, '
               'not your total daily energy expenditure (which also includes resting metabolism and daily movement).')
    t = today['today']
    if t['sessions']:
        st.write(f"Today: {t['sessions']} session(s) · {fmt_minutes(t['duration_minutes'])} min")
    else:
        st.write('No activity logged today.')
    goals = today['goals']
    if goals['goals']:
        progress_bar('Daily goal', goals['daily'], f"{goals['day_minutes']} min", f"{goals['goals']['daily_duration_goal']} min")
    if st.button('＋ LOG EXERCISE', use_container_width=True, key='dash_log_exercise'):
        start_new_log()
        go('Add exercise')
        st.rerun()
