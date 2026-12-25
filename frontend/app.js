const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
let products = {}, cells = {};

async function api(path, body) {
  const res = await fetch('api/' + path, body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Ошибка ' + res.status);
  return data;
}

function show(text, ok) {
  $('#message').textContent = text;
  $('#message').style.color = ok ? 'green' : '#c00';
}

// textContent вместо innerHTML: данные пользователя не выполняются как код
function el(tag, content) {
  const node = document.createElement(tag);
  if (content instanceof Node) node.append(content);
  else node.textContent = content ?? '—';
  return node;
}

function table(id, headers, rows) {
  const node = $('#' + id);
  node.replaceChildren();
  const head = node.insertRow();
  headers.forEach((h) => head.append(el('th', h)));
  rows.forEach((row) => {
    const tr = node.insertRow();
    row.forEach((v) => tr.append(el('td', v)));
  });
}

function options(selector, items) {
  $$(selector).forEach((select) => {
    const old = select.value;
    select.replaceChildren(...items.map(([id, label]) => new Option(label, id)));
    if (items.some(([id]) => id === old)) select.value = old;
  });
}

async function loadCatalog() {
  const [p, w, c] = await Promise.all(['products', 'warehouses', 'cells'].map((x) => api('catalog/' + x)));
  products = Object.fromEntries(p.map((x) => [x.id, `${x.name} (${x.sku})`]));
  const names = Object.fromEntries(w.map((x) => [x.id, x.name]));
  cells = Object.fromEntries(c.map((x) => [x.id, `${names[x.warehouse_id]} / ${x.code}`]));
  options('.warehouses', Object.entries(names));
  options('.products', Object.entries(products));
  options('.cells', Object.entries(cells));
}

function button(label, url) {
  const b = el('button', label);
  b.onclick = () => run(async () => { await api(url, {}); await loadStock(); });
  return b;
}

async function loadStock() {
  const [stock, reserves] = await Promise.all([api('inventory/stock'), api('inventory/reservations')]);
  table('stockTable', ['Товар', 'Ячейка', 'Свободно', 'В резерве'],
    stock.map((s) => [products[s.product_id], cells[s.cell_id], s.available, s.reserved]));
  table('reserveTable', ['Товар', 'Ячейка', 'Кол-во', 'Действие'], reserves.map((r) => {
    const actions = el('span', '');
    actions.append(button('Отгрузить', `inventory/reservations/${r.id}/ship`),
                   button('Отменить', `inventory/reservations/${r.id}/cancel`));
    return [products[r.product_id], cells[r.cell_id], r.quantity, actions];
  }));
}

function bar(value, max, cls) {
  const box = el('div', String(value));
  const line = el('div', '');
  line.className = 'bar ' + cls;
  line.style.width = (max ? 100 * value / max : 0) + '%';
  box.append(line);
  return box;
}

async function loadReports() {
  const days = $('#days').value, threshold = $('#threshold').value, horizon = $('#horizon').value;
  const [dyn, turn, def, fore] = await Promise.all([
    api(`analytics/dynamics?days=${days}`), api(`analytics/turnover?days=${days}`),
    api(`analytics/deficit?threshold=${threshold}`), api(`analytics/forecast?days=${days}&horizon=${horizon}`)]);
  const max = Math.max(0, ...dyn.flatMap((d) => [Number(d.received), Number(d.consumed)]));
  table('dynamics', ['День', 'Поступило', 'Израсходовано'],
    dyn.map((d) => [d.day, bar(d.received, max, ''), bar(d.consumed, max, 'out')]));
  table('turnover', ['Товар', 'Расход', 'Остаток', 'Коэффициент'],
    turn.map((r) => [products[r.product_id], r.consumed, r.stock, r.turnover]));
  table('deficit', ['Товар', 'Остаток'], def.map((r) => [products[r.product_id], r.stock]));
  table('forecast', ['Товар', 'Остаток', 'Ожидаемый спрос', 'Заказать'],
    fore.map((r) => [products[r.product_id], r.stock, r.demand, r.to_order]));
}

async function run(action) {
  try { show('', true); await action(); }
  catch (e) { show(e.message, false); }
}

async function openTab(id) {
  $$('section').forEach((s) => s.classList.toggle('active', s.id === id));
  $$('nav button').forEach((b) => b.classList.toggle('active', b.dataset.tab === id));
  await run(async () => {
    await loadCatalog();
    if (id === 'stock') await loadStock();
    if (id === 'reports') await loadReports();
  });
}

// Формы операций строятся одинаково
$$('#ops form').forEach((form) => {
  const transfer = form.dataset.url.endsWith('transfers');
  const cellSelect = (name, title) => `<label>${title} <select name="${name}" class="cells" required></select></label>`;
  form.innerHTML = `<b>${form.dataset.title}</b><br><select name="product_id" class="products" required></select>`
    + (transfer ? cellSelect('from_cell_id', 'Из') + cellSelect('to_cell_id', 'В') : cellSelect('cell_id', 'Ячейка'))
    + '<input name="quantity" type="number" min="1" placeholder="Кол-во" required><button>Выполнить</button>';
});

$$('form').forEach((form) => form.onsubmit = (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(form));
  if (body.quantity) body.quantity = Number(body.quantity);
  run(async () => {
    await api(form.dataset.url, body);
    form.reset();
    await loadCatalog();
    show('Готово', true);
  });
});

$$('section').forEach((s) => {
  const b = el('button', s.dataset.title);
  b.dataset.tab = s.id;
  b.onclick = () => openTab(s.id);
  $('nav').append(b);
});
$('#refresh').onclick = () => run(loadReports);
openTab('refs');
