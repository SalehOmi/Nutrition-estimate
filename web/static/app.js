// Mealwise website. Each page is one function that fills #page. Data comes from /api (web/server.py).
const $ = (selector, root = document) => root.querySelector(selector);
const page = $('#page');
let user = null;      // the logged-in user
let flash = '';       // a message to show after the next page has opened
let foodList = [];    // every food with its values per 100 g

// ---- small helpers ----------------------------------------------------------
// Always use esc() around text that comes from people or from the server.
const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const num = (value, digits = 0) => value == null ? '—' : Number(value).toFixed(digits);
const isoDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const daysAgo = n => { const d = new Date(); d.setDate(d.getDate() - n); return isoDay(d); };

function say(text, kind = 'good') {
  $('#message').innerHTML = text ? `<div class="notice ${kind}">${[].concat(text).map(esc).join('<br>')}</div>` : '';
  if (text) window.scrollTo({top: 0});
}

// Open another page and show a message there.
function openPage(id, text) {
  flash = text;
  if (location.hash === '#' + id) show(); else location.hash = id;
}

async function api(path, method = 'GET', body) {
  const options = {method, headers: {}};
  if (body instanceof FormData) options.body = body;
  else if (body) { options.body = JSON.stringify(body); options.headers['Content-Type'] = 'application/json'; }
  let response;
  try { response = await fetch('/api' + path, options); }
  catch { throw {errors: ['Could not reach the server. Check your internet connection.']}; }
  const data = await response.json().catch(() => ({}));
  if (response.ok) return data;
  if (response.status === 401 && user) { user = null; start(); }
  const errors = data.errors || (data.detail ? ['Check the values you entered.'] : ['Something went wrong. Please try again.']);
  throw {...data, errors, status: response.status};
}

// Run an action from a button or form: block double clicks and show errors.
async function run(button, action) {
  if (button) button.disabled = true;
  say('');
  try { await action(); }
  catch (error) { if (!error.errors) console.error(error); say(error.errors || 'Something went wrong. Please try again.', 'error'); }
  finally { if (button) button.disabled = false; }
}

function onSubmit(form, action) {
  form.addEventListener('submit', event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    for (const input of form.querySelectorAll('input[type=number]')) data[input.name] = input.value === '' ? null : Number(input.value);
    for (const input of form.querySelectorAll('input[type=checkbox]')) data[input.name] = input.checked;
    run(event.submitter, () => action(data));
  });
}
const onClick = (selector, action, root = page) => root.querySelectorAll(selector).forEach(b => b.addEventListener('click', () => run(b, () => action(b))));

const field = (label, name, type = 'text', value = '', extra = '') => `<label>${label}<input name="${name}" type="${type}" value="${esc(value)}" ${type === 'number' ? 'step="any"' : ''} ${extra}></label>`;
const options = (list, chosen) => list.map(([value, text]) => `<option value="${esc(value)}" ${String(value) === String(chosen) ? 'selected' : ''}>${esc(text)}</option>`).join('');
const bar = part => `<div class="bar"><i style="width:${Math.min(Math.max(part, 0), 1) * 100}%"></i></div>`;
const tile = (label, value) => `<div><div class="muted">${label}</div><b>${value}</b></div>`;
function chart(rows, unit) {  // rows: [name, value]
  const most = Math.max(...rows.map(r => r[1] || 0), 1);
  return `<div class="chart">${rows.map(([name, value]) => `<div class="row"><span class="name">${esc(name)}</span>${bar((value || 0) / most)}<span class="value">${value == null ? 'unknown' : num(value) + ' ' + unit}</span></div>`).join('')}</div>`;
}
const NUTRIENTS = [['Calorie', 'Calories', 'kcal'], ['Protein', 'Protein', 'g'], ['CHO', 'Carbohydrates', 'g'], ['Fat', 'Fat', 'g'], ['Fiber', 'Fiber', 'g']];
const LABEL = [...NUTRIENTS, ['Sugar', 'Sugar', 'g'], ['Sodium', 'Sodium', 'mg']];
const mealRow = meal => `<div class="row line"><span class="grow">${esc(meal.time)} · ${meal.meal_type ? esc(meal.meal_type) + ' · ' : ''}${esc(meal.title)} · ${meal.calories == null ? 'calories unavailable' : num(meal.calories) + ' kcal'}</span><button class="plain" data-meal="${meal.id}" aria-label="Delete this meal">🗑️</button></div>`;

// ---- log in -----------------------------------------------------------------
function loginPage(tab = 'user') {
  $('#menu').hidden = $('#top').hidden = true;
  const tabs = [['user', '👤 User login'], ['admin', '🛡️ Admin login'], ['register', '📝 Register']];
  page.innerHTML = `<div class="narrow"><div class="brand dark">◉ meal<b>wise</b></div><br>
    <div class="tabs">${tabs.map(([id, text]) => `<button class="${id === tab ? 'on' : ''}" data-tab="${id}">${text}</button>`).join('')}</div>
    <form class="card">${field('Username', 'username', 'text', '', 'required autocomplete="username"')}
    ${tab === 'register' ? field('Display name (optional)', 'display_name') : ''}
    ${field('Password', 'password', 'password', '', `required autocomplete="${tab === 'register' ? 'new-password' : 'current-password'}"`)}
    ${tab === 'register' ? field('Confirm password', 'confirm', 'password', '', 'required autocomplete="new-password"') + field('Age (years)', 'age', 'number', '', 'required') + field('Weight (kg)', 'weight_kg', 'number', '', 'required')
      + `<label>Gender<select name="gender" required><option value="">Choose</option>${options([['male', 'Male'], ['female', 'Female']])}</select></label>` : ''}
    <button class="main">${tab === 'register' ? 'Register' : 'Log in'}</button></form></div>`;
  page.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { say(''); loginPage(b.dataset.tab); });
  onSubmit($('form', page), async data => {
    user = tab === 'register' ? await api('/register', 'POST', data) : await api('/login', 'POST', {...data, role: tab});
    location.hash = '';
    start();
  });
}

// ---- dashboard --------------------------------------------------------------
async function dashboard() {
  const d = await api('/today'), t = d.totals, burned = d.exercise.today.calories;
  page.innerHTML = `<div class="card row"><b class="grow">Quick add</b><a class="button" href="#add-food">🍎 Food</a><a class="button" href="#barcode">📷 Barcode</a><a class="button" href="#add-exercise">🏃 Exercise</a><a class="button" href="#water">💧 Water</a><a class="button" href="#notes">📝 Note</a></div>
  <div class="grid">
    <div class="card"><h2>Today’s nutrition</h2><div class="muted">Energy consumed</div><div class="big">${num(t.Calorie)} <small>kcal</small></div>${bar(t.Calorie / 2000)}<div class="muted">of 2,000 kcal daily reference</div><br>
      <div class="row">${tile('Protein', num(t.Protein) + ' g')}${tile('Carbs', num(t.CHO) + ' g')}${tile('Fat', num(t.Fat) + ' g')}</div></div>
    <div class="card"><h2>Activity and net calories</h2><div class="row">${tile('Food consumed', num(t.Calorie) + ' kcal')}${tile('Exercise (est.)', '≈ ' + num(burned) + ' kcal')}${tile('Net calories', num(t.Calorie - burned) + ' kcal')}</div><p class="muted">${d.exercise.today.duration_minutes} min exercise today. Net calories is a simple tracking number.</p></div>
    <div class="card"><h2>Water</h2><div class="big">${d.water} <small>ml</small></div>${bar(d.water / 2000)}<div class="muted">of 2,000 ml daily reference</div></div>
    <div class="card"><h2>Weight</h2><div class="big">${num(d.weight_kg, 1)} <small>kg</small></div><a href="#account">Update</a></div>
  </div><br>
  <div class="card"><h2>Meals today</h2>${d.meals.length ? chart(d.meals.map(m => [m.title, m.calories]), 'kcal') : '<p class="muted">No meals logged. Add food to begin your day.</p>'}</div>`;
}

// ---- diary ------------------------------------------------------------------
async function diary(day = isoDay()) {
  const d = await api('/meals?day=' + day);
  page.innerHTML = `<div class="card"><label>Day<input type="date" id="day" value="${day}" max="${isoDay()}"></label>
    ${d.meals.map(mealRow).join('') || '<p class="muted">No meals on this day.</p>'}
    ${d.meals.length ? `<p><b>Total: ${num(d.totals.Calorie)} kcal</b></p>` : ''}<a class="button main" href="#add-food">＋ Add food</a></div>`;
  $('#day').onchange = event => run(null, () => diary(event.target.value || isoDay()));
  onClick('[data-meal]', async b => { await api('/meals/' + b.dataset.meal, 'DELETE'); await diary(day); });
}

// ---- add food: photo, portions, nutrition -------------------------------------
// Make the photo smaller in the browser: faster, and the server accepts at most 4.5 MB.
async function shrink(file) {
  let picture;
  try { picture = await createImageBitmap(file, {imageOrientation: 'from-image'}); }
  catch { throw {errors: ['Could not read this photo. Use a JPG, PNG or WEBP file.']}; }
  const scale = Math.min(1, 1280 / Math.max(picture.width, picture.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  const pen = canvas.getContext('2d');
  pen.fillStyle = '#fff';
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  return new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.88));
}

async function addFood() {
  if (!foodList.length) foodList = await api('/foods');
  let chosen = [];  // [{food, title, grams}]
  page.innerHTML = `<div class="two"><div class="card"><h2>Meal photo (optional)</h2><input type="file" id="file" accept="image/*" aria-label="Meal photo">
      <p><label style="display:inline"><input type="radio" name="mode" value="several" checked>Several foods</label> &nbsp; <label style="display:inline"><input type="radio" name="mode" value="one">One dish</label></p>
      <div id="preview"></div><br><button class="main" id="identify" hidden>Identify food</button><div id="prediction"></div></div>
    <div class="card"><h2>Foods in this meal</h2><input list="foods" id="search" placeholder="Search rice, daal, biriyani…" aria-label="Search a food"><datalist id="foods">${foodList.map(f => `<option value="${esc(f.title)}">`).join('')}</datalist>
      <div id="chosen"></div></div></div>`;
  let photo = null;

  function showChosen() {
    const rows = chosen.map((c, i) => `<div class="row line"><span class="grow">${esc(c.title)}</span><input type="number" min="1" max="1500" value="${c.grams}" data-grams="${i}" style="width:90px;margin:0" aria-label="Grams of ${esc(c.title)}"> g<button class="plain" data-remove="${i}" aria-label="Remove ${esc(c.title)}">✕</button></div>`).join('');
    $('#chosen').innerHTML = chosen.length ? `${rows}<p class="muted">The grams are estimates. Change them to match your meal.</p><div id="totals"></div><button class="main" id="save">Save meal to diary</button>` : '<p class="muted">Choose a food, or identify a photo.</p>';
    $('#chosen').querySelectorAll('[data-remove]').forEach(b => b.onclick = () => { chosen.splice(b.dataset.remove, 1); showChosen(); });
    $('#chosen').querySelectorAll('[data-grams]').forEach(i => i.oninput = () => { chosen[i.dataset.grams].grams = Number(i.value); showTotals(); });
    if (!chosen.length) return;
    onClick('#save', async () => {
      await api('/meals', 'POST', {foods: chosen.map(({food, grams}) => ({food, grams}))});
      openPage('dashboard', 'Meal saved to your diary.');
    });
    showTotals();
  }
  function showTotals() {  // value per 100 g × grams ÷ 100
    const value = (c, key) => (foodList.find(f => f.food === c.food).per_100[key] || 0) * c.grams / 100;
    $('#totals').innerHTML = `<h2>Nutrition estimate</h2><div class="scroll"><table><tr><th>Food</th>${NUTRIENTS.map(n => `<th class="n">${n[1]} (${n[2]})</th>`).join('')}</tr>
      ${chosen.map(c => `<tr><td>${esc(c.title)}</td>${NUTRIENTS.map(n => `<td class="n">${num(value(c, n[0]), 1)}</td>`).join('')}</tr>`).join('')}
      <tr><th>Total</th>${NUTRIENTS.map(n => `<th class="n">${num(chosen.reduce((sum, c) => sum + value(c, n[0]), 0), 1)}</th>`).join('')}</tr></table></div><p class="muted">Values per 100 g are approximate and vary with the recipe.</p>`;
  }
  $('#search').onchange = event => {
    const food = foodList.find(f => f.title.toLowerCase() === event.target.value.trim().toLowerCase());
    if (!food) return;
    if (!chosen.some(c => c.food === food.food)) chosen.push({food: food.food, title: food.title, grams: food.grams});
    event.target.value = '';
    showChosen();
  };
  $('#file').onchange = event => run(null, async () => {
    if (!event.target.files[0]) return;
    photo = await shrink(event.target.files[0]);
    $('#preview').innerHTML = `<div class="photo"><img alt="Your meal" src="${URL.createObjectURL(photo)}"></div>`;
    $('#prediction').innerHTML = '';
    $('#identify').hidden = false;
  });
  onClick('#identify', async b => {
    b.textContent = 'Looking at the photo…';
    try {
      const form = new FormData();
      form.append('file', photo, 'meal.jpg');
      form.append('mode', $('[name=mode]:checked').value);
      const result = await api('/photo', 'POST', form);
      document.querySelectorAll('.photo span').forEach(s => s.remove());
      $('.photo').insertAdjacentHTML('beforeend', result.boxes.map(({title, box}) => `<span style="left:${box[0] * 100}%;top:${box[1] * 100}%;width:${(box[2] - box[0]) * 100}%;height:${(box[3] - box[1]) * 100}%"><em>${esc(title)}</em></span>`).join(''));
      $('#prediction').innerHTML = result.foods.length ? `<h2>Model prediction</h2>${[...result.foods, ...result.other].map((f, i) => `<div>${i + 1}. <b>${esc(f.title)}</b> · ${num(f.confidence * 100, 1)}%</div>`).join('')}<p class="muted">The model can be wrong. Remove a wrong food with ✕, or add a missing one.</p>`
        : '<div class="notice warn">No food was recognised. Choose the foods from the list, or try a clearer photo.</div>';
      chosen = result.foods.map(({food, title, grams}) => ({food, title, grams}));
      showChosen();
    } finally { b.textContent = 'Identify food'; }
  });
  showChosen();
}

// ---- barcode ----------------------------------------------------------------
function barcodePage() {
  page.innerHTML = `<div class="two"><div class="card"><iframe id="camera" src="/scanner/index.html" allow="camera" title="Barcode camera"></iframe></div>
    <div class="card" id="product"><form>${field('Barcode number', 'code', 'text', '', 'placeholder="e.g. 3017620422003" inputmode="numeric" maxlength="20" required')}<button class="main">Find product</button></form></div></div>`;
  onSubmit($('#product form'), data => findProduct(data.code, false));
}
// The scanner is the same small page the Streamlit app uses; it reports with Streamlit's message names.
window.addEventListener('message', event => {
  const camera = $('#camera');
  if (event.origin !== location.origin || !camera || event.source !== camera.contentWindow) return;
  if (event.data.type === 'streamlit:setFrameHeight') camera.style.height = event.data.height + 'px';
  if (event.data.type === 'streamlit:setComponentValue') run(null, () => findProduct(event.data.value.code, event.data.value.format === 'CODE_128'));
});

async function findProduct(code, anyNumber) {
  try { showProduct(await api(`/barcode/${encodeURIComponent(code.trim())}?any_number=${anyNumber}`)); }
  catch (error) {
    if (error.unusual) {
      $('#product').innerHTML = `<div class="notice warn">${esc(error.errors[0])} Some local packets use their own numbers.</div><button class="main" id="anyway">Use this number anyway</button> <button id="again">Scan again</button>`;
      onClick('#anyway', () => findProduct(code, true));
      onClick('#again', barcodePage);
    } else if (error.status === 404) labelForm({code: error.code, per_100: {}}, error.errors[0]);
    else throw error;
  }
}

function labelForm(product, message) {
  $('#product').innerHTML = `<div class="notice">${esc(message)}</div><form>${field('Product name', 'name', 'text', product.name, 'required maxlength="120"')}${field('Brand (optional)', 'brand', 'text', product.brand, 'maxlength="120"')}
    <label>Label values are<select name="unit">${options([['g', 'per 100 g'], ['ml', 'per 100 ml']], product.unit)}</select></label>
    ${LABEL.map(([key, name, unit]) => field(`${name} (${unit})`, key, 'number', product.source === 'label' ? product.per_100[key] ?? '' : '', 'min="0"')).join('')}
    <button class="main">Continue</button> <button type="button" id="again">Scan again</button></form>`;
  onSubmit($('#product form'), async data => showProduct(await api('/products', 'POST', {code: product.code, name: data.name, brand: data.brand, unit: data.unit, per_100: Object.fromEntries(LABEL.map(([key]) => [key, data[key]]))})));
  onClick('#again', barcodePage);
}

function showProduct(p) {
  if (!p.has_nutrition) return labelForm(p, `${p.name} was found, but the database has no nutrition values for it. Enter them from the label once, and they will show on every later scan.`);
  const start = Math.min(Math.max(p.serving || 100, 1), 5000);
  $('#product').innerHTML = `<h2>${esc(p.name)}</h2><p class="muted">${[p.brand, p.package, p.code && 'Barcode ' + p.code].filter(Boolean).map(esc).join(' · ')}</p>${p.image ? `<img src="${esc(p.image)}" alt="" style="max-height:150px;border-radius:9px">` : ''}
    <form>${field(`Consumed quantity (${p.unit})`, 'quantity', 'number', start, 'min="1" max="5000" required')}<label>Meal<select name="meal_type">${options(['Breakfast', 'Lunch', 'Snacks', 'Dinner'].map(m => [m, m]))}</select></label><div id="values"></div>
    ${p.expected_calories == null ? '' : `<div class="notice warn">⚠️ The calories may be wrong. This product says ${num(p.per_100.Calorie)} kcal per 100 ${p.unit}, but its protein, carbohydrates and fat add up to about ${num(p.expected_calories)} kcal. Check the label.</div>`}
    <button class="main">Add to diary</button> <button type="button" id="label">${p.source === 'label' ? 'Edit values' : 'Enter values from the label'}</button> <button type="button" id="again">Scan another</button></form>
    <p class="muted">${p.source === 'label' ? 'Values you entered from the label.' : 'Data from Open Food Facts, written by volunteers. Compare it with the label.'}</p>`;
  const quantity = $('[name=quantity]');
  const show = () => $('#values').innerHTML = `<table>${LABEL.map(([key, name, unit]) => `<tr><td>${name}</td><td class="n">${p.per_100[key] == null ? 'unavailable' : num(p.per_100[key] * quantity.value / 100, 1) + ' ' + unit}</td></tr>`).join('')}</table>`;
  quantity.oninput = show;
  show();
  onSubmit($('#product form'), async data => {
    await api('/meals/packaged', 'POST', {product: {code: p.code, name: p.name.slice(0, 120), brand: (p.brand || '').slice(0, 120), unit: p.unit, per_100: p.per_100}, quantity: data.quantity, meal_type: data.meal_type});
    openPage('dashboard', `${p.name} added to ${data.meal_type}.`);
  });
  onClick('#label', () => labelForm(p, 'Copy the values from the nutrition label. Leave a value empty if the label does not show it.'));
  onClick('#again', barcodePage);
}

// ---- foods, water, notes ------------------------------------------------------
async function foods() {
  if (!foodList.length) foodList = await api('/foods');
  page.innerHTML = `<div class="card"><p class="muted">${foodList.length} foods · approximate values per 100 g</p><input id="filter" placeholder="Search" aria-label="Search foods"><div class="scroll"><table><thead><tr><th>Food</th>${NUTRIENTS.map(n => `<th class="n">${n[1]} (${n[2]})</th>`).join('')}</tr></thead><tbody></tbody></table></div></div>`;
  const show = () => $('tbody', page).innerHTML = foodList.filter(f => f.title.toLowerCase().includes($('#filter').value.toLowerCase())).map(f => `<tr><td>${esc(f.title)}</td>${NUTRIENTS.map(n => `<td class="n">${f.per_100[n[0]] ?? '—'}</td>`).join('')}</tr>`).join('');
  $('#filter').oninput = show;
  show();
}

async function water() {
  const d = await api('/today');
  page.innerHTML = `<div class="card"><div class="big">${d.water} <small>ml today</small></div>${bar(d.water / 2000)}<form>${field('Water amount (ml)', 'ml', 'number', 250, 'min="50" max="2000" step="50" required')}<button class="main">Add water</button> ${d.water ? '<button type="button" id="reset">Reset today’s water</button>' : ''}</form></div>`;
  onSubmit($('form', page), async data => { await api('/water', 'POST', data); await water(); });
  onClick('#reset', async () => { await api('/water', 'DELETE'); await water(); });
}

async function notes() {
  const list = await api('/notes');
  page.innerHTML = `<div class="card"><form><label>New note<textarea name="note" rows="3" maxlength="2000" required></textarea></label><button class="main">Save note</button></form></div>
    <div class="card">${list.map(n => `<div class="row line"><span class="grow"><span class="muted">${esc(n.day)}</span><br>${esc(n.note)}</span><button class="plain" data-note="${n.id}" aria-label="Delete this note">🗑️</button></div>`).join('') || '<p class="muted">No notes yet.</p>'}</div>`;
  onSubmit($('form', page), async data => { await api('/notes', 'POST', data); await notes(); });
  onClick('[data-note]', async b => { await api('/notes/' + b.dataset.note, 'DELETE'); await notes(); });
}

// ---- exercise -----------------------------------------------------------------
const summaryTiles = s => `<div class="row">${tile('Sessions', s.sessions)}${tile('Minutes', s.duration_minutes)}${tile('Burned (est.)', '≈ ' + s.calories + ' kcal')}${tile('Distance', s.distance_km == null ? '—' : s.distance_km + ' km')}${tile('Steps', s.steps ?? '—')}</div>`;
const goalBar = (name, progress, text) => progress ? `<div>${name}: <b>${progress[1]}%</b> <span class="muted">${text}</span>${bar(progress[0])}</div>` : '';
const goalBars = g => g.goals ? goalBar('Today', g.daily, `${g.day_minutes} of ${g.goals.daily_duration_goal} min`) + goalBar('This week', g.weekly, `${g.week_minutes} of ${g.goals.weekly_duration_goal} min`) + goalBar('Steps today', g.steps, `${g.day_steps} of ${g.goals.daily_step_goal}`) : '<p class="muted">No goals yet. <a href="#goals">Set your goals</a></p>';

async function exercise() {
  const d = (await api('/today')).exercise;
  page.innerHTML = `<p><a class="button main" href="#add-exercise">＋ Add exercise</a> <a class="button" href="#history">History</a> <a class="button" href="#reports">Reports</a> <a class="button" href="#goals">Goals</a></p>
    <div class="grid"><div class="card"><h2>Today</h2>${summaryTiles(d.today)}</div><div class="card"><h2>This week</h2>${summaryTiles(d.week)}</div><div class="card"><h2>Goals</h2>${goalBars(d.goals)}</div></div>`;
}

async function addExercise(log = null) {
  const list = (await api('/exercise/activities')).filter(a => a.is_active || (log && a.id === log.activity_id));
  if (log && !list.some(a => a.id === log.activity_id)) list.push({id: log.activity_id, name: log.activity_name, category_name: log.category_name, icon: log.activity_icon, met_light: log.met_value, met_moderate: log.met_value, met_vigorous: log.met_value, supports_distance: 1, supports_steps: 1});
  const groups = [...new Set(list.map(a => a.category_name))];
  page.innerHTML = `<div class="card"><form><label>Activity<select name="activity_id">${groups.map(g => `<optgroup label="${esc(g)}">${options(list.filter(a => a.category_name === g).map(a => [a.id, `${a.icon} ${a.name}`]), log?.activity_id)}</optgroup>`).join('')}</select></label>
    ${field('Date', 'date', 'date', log?.date || isoDay(), `max="${isoDay()}" required`)}${field('Duration (minutes)', 'duration_minutes', 'number', log?.duration_minutes ?? 30, 'min="1" required')}${field('Body weight (kg)', 'weight_kg', 'number', log?.weight_kg ?? user.weight_kg, 'required')}
    <label>Intensity<select name="intensity">${options([['light', 'Light'], ['moderate', 'Moderate'], ['vigorous', 'Vigorous']], log?.intensity || 'moderate')}</select></label>
    <div id="distance">${field('Distance (km, optional)', 'distance_km', 'number', log?.distance_km ?? '', 'min="0"')}</div><div id="steps">${field('Steps (optional)', 'steps', 'number', log?.steps ?? '', 'min="0"')}</div>
    <p id="estimate"></p><button class="main">${log ? 'Save changes' : 'Save exercise'}</button> <a class="button" href="#history">Cancel</a></form></div>`;
  const form = $('form', page);
  const update = () => {
    const activity = list.find(a => a.id === Number(form.activity_id.value));
    for (const [id, name] of [['distance', 'distance_km'], ['steps', 'steps']]) { $('#' + id).hidden = !activity['supports_' + id]; if (!activity['supports_' + id]) form[name].value = ''; }
    const kcal = activity['met_' + form.intensity.value] * 3.5 * form.weight_kg.value / 200 * form.duration_minutes.value;
    $('#estimate').innerHTML = kcal > 0 ? `Estimated calories: <b>≈ ${num(kcal)} kcal</b>` : '';
  };
  form.oninput = update;
  update();
  onSubmit(form, async data => {
    await api('/exercise/logs' + (log ? '/' + log.id : ''), log ? 'PUT' : 'POST', {...data, activity_id: Number(data.activity_id)});
    openPage('history', 'Exercise saved.');
  });
  if (log) $('a.button', form).onclick = event => { event.preventDefault(); run(null, history_); };
}

async function history_() {
  const logs = await api('/exercise/logs');
  page.innerHTML = `<p><a class="button main" href="#add-exercise">＋ Add exercise</a></p><div class="card">${logs.map(l => `<div class="row line"><span class="grow">${esc(l.date)} · ${esc(l.activity_icon)} ${esc(l.activity_name)} · ${num(l.duration_minutes)} min · ≈ ${l.estimated_calories} kcal${l.distance_km ? ` · ${l.distance_km} km` : ''}${l.steps ? ` · ${l.steps} steps` : ''}</span><button class="plain" data-edit="${l.id}" aria-label="Edit">✏️</button><button class="plain" data-delete="${l.id}" aria-label="Delete">🗑️</button></div>`).join('') || '<p class="muted">No exercise recorded yet.</p>'}</div>`;
  onClick('[data-edit]', b => addExercise(logs.find(l => l.id === Number(b.dataset.edit))));
  onClick('[data-delete]', async b => { if (confirm('Delete this exercise record?')) { await api('/exercise/logs/' + b.dataset.delete, 'DELETE'); await history_(); } });
}

async function reports(start = daysAgo(6), end = isoDay()) {
  const r = await api(`/exercise/report?start=${start}&end=${end}`), long = r.daily.length > 31;
  page.innerHTML = `<div class="card"><form class="row">${field('From', 'start', 'date', start, 'required')}${field('To', 'end', 'date', end, 'required')}<button class="main">Show</button></form>
    <div class="tabs">${[['7 days', 6], ['30 days', 29], ['90 days', 89]].map(([name, n]) => `<button data-days="${n}">${name}</button>`).join('')}</div></div>
    <div class="card"><h2>Summary</h2>${summaryTiles(r.summary)}<p class="muted">Period before: ${r.previous.sessions} sessions, ${r.previous.duration_minutes} min, ≈ ${r.previous.calories} kcal. Most frequent: ${esc(r.summary.most_frequent_activity || '—')}</p></div>
    <div class="grid"><div class="card"><h2>Minutes per ${long ? 'week' : 'day'}</h2>${chart((long ? r.weekly.map(w => [w.week_start, w.duration_minutes]) : r.daily.map(d => [d.date, d.duration_minutes])), 'min')}</div>
    <div class="card"><h2>Minutes by category</h2>${r.categories.length ? chart(r.categories.map(c => [c.category, c.duration_minutes]), 'min') : '<p class="muted">Nothing recorded in this period.</p>'}</div></div>`;
  onSubmit($('form', page), data => reports(data.start, data.end));
  onClick('[data-days]', b => reports(daysAgo(Number(b.dataset.days)), isoDay()));
}

async function goals() {
  const g = await api('/exercise/goals');
  page.innerHTML = `<div class="card">${goalBars(g)}<form>${field('Daily exercise goal (minutes)', 'daily', 'number', g.goals?.daily_duration_goal ?? 30, 'required')}${field('Weekly exercise goal (minutes)', 'weekly', 'number', g.goals?.weekly_duration_goal ?? 150, 'required')}${field('Daily step goal (optional)', 'steps', 'number', g.goals?.daily_step_goal ?? '')}<button class="main">Save goals</button></form></div>`;
  onSubmit($('form', page), async data => { await api('/exercise/goals', 'PUT', data); await goals(); say('Goals saved.'); });
}

// ---- account and admin --------------------------------------------------------
const passwordForm = () => `<div class="card"><h2>Change password</h2><form id="password">${field('Current password', 'current', 'password', '', 'required autocomplete="current-password"')}${field('New password', 'new', 'password', '', 'required autocomplete="new-password"')}${field('Confirm new password', 'confirm', 'password', '', 'required autocomplete="new-password"')}<button class="main">Change password</button></form></div>`;
const passwordReady = () => onSubmit($('#password'), async data => { user = await api('/password', 'POST', data); $('#password').reset(); say('Password changed.'); });

async function account() {
  user = await api('/me');
  page.innerHTML = `<div class="two"><div class="card"><h2>Profile</h2><p class="muted">Username: ${esc(user.username)}</p><form id="profile">${field('Display name', 'display_name', 'text', user.display_name)}${field('Age (years)', 'age', 'number', user.age, 'required')}${field('Weight (kg)', 'weight_kg', 'number', user.weight_kg, 'required')}<label>Gender<select name="gender">${options([['male', 'Male'], ['female', 'Female']], user.gender)}</select></label><button class="main">Save</button></form></div>${passwordForm()}</div>`;
  onSubmit($('#profile'), async data => { user = await api('/profile', 'PUT', data); say('Account saved.'); });
  passwordReady();
}

async function adminHome() {
  const d = await api('/admin/overview');
  page.innerHTML = `<div class="card row">${tile('Registered users', d.stats.users)}${tile('Admins', d.stats.admins)}${tile('Exercise records', d.stats.exercise_logs)}${tile('Activities', d.activities.length)}</div>
    <div class="card"><h2>Accounts</h2><div class="scroll"><table><tr><th>Username</th><th>Name</th><th>Role</th><th>Age</th><th>Joined</th></tr>${d.users.map(u => `<tr><td>${esc(u.username)}</td><td>${esc(u.display_name)}</td><td>${u.is_admin ? 'Admin' : 'User'}</td><td>${u.age ?? '—'}</td><td>${esc(u.created_at.slice(0, 10))}</td></tr>`).join('')}</table></div></div>
    <div class="two"><div class="card"><h2>Add an admin account</h2><form id="new">${field('Username', 'username', 'text', '', 'required')}${field('Display name (optional)', 'display_name')}${field('Password', 'password', 'password', '', 'required autocomplete="new-password"')}${field('Confirm password', 'confirm', 'password', '', 'required autocomplete="new-password"')}<button class="main">Create admin</button></form></div>${passwordForm()}</div>`;
  onSubmit($('#new'), async data => { const made = await api('/admin/admins', 'POST', data); await adminHome(); say(`Admin account ${made.username} created.`); });
  passwordReady();
}

async function adminActivities(category = null, activity = null) {
  const d = await api('/admin/overview');
  const c = d.categories.find(x => x.id === category) || {is_active: 1, icon: '🏅'}, a = d.activities.find(x => x.id === activity) || {is_active: 1, icon: '🏅'};
  const check = (text, name, on) => `<label><input type="checkbox" name="${name}" ${on ? 'checked' : ''}>${text}</label>`;
  page.innerHTML = `<div class="two"><div class="card"><h2>Category</h2><label>Edit<select id="pick-category"><option value="">New category</option>${options(d.categories.map(x => [x.id, x.name]), category)}</select></label><form id="category">${field('Name', 'name', 'text', c.name, 'required')}${field('Icon', 'icon', 'text', c.icon)}${field('Description', 'description', 'text', c.description)}${check('Active', 'is_active', c.is_active)}<button class="main">Save category</button></form></div>
    <div class="card"><h2>Activity</h2><label>Edit<select id="pick-activity"><option value="">New activity</option>${options(d.activities.map(x => [x.id, `${x.category_name}: ${x.name}`]), activity)}</select></label><form id="activity">${field('Name', 'name', 'text', a.name, 'required')}<label>Category<select name="category_id">${options(d.categories.map(x => [x.id, x.name]), a.category_id)}</select></label>${field('Icon', 'icon', 'text', a.icon)}${field('Light MET', 'met_light', 'number', a.met_light, 'required')}${field('Moderate MET', 'met_moderate', 'number', a.met_moderate, 'required')}${field('Vigorous MET', 'met_vigorous', 'number', a.met_vigorous, 'required')}${field('Highest realistic speed (km/h, optional)', 'max_speed_kmh', 'number', a.max_speed_kmh ?? '')}${check('Records distance', 'supports_distance', a.supports_distance)}${check('Records steps', 'supports_steps', a.supports_steps)}${check('Active', 'is_active', a.is_active)}<button class="main">Save activity</button></form></div></div>`;
  $('#pick-category').onchange = e => run(null, () => adminActivities(Number(e.target.value) || null, activity));
  $('#pick-activity').onchange = e => run(null, () => adminActivities(category, Number(e.target.value) || null));
  onSubmit($('#category'), async data => { const r = await api('/admin/categories' + (category ? '?id=' + category : ''), 'POST', data); await adminActivities(r.id, activity); say('Category saved.'); });
  onSubmit($('#activity'), async data => { const r = await api('/admin/activities' + (activity ? '?id=' + activity : ''), 'POST', {...data, category_id: Number(data.category_id)}); await adminActivities(category, r.id); say('Activity saved.'); });
}

// ---- menu and page switching --------------------------------------------------
const PAGES = {
  'dashboard': ['▦ Dashboard', dashboard], 'diary': ['▤ Diary', () => diary()], 'add-food': ['🍎 Add food', addFood], 'barcode': ['📷 Barcode', barcodePage],
  'foods': ['♡ Food list', foods], 'water': ['💧 Water', water], 'notes': ['📝 Notes', notes], 'exercise': ['🏃 Exercise', exercise], 'history': ['🕘 Exercise history', history_],
  'reports': ['📊 Exercise reports', () => reports()], 'goals': ['🎯 Goals', goals], 'account': ['⚙️ Account', account], 'add-exercise': ['Add exercise', () => addExercise(), true],
};
const ADMIN_PAGES = {'dashboard': ['📊 Overview', adminHome], 'activities': ['🏃 Manage activities', () => adminActivities()]};

function show() {
  if (!user) return;
  const pages = user.is_admin ? ADMIN_PAGES : PAGES;
  const id = pages[location.hash.slice(1)] ? location.hash.slice(1) : 'dashboard';
  $('#menu').innerHTML = `<div class="brand">◉ meal<b>wise</b></div>${Object.entries(pages).filter(([, p]) => !p[2]).map(([key, p]) => `<a href="#${key}" class="${key === id ? 'on' : ''}">${p[0]}</a>`).join('')}<small>Signed in as ${esc(user.username)}</small><button id="logout">↪ Log out</button>`;
  $('#menu').hidden = $('#top').hidden = false;
  $('#menu').classList.remove('open');
  $('#logout').onclick = event => run(event.target, async () => { await api('/logout', 'POST'); user = null; loginPage(); });
  $('#title').textContent = pages[id][0].replace(/^\P{L}+/u, '');
  page.innerHTML = '<p class="muted">Loading…</p>';
  run(null, async () => {
    if (user.must_change_password) say('You are using the default admin password. Change it on the Overview page.', 'warn');
    await pages[id][1]();
    if (flash) say(flash);
    flash = '';
  });
}
async function start() {
  say('');
  if (!user) {
    try { user = await api('/me'); }
    catch (error) { loginPage(); if (error.status !== 401) say(error.errors, 'error'); return; }
  }
  show();
}
$('#menu-button').onclick = () => $('#menu').classList.toggle('open');
window.addEventListener('hashchange', () => { say(''); show(); });
start();
