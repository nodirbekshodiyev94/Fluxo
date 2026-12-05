/* Fluxo operator oynasi — API bilan ishlaydigan sodda interfeys.
   Barcha ma'lumot serverdan olinadi, brauzerda hech narsa saqlanmaydi
   (tokendan tashqari: u sessionStorage'da, tab yopilsa o'chadi). */

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = 'fluxo_token';
let token = null;
let me = null;
let tanks = [];

/* ---------- yordamchi funksiyalar ---------- */

function toast(text, kind = '') {
  const box = $('toasts');
  const el = document.createElement('div');
  el.className = 'toastmsg ' + kind;
  el.textContent = text;
  box.appendChild(el);
  // Ko'p xabar ekranni to'sib qo'ymasin: eng eskilari olib tashlanadi
  while (box.children.length > 4) box.firstChild.remove();
  setTimeout(() => el.remove(), 5000);
}

function fmt(n, digits = 3) {
  if (n === null || n === undefined || n === '') return '—';
  return Number(n).toLocaleString('ru-RU', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  });
}

function fmtDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric',
                                     hour: '2-digit', minute: '2-digit' });
}

// Hujjat qatorida ko'rsatiladigan nom: yo'nalish + operatsiya
const OPERATION_LABELS = {
  'receipt:auto': 'Kirim · Avtotransport',
  'receipt:wagon': 'Kirim · Vagon',
  'receipt:unit': 'Kirim · Zavoddan',
  'inventory:surplus': 'Kirim · Ortiqcha',
  'shipment:auto': 'Chiqim · Avtotransport',
  'shipment:wagon': 'Chiqim · Vagon',
  'shipment:unit': 'Chiqim · Zavodga',
  'inventory:shortage': 'Chiqim · Kamomad',
  'transfer:transfer': "Ko'chirish",
  'blending:blending': 'Kompaundlash',
};

function operationLabel(doc) {
  return OPERATION_LABELS[`${doc.doc_type}:${doc.operation}`] || doc.doc_type;
}
const STATUSES = { draft: 'Qoralama', pending_approval: 'Tasdiq kutmoqda',
                   posted: 'Provodka qilingan', cancelled: 'Bekor qilingan' };

/** API ga so'rov. Xato bo'lsa, serverning o'z xabarini ko'rsatadi. */
async function api(path, options = {}) {
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (token) headers['Authorization'] = 'Bearer ' + token;

  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch (networkError) {
    throw new Error('Serverga ulanib bo\'lmadi. Server ishlayaptimi?');
  }

  if (response.status === 401 && token) {       // token eskirgan yoki bekor qilingan
    logout();
    throw new Error('Sessiya tugadi, qaytadan kiring');
  }

  const text = await response.text();
  const body = text ? JSON.parse(text) : null;

  if (!response.ok) {
    const detail = body && body.detail;
    // FastAPI validatsiya xatosi ro'yxat ko'rinishida keladi
    const message = Array.isArray(detail)
      ? detail.map(d => `${d.loc?.slice(-1)[0] ?? ''}: ${d.msg}`).join('; ')
      : (detail || `Xato ${response.status}`);
    const error = new Error(message);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  // 202 ham muvaffaqiyatli javob: tafovut tasdiq kutmoqda
  return { status: response.status, data: body };
}

/* ---------- kirish va chiqish ---------- */

async function doLogin() {
  const login = $('login').value.trim();
  const password = $('password').value;
  $('authError').textContent = '';
  if (!login || !password) { $('authError').textContent = 'Login va parolni kiriting'; return; }

  try {
    const { data } = await api('/auth/login', {
      method: 'POST', body: JSON.stringify({ login, password }),
    });
    token = data.access_token;
    sessionStorage.setItem(TOKEN_KEY, token);
    me = data.user;
    await enterApp();
  } catch (error) {
    $('authError').textContent = error.message;
  }
}

function logout() {
  token = null; me = null;
  sessionStorage.removeItem(TOKEN_KEY);
  $('shell').style.display = 'none';
  $('authOverlay').style.display = 'flex';
  $('password').value = '';
}

async function enterApp() {
  $('authOverlay').style.display = 'none';
  $('shell').style.display = 'grid';
  $('userBadge').textContent = `${me.full_name} · ${me.role}`;
  await Promise.all([loadShift(), loadTanks(), loadShifts()]);
  await loadFormData();
  await loadDocuments();
  setupRefsTab();
}

/* ---------- smena ---------- */

/** Smena yopiq bo'lsa, hujjat kiritishni bloklaymiz va ogohlantiramiz. */
function setShiftOpen(isOpen) {
  $('noShiftWarn').style.display = isOpen ? 'none' : 'block';
  $('docSubmitBtn').disabled = !isOpen;
}

async function loadShift() {
  try {
    const { data } = await api('/shifts/current');
    $('shiftDot').className = 'dot open';
    $('shiftLabel').textContent = `Smena №${data.shift_id} ochiq`;
    $('shiftInfo').innerHTML = `
      <div class="fieldgrid">
        <div><div class="muted">Smena raqami</div><div class="num" style="text-align:left;font-size:18px;">№${data.shift_id}</div></div>
        <div><div class="muted">Ochilgan vaqti</div><div>${fmtDateTime(data.opened_at)}</div></div>
        <div><div class="muted">Ochgan xodim</div><div>${data.opened_by}</div></div>
        <div><div class="muted">Hujjatlar</div><div>${data.documents_total} ta, tugallanmagan: ${data.documents_unfinished}</div></div>
      </div>`;
    $('openShiftBtn').disabled = true;
    $('closeShiftBtn').disabled = false;
    setShiftOpen(true);
    return data;
  } catch (error) {
    if (error.status === 404) {
      $('shiftDot').className = 'dot closed';
      $('shiftLabel').textContent = 'Ochiq smena yo\'q';
      $('shiftInfo').innerHTML = '<span class="muted">Ochiq smena yo\'q. Ish boshlash uchun smenani oching.</span>';
      $('openShiftBtn').disabled = false;
      $('closeShiftBtn').disabled = true;
      setShiftOpen(false);
      return null;
    }
    toast(error.message, 'danger');
    return null;
  }
}

async function loadShifts() {
  try {
    const { data } = await api('/shifts?limit=10');
    $('shiftsBody').innerHTML = data.length ? data.map(s => `
      <tr>
        <td class="num">${s.shift_id}</td>
        <td>${s.status === 'open' ? 'Ochiq' : 'Yopilgan'}</td>
        <td>${fmtDateTime(s.opened_at)}</td>
        <td>${s.opened_by}</td>
        <td>${fmtDateTime(s.closed_at)}</td>
        <td class="num">${s.documents_total}</td>
      </tr>`).join('')
      : '<tr class="emptyrow"><td colspan="6">Smenalar yo\'q</td></tr>';
  } catch (error) { toast(error.message, 'danger'); }
}

async function openShift() {
  try {
    const { data } = await api('/shifts/open', { method: 'POST', body: JSON.stringify({}) });
    toast(`Smena №${data.shift_id} ochildi`, 'success');
    await Promise.all([loadShift(), loadShifts()]);
  } catch (error) { toast(error.message, 'danger'); }
}

async function closeShift() {
  if (!confirm('Smenani yopmoqchimisiz?')) return;
  try {
    const { data } = await api('/shifts/close', { method: 'POST', body: JSON.stringify({}) });
    toast(`Smena №${data.shift_id} yopildi`, 'success');
    await Promise.all([loadShift(), loadShifts()]);
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- rezervuarlar ---------- */

async function loadTanks() {
  try {
    const { data } = await api('/tanks');
    tanks = data;
    $('tanksBody').innerHTML = data.length ? data.map(t => `
      <tr>
        <td>${t.code}</td>
        <td>${t.product || '—'}</td>
        <td class="num">${fmt(t.capacity_l, 0)}</td>
        <td class="num">${fmt(t.balance_kg)}</td>
      </tr>`).join('')
      : '<tr class="emptyrow"><td colspan="4">Rezervuarlar yo\'q</td></tr>';

    // Forma ochiq bo'lsa, rezervuar ro'yxati yangilansin
    if (formSpec && $('docFormBody').innerHTML) renderDocForm();
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- hujjatlar: forma spetsifikatsiyadan quriladi ---------- */

let formSpec = null;          // serverdan kelgan operatsiya ta'riflari
let products = [];
let counterparties = [];
let lookups = {};             // {kind: [value, ...]}
let lossNorms = {};           // {product_id: percent}

async function loadFormData() {
  try {
    const [spec, prod, cps, lk, norms] = await Promise.all([
      api('/documents/form-spec'), api('/refs/products'), api('/refs/counterparties'),
      api('/refs/lookups'), api('/refs/loss-norms'),
    ]);
    formSpec = spec.data;
    products = prod.data;
    counterparties = cps.data;
    lookups = {};
    lk.data.forEach(i => { (lookups[i.kind] = lookups[i.kind] || []).push(i.value); });
    lossNorms = {};
    norms.data.forEach(n => { lossNorms[n.product_id] = Number(n.percent); });

    const groups = { kirim: [], chiqim: [] };
    formSpec.operations.forEach(o => {
      groups[o.direction === 1 ? 'kirim' : 'chiqim'].push(
        `<option value="${o.key}">${o.label.replace(/^(Kirim|Chiqim) — /, '')}</option>`);
    });
    $('docOperation').innerHTML =
      `<optgroup label="Kirim">${groups.kirim.join('')}</optgroup>` +
      `<optgroup label="Chiqim">${groups.chiqim.join('')}</optgroup>`;
    renderDocForm();
  } catch (error) { toast(error.message, 'danger'); }
}

/** Forma allaqachon chizilgan bo'lsa, yangi spravochnik qiymatlari bilan yangilaymiz. */
function refreshDocForm() {
  if (formSpec && $('docFormBody') && $('docFormBody').innerHTML) renderDocForm();
}

function currentOperation() {
  return formSpec && formSpec.operations.find(o => o.key === $('docOperation').value);
}

/** Bitta maydonni chizadi. Maydon turi spetsifikatsiyada belgilangan. */
function renderField(f) {
  const id = 'f_' + f.key;
  const req = f.required ? ' <span class="req">*</span>' : '';
  const today = new Date().toISOString().slice(0, 10);
  let control;

  if (f.type === 'textarea') {
    control = `<textarea id="${id}" rows="2"></textarea>`;
  } else if (f.type === 'select') {
    control = `<select id="${id}">` + f.options.map(o =>
      `<option value="${o.value}" ${o.value === f.default ? 'selected' : ''}>${o.label}</option>`
    ).join('') + '</select>';
  } else if (f.type === 'tank') {
    control = `<select id="${id}">` + tanks.filter(t => t.status === 'active').map(t =>
      `<option value="${t.id}">${t.code}${t.product ? ' · ' + t.product : ''}</option>`
    ).join('') + '</select>';
  } else if (f.type === 'product') {
    control = `<select id="${id}"><option value="">— rezervuar mahsuloti —</option>` +
      products.map(p => `<option value="${p.id}">${p.name}</option>`).join('') + '</select>';
  } else if (f.type === 'counterparty') {
    control = `<select id="${id}"><option value="">— tanlang —</option>` +
      counterparties.map(x => `<option value="${x.id}">${x.name}</option>`).join('') + '</select>';
  } else if (f.type === 'lookup') {
    // Ro'yxatdan tanlash yoki qo'lda yozish (datalist)
    const items = lookups[f.ref] || [];
    control = `<input type="text" id="${id}" list="dl_${f.ref}" autocomplete="off">` +
      `<datalist id="dl_${f.ref}">${items.map(v => `<option value="${v}">`).join('')}</datalist>`;
  } else if (f.type === 'date') {
    control = `<input type="date" id="${id}" value="${f.default === 'today' ? today : ''}">`;
  } else if (f.type === 'number') {
    control = `<input type="number" id="${id}" step="${f.step || '0.001'}">`;
  } else {
    control = `<input type="text" id="${id}">`;
  }
  return `<div class="field"><label>${f.label}${req}</label>${control}</div>`;
}

function renderDocForm() {
  const op = currentOperation();
  if (!op) return;
  $('docFormSub').textContent = op.label;
  $('docFormBody').innerHTML = op.groups.map(g => `
    <div class="formsection" data-variant="${g.variant || ''}">
      <div class="fstitle ${g.variant === 'doc' ? 'fstitle-doc' : (g.variant === 'fact' ? 'fstitle-fact' : '')}">${g.title}</div>
      <div class="fieldgrid">${g.fields.map(renderField).join('')}</div>
    </div>`).join('');

  bindQuantityLinks('doc');
  bindQuantityLinks('fact');
  bindCargoStatus();

  // Nakladnoy va fakt solishtiriladigan turlarda yakuniy hisob ko'rsatiladi
  const comparing = op.compare === 'doc_fact';
  $('docCalcBox').style.display = comparing ? '' : 'none';
  if (comparing) {
    ['doc_mass_kg', 'fact_mass_kg', 'tank_id', 'product_id'].forEach(key => {
      const el = $('f_' + key);
      if (el) el.addEventListener('input', recalcPreview);
      if (el) el.addEventListener('change', recalcPreview);
    });
    recalcPreview();
  }
}

/* ---------- kg ↔ litr ↔ zichlik bog'lanishi ----------
   Uchta maydondan ikkitasi to'ldirilsa uchinchisi avtomatik hisoblanadi.
   Qaysi biri hisoblanishi operator oxirgi qaysi maydonni o'zgartirganiga
   bog'liq: zichlik odatda barqaror qiymat, shuning uchun kg kiritilsa litr,
   litr kiritilsa kg qayta hisoblanadi. Hisoblangan maydon "auto" belgisini
   oladi — operator qaysi son qo'lda, qaysi biri hisoblanganini ko'radi. */

const LINK_ROUND = { mass: 3, volume: 3, density: 4 };

function linkIds(prefix) {
  return { mass: `f_${prefix}_mass_kg`, volume: `f_${prefix}_volume_l`,
           density: `f_${prefix}_density` };
}

function readNum(id) {
  const el = $(id);
  if (!el || el.value.trim() === '') return null;
  const n = Number(el.value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function writeDerived(id, value, kind) {
  const el = $(id);
  if (!el) return;
  el.value = value === null ? '' : Number(value.toFixed(LINK_ROUND[kind]));
  el.classList.add('auto');
  el.title = 'Avtomatik hisoblandi';
}

/** Bitta to'plam (nakladnoy yoki fakt) ichidagi uch maydonni bog'laydi. */
function bindQuantityLinks(prefix) {
  const ids = linkIds(prefix);
  const present = Object.values(ids).filter(id => $(id));
  if (present.length < 2) return;

  const recalc = (edited) => {
    const mass = readNum(ids.mass);
    const volume = readNum(ids.volume);
    const density = readNum(ids.density);

    if (edited === 'mass') {
      if (density) writeDerived(ids.volume, mass === null ? null : mass / density, 'volume');
      else if (volume && mass) writeDerived(ids.density, mass / volume, 'density');
    } else if (edited === 'volume') {
      if (density) writeDerived(ids.mass, volume === null ? null : volume * density, 'mass');
      else if (mass && volume) writeDerived(ids.density, mass / volume, 'density');
    } else if (edited === 'density') {
      if (mass) writeDerived(ids.volume, density === null ? null : mass / density, 'volume');
      else if (volume) writeDerived(ids.mass, density === null ? null : volume * density, 'mass');
    }
    recalcPreview();
  };

  Object.entries(ids).forEach(([kind, id]) => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('input', () => {
      // Qo'lda kiritilgan maydon "hisoblangan" belgisini yo'qotadi
      el.classList.remove('auto');
      el.title = '';
      recalc(kind);
    });
  });
}

/** Yuk holati "yo'lda" bo'lsa fakt bo'limi yashiriladi. */
function bindCargoStatus() {
  const el = $('f_cargo_status');
  if (!el) return;
  const apply = () => {
    const onRoad = el.value === 'on_road';
    document.querySelectorAll('#docFormBody .formsection[data-variant="fact"]')
      .forEach(section => { section.style.display = onRoad ? 'none' : ''; });
    const hint = $('cargoHint');
    if (hint) {
      hint.style.display = onRoad ? 'block' : 'none';
      hint.textContent = onRoad
        ? "Yuk yo'lda: hujjat qoralama sifatida saqlanadi. Mahsulot yetib kelgach, "
          + "hujjatlar ro'yxatidan \"Tahrirlash\" orqali fakt ko'rsatkichlarini kiriting."
        : '';
    }
    if ($('docCalcBox')) $('docCalcBox').style.display =
      (onRoad || (currentOperation() || {}).compare !== 'doc_fact') ? 'none' : '';
  };
  el.addEventListener('change', apply);
  apply();
}

/** Serverdagi qoida bilan bir xil hisob — operator natijani saqlashdan oldin ko'radi. */
function recalcPreview() {
  const op = currentOperation();
  if (!op || op.compare !== 'doc_fact') return;
  const val = key => { const el = $('f_' + key); return el && el.value !== '' ? Number(el.value) : null; };
  const docKg = val('doc_mass_kg'), factKg = val('fact_mass_kg');

  let norm = 0;
  if (op.operation === 'wagon') {
    norm = Number(formSpec.vagon_norm_pct);
  } else {
    const productId = val('product_id') ||
      (tanks.find(t => String(t.id) === $('f_tank_id')?.value) || {}).product_id;
    norm = lossNorms[productId] || 0;
  }
  const set = (id, v, digits = 3) => { $(id).textContent = v === null ? '—' : fmt(v, digits); };

  if (docKg === null || factKg === null) {
    ['calcDiff', 'calcTolerance', 'calcExcess', 'calcAccepted'].forEach(id => set(id, null));
    set('calcNorm', norm);
    return;
  }
  const diff = factKg - docKg;
  const tolerance = docKg * norm / 100;
  const within = Math.abs(diff) <= tolerance;
  const excess = within ? 0 : diff - (diff > 0 ? tolerance : -tolerance);
  set('calcDiff', diff); set('calcNorm', norm); set('calcTolerance', tolerance);
  set('calcExcess', excess); set('calcAccepted', within ? docKg : factKg);
  $('calcExcess').style.color = excess === 0 ? '' : 'var(--danger)';
}

/* ---------- hujjat yaratish va tahrirlash ---------- */

//: Tahrirlanayotgan hujjat (null bo'lsa — yangi hujjat yaratilmoqda)
let editingDoc = null;

const NUMERIC_KEYS = new Set(['tank_id', 'product_id', 'counterparty_id', 'fill_height_mm']);

/** Formadagi qiymatlarni yig'adi. */
function collectForm(op) {
  const body = {};
  op.groups.forEach(g => g.fields.forEach(f => {
    const el = $('f_' + f.key);
    if (!el) return;
    const raw = el.value.trim();
    if (raw === '') return;
    body[f.key] = (f.type === 'number' || NUMERIC_KEYS.has(f.key)) ? Number(raw) : raw;
  }));
  return body;
}

/** Forma sarlavhasi va tugmasini rejimga moslashtiradi. */
function setFormMode() {
  const editing = editingDoc !== null;
  const btn = $('docSubmitBtn');
  if (btn) btn.textContent = editing ? "O'zgarishlarni saqlash" : 'Hujjatni saqlash';
  const cancelBtn = $('docEditCancel');
  if (cancelBtn) cancelBtn.style.display = editing ? '' : 'none';
  const banner = $('docEditBanner');
  if (banner) {
    // .warnbar uslubida display:none turibdi, shuning uchun aniq qiymat beramiz
    banner.style.display = editing ? 'block' : 'none';
    if (editing) banner.textContent = `${editingDoc.number} hujjati tahrirlanmoqda`;
  }
  const sel = $('docOperation');
  if (sel) sel.disabled = editing;      // operatsiya hujjat raqamiga kirgan, o'zgarmaydi
}

/** Tahrirlashdan chiqib, bo'sh formaga qaytadi. */
function cancelEdit() {
  editingDoc = null;
  renderDocForm();
  setFormMode();
}

/** Qoralama hujjatni formaga yuklab, tahrirlash rejimiga o'tadi. */
async function editDocument(id) {
  try {
    const { data } = await api(`/documents/${id}`);
    if (!data.editable) {
      toast('Bu hujjat tahrirlanmaydi (provodka qilingan yoki smenasi yopilgan)', 'danger');
      return;
    }
    showPage('hujjat');
    $('docOperation').value = data.operation_key;
    editingDoc = data;
    renderDocForm();

    // Qiymatlarni formaga joylaymiz. Kalitlar form-spec bilan bir xil,
    // shuning uchun yangi maydon qo'shilganda bu yer o'zgarmaydi.
    Object.entries(data.fields).forEach(([key, value]) => {
      const el = $('f_' + key);
      if (el && value !== null && value !== undefined) el.value = value;
    });
    bindCargoStatus();
    recalcPreview();
    setFormMode();
    toast(`${data.number} tahrirlash uchun ochildi`);
  } catch (error) { toast(error.message, 'danger'); }
}

async function submitDocument() {
  const op = currentOperation();
  if (!op) { toast('Operatsiyani tanlang', 'danger'); return; }
  const body = collectForm(op);

  try {
    if (editingDoc) {
      const id = editingDoc.document_id;
      const { data } = await api(`/documents/${id}`, {
        method: 'PATCH', body: JSON.stringify(body),
      });
      toast(`${data.number} yangilandi`, 'success');
      editingDoc = null;
      showLastDocument(data);
      renderDocForm();
      setFormMode();
    } else {
      body.operation = op.key;
      const { data } = await api('/documents', { method: 'POST', body: JSON.stringify(body) });
      toast(`${data.number} qoralama sifatida saqlandi`, 'success');
      showLastDocument(data);
      renderDocForm();                            // formani tozalaymiz
    }
    await Promise.all([loadDocuments(), loadShift()]);
  } catch (error) { toast(error.message, 'danger'); }
}

// Eski nom bilan chaqiriladigan joylar ishlashda davom etsin
async function createDocument() { return submitDocument(); }

function showLastDocument(doc) {
  const line = doc.lines[0] || {};
  const row = (label, value) => value === null || value === undefined ? '' :
    `<div><div class="muted">${label}</div><div class="num" style="text-align:left;">${fmt(value)}</div></div>`;
  $('lastDocCard').style.display = '';
  $('lastDocBody').innerHTML = `
    <div class="fieldgrid" style="margin-bottom:14px;">
      <div><div class="muted">Raqam</div><div>${doc.number}</div></div>
      <div><div class="muted">Holat</div><div><span class="status-chip ${doc.status}">${STATUSES[doc.status] || doc.status}</span></div></div>
      ${row('Nakladnoy bo\'yicha, kg', line.doc_mass_kg)}
      ${row('Fakt bo\'yicha, kg', line.fact_mass_kg)}
      ${row('Farq, kg', line.diff_kg)}
      ${row('Chegara, kg', line.tolerance_kg)}
      ${row('Kamomad / ortiqcha, kg', line.shortage_surplus_kg)}
      ${row('Qabul qilindi, kg', line.accepted_kg)}
      ${row('Hajm, litr', line.volume_l)}
    </div>
    <button class="btn primary" onclick="postDocument(${doc.document_id})">Provodka qilish</button>`;
}

async function postDocument(id) {
  try {
    const { status, data } = await api(`/documents/${id}/post`, { method: 'POST' });
    if (status === 202) {
      // Tizim operatsiyani shubhali deb topdi — sabablarni ko'rsatamiz
      const reasons = (data.reasons || []).join('; ');
      toast(`${data.number}: administrator tasdig'i kerak. ${reasons}`, 'danger');
    } else {
      toast(`${data.number} provodka qilindi`, 'success');
      $('lastDocCard').style.display = 'none';
    }
    // Me'yordan oshgan farq hujjatni to'xtatmaydi, lekin dalolatnoma talab qiladi
    (data.warnings || []).forEach(text => toast(text, 'warn'));
    await Promise.all([loadDocuments(), loadTanks(), loadShift()]);
  } catch (error) { toast(error.message, 'danger'); }
}

async function cancelDocument(id, number) {
  const reason = prompt(`${number} hujjatini bekor qilish sababi (kamida 5 belgi):`);
  if (reason === null) return;
  if (reason.trim().length < 5) { toast('Sabab juda qisqa', 'danger'); return; }
  try {
    await api(`/documents/${id}/cancel`, { method: 'POST', body: JSON.stringify({ reason }) });
    toast(`${number} bekor qilindi`, 'success');
    await Promise.all([loadDocuments(), loadShift()]);
  } catch (error) { toast(error.message, 'danger'); }
}

async function loadDocuments() {
  const params = new URLSearchParams();
  if ($('filterStatus').value) params.set('status', $('filterStatus').value);
  if ($('filterOperation').value) params.set('operation', $('filterOperation').value);
  try {
    const { data } = await api('/documents' + (params.toString() ? `?${params}` : ''));
    $('docsBody').innerHTML = data.length ? data.map(d => {
      let actions = '<span class="muted">—</span>';
      if (d.status === 'draft') {
        actions = `<button class="btn sm primary" onclick="postDocument(${d.document_id})">Provodka</button>
           <button class="btn sm" onclick="editDocument(${d.document_id})">Tahrirlash</button>
           <button class="btn sm danger" onclick="cancelDocument(${d.document_id}, '${d.number}')">Bekor</button>`;
      } else if (d.status === 'pending_approval') {
        actions = `<button class="btn sm" onclick="editDocument(${d.document_id})">Tahrirlash</button>`;
      }
      return `<tr>
        <td class="num">${d.document_id}</td>
        <td>${d.number}</td>
        <td>${operationLabel(d)}</td>
        <td>${d.doc_date}</td>
        <td><span class="status-chip ${d.status}">${STATUSES[d.status] || d.status}</span></td>
        <td class="num">${fmt(d.total_mass_kg)}</td>
        <td style="display:flex;gap:6px;">${actions}</td>
      </tr>`;
    }).join('')
      : '<tr class="emptyrow"><td colspan="7">Hujjatlar yo\'q</td></tr>';
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- spravochniklar (faqat administrator) ---------- */

const CP_KINDS = { supplier: 'Yetkazib beruvchi', customer: 'Xaridor',
                   carrier: 'Tashuvchi', mixed: 'Aralash' };
const TANK_STATUSES = { active: 'Faol', maintenance: "Ta'mirda",
                        decommissioned: 'Hisobdan chiqarilgan' };

/** Administrator uchun spravochnik bo'limini ochadi. */
function setupRefsTab() {
  const isAdmin = me && me.role === 'admin';
  $('tabRefs').style.display = isAdmin ? '' : 'none';
  if (isAdmin) loadRefs();
}

const LOOKUP_LABELS = { auto: 'Avtomobil', trailer: 'Pritsep', driver: 'Haydovchi',
                        place: "Yo'nalish / joy", region: 'Viloyat', installation: 'Qurilma' };

async function loadRefs() {
  await Promise.all([loadProducts(), loadRefTanks(), loadCounterparties(),
                     loadNorms(), loadLookups()]);
}

async function loadNorms() {
  try {
    const { data } = await api('/refs/loss-norms');
    lossNorms = {};
    data.forEach(n => { lossNorms[n.product_id] = Number(n.percent); });
    $('normsBody').innerHTML = data.length ? data.map(n =>
      `<tr><td>${n.product}</td><td class="num">${fmt(n.percent)}</td></tr>`).join('')
      : '<tr class="emptyrow"><td colspan="2">Me\'yor belgilanmagan — farq 0% deb hisoblanadi</td></tr>';
    $('normProduct').innerHTML = products
      .map(p => `<option value="${p.id}">${p.name}</option>`).join('');
    refreshDocForm();
  } catch (error) { toast(error.message, 'danger'); }
}

async function setNorm() {
  const productId = Number($('normProduct').value);
  const percent = $('normPercent').value;
  if (!productId || percent === '') { toast("Mahsulot va me'yorni kiriting", 'danger'); return; }
  try {
    await api('/refs/loss-norms', { method: 'PUT',
      body: JSON.stringify({ product_id: productId, percent: Number(percent) }) });
    toast("Me'yor saqlandi", 'success');
    $('normPercent').value = '';
    await loadNorms();
  } catch (error) { toast(error.message, 'danger'); }
}

async function loadLookups() {
  try {
    const { data } = await api('/refs/lookups');
    lookups = {};
    data.forEach(i => { (lookups[i.kind] = lookups[i.kind] || []).push(i.value); });
    $('lookupsBody').innerHTML = data.length ? data.map(i => `
      <tr><td>${LOOKUP_LABELS[i.kind] || i.kind}</td><td>${i.value}</td>
      <td style="width:1%;"><button class="btn sm danger" onclick="removeLookup(${i.id}, '${i.value.replace(/'/g, "\\'")}')">Olib tashlash</button></td></tr>`).join('')
      : '<tr class="emptyrow"><td colspan="3">Ro\'yxat bo\'sh</td></tr>';
    refreshDocForm();
  } catch (error) { toast(error.message, 'danger'); }
}

async function addLookup() {
  const value = $('lookupValue').value.trim();
  if (!value) { toast('Qiymatni kiriting', 'danger'); return; }
  try {
    await api('/refs/lookups', { method: 'POST',
      body: JSON.stringify({ kind: $('lookupKind').value, value }) });
    toast("Qo'shildi", 'success');
    $('lookupValue').value = '';
    await loadLookups();
  } catch (error) { toast(error.message, 'danger'); }
}

async function removeLookup(id, value) {
  if (!confirm(`"${value}" ro'yxatdan olib tashlansinmi?`)) return;
  try {
    await api(`/refs/lookups/${id}`, { method: 'DELETE' });
    toast('Olib tashlandi', 'success');
    await loadLookups();
  } catch (error) { toast(error.message, 'danger'); }
}

async function loadProducts() {
  try {
    const { data } = await api('/refs/products');
    $('productsBody').innerHTML = data.length ? data.map(p => `
      <tr><td class="num">${p.id}</td><td>${p.code_1c}</td><td>${p.name}</td>
      <td class="num">${fmt(p.density)}</td></tr>`).join('')
      : '<tr class="emptyrow"><td colspan="4">Mahsulotlar yo\'q</td></tr>';

    const options = '<option value="">— biriktirilmagan —</option>' +
      data.map(p => `<option value="${p.id}">${p.name}</option>`).join('');
    $('tankProduct').innerHTML = options;
  } catch (error) { toast(error.message, 'danger'); }
}

async function addProduct() {
  const body = {
    code_1c: $('prodCode').value.trim(),
    name: $('prodName').value.trim(),
    density: Number($('prodDensity').value),
  };
  if (!body.code_1c || !body.name || !body.density) {
    toast("Barcha majburiy maydonlarni to'ldiring", 'danger'); return;
  }
  try {
    await api('/refs/products', { method: 'POST', body: JSON.stringify(body) });
    toast(`${body.name} qo'shildi`, 'success');
    $('prodCode').value = ''; $('prodName').value = ''; $('prodDensity').value = '';
    await loadProducts();
    await loadNorms();
  } catch (error) { toast(error.message, 'danger'); }
}

async function loadRefTanks() {
  try {
    const { data } = await api('/refs/tanks');
    $('refTanksBody').innerHTML = data.length ? data.map(t => {
      const calib = t.calibration_rows
        ? `${t.calibration_rows} qator · ${t.calibration_valid_from}`
        : '<span style="color:var(--danger);">yo\'q</span>';
      return `<tr><td class="num">${t.id}</td><td>${t.code}</td>
        <td>${t.product || '—'}</td><td class="num">${fmt(t.capacity_l, 0)}</td>
        <td>${TANK_STATUSES[t.status] || t.status}</td><td>${calib}</td></tr>`;
    }).join('')
      : '<tr class="emptyrow"><td colspan="6">Rezervuarlar yo\'q</td></tr>';

    $('calibTank').innerHTML = data
      .map(t => `<option value="${t.id}">${t.code}</option>`).join('');
  } catch (error) { toast(error.message, 'danger'); }
}

async function addTank() {
  const body = {
    code: $('tankCode').value.trim(),
    capacity_l: Number($('tankCapacity').value),
    product_id: $('tankProduct').value ? Number($('tankProduct').value) : null,
  };
  if (!body.code || !body.capacity_l) {
    toast("Raqam va sig'imni kiriting", 'danger'); return;
  }
  try {
    await api('/refs/tanks', { method: 'POST', body: JSON.stringify(body) });
    toast(`${body.code} qo'shildi`, 'success');
    $('tankCode').value = ''; $('tankCapacity').value = '';
    await Promise.all([loadRefTanks(), loadTanks()]);
  } catch (error) { toast(error.message, 'danger'); }
}

async function loadCounterparties() {
  try {
    const { data } = await api('/refs/counterparties');
    $('cpBody').innerHTML = data.length ? data.map(c => `
      <tr><td class="num">${c.id}</td><td>${c.code_1c}</td><td>${c.name}</td>
      <td>${c.inn || '—'}</td><td>${CP_KINDS[c.kind] || c.kind}</td></tr>`).join('')
      : '<tr class="emptyrow"><td colspan="5">Kontragentlar yo\'q</td></tr>';
  } catch (error) { toast(error.message, 'danger'); }
}

async function addCounterparty() {
  const inn = $('cpInn').value.trim();
  const body = {
    code_1c: $('cpCode').value.trim(),
    name: $('cpName').value.trim(),
    inn: inn || null,
    kind: $('cpKind').value,
  };
  if (!body.code_1c || !body.name) { toast('Kod va nomni kiriting', 'danger'); return; }
  if (inn && !/^[0-9]{9}$/.test(inn)) { toast('STIR 9 ta raqamdan iborat', 'danger'); return; }
  try {
    await api('/refs/counterparties', { method: 'POST', body: JSON.stringify(body) });
    toast(`${body.name} qo'shildi`, 'success');
    $('cpCode').value = ''; $('cpName').value = ''; $('cpInn').value = '';
    await loadCounterparties();
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- kalibrovka ---------- */

function downloadTemplate() {
  // Dala uchun shablon: sath va hajm ustunlari, namuna qatorlari bilan
  const csv = 'level_mm;volume_l\n0;0\n100;950\n200;1980\n';
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url; link.download = 'kalibrovka_shablon.csv';
  link.click();
  URL.revokeObjectURL(url);
}

async function uploadCalibration() {
  const tankId = $('calibTank').value;
  const validFrom = $('calibDate').value;
  const file = $('calibFile').files[0];
  if (!tankId) { toast('Rezervuarni tanlang', 'danger'); return; }
  if (!validFrom) { toast('Amal qilish sanasini kiriting', 'danger'); return; }
  if (!file) { toast('CSV faylni tanlang', 'danger'); return; }

  const form = new FormData();
  form.append('valid_from', validFrom);
  form.append('file', file);
  try {
    // FormData yuborilganda Content-Type ni brauzer o'zi qo'yadi
    const response = await fetch(`/refs/tanks/${tankId}/calibration/csv`, {
      method: 'POST', headers: { Authorization: 'Bearer ' + token }, body: form,
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || `Xato ${response.status}`);
    toast(`${body.tank}: ${body.rows_saved} qator yuklandi `
          + `(${body.min_level_mm}–${body.max_level_mm} mm)`, 'success');
    $('calibFile').value = '';
    await Promise.all([loadRefTanks(), showCalibration()]);
  } catch (error) { toast(error.message, 'danger'); }
}

async function showCalibration() {
  const tankId = $('calibTank').value;
  if (!tankId) return;
  try {
    const { data } = await api(`/refs/tanks/${tankId}/calibration`);
    $('calibWrap').style.display = data.length ? '' : 'none';
    if (!data.length) { toast('Bu rezervuarda kalibrovka jadvali yo\'q', 'danger'); return; }
    $('calibBody').innerHTML = data.map(r => `
      <tr><td class="num">${r.level_mm}</td><td class="num">${fmt(r.volume_l)}</td></tr>`).join('');
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- sahifalar va ishga tushirish ---------- */

function showPage(name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.page === name));
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('active', p.id === 'page-' + name));
}

document.querySelectorAll('.tab').forEach(tab => {
  tab.addEventListener('click', () => showPage(tab.dataset.page));
});
$('loginBtn').addEventListener('click', doLogin);
$('password').addEventListener('keydown', e => { if (e.key === 'Enter') doLogin(); });
$('login').addEventListener('keydown', e => { if (e.key === 'Enter') $('password').focus(); });
$('logoutBtn').addEventListener('click', logout);
$('openShiftBtn').addEventListener('click', openShift);
$('closeShiftBtn').addEventListener('click', closeShift);
$('refreshTanks').addEventListener('click', loadTanks);
$('refreshDocs').addEventListener('click', loadDocuments);
$('filterStatus').addEventListener('change', loadDocuments);
$('filterOperation').addEventListener('change', loadDocuments);
$('docSubmitBtn').addEventListener('click', submitDocument);
$('docEditCancel').addEventListener('click', cancelEdit);
$('docOperation').addEventListener('change', renderDocForm);
$('addProductBtn').addEventListener('click', addProduct);
$('addTankBtn').addEventListener('click', addTank);
$('addCpBtn').addEventListener('click', addCounterparty);
$('templateBtn').addEventListener('click', downloadTemplate);
$('uploadCalibBtn').addEventListener('click', uploadCalibration);
$('showCalibBtn').addEventListener('click', showCalibration);
$('setNormBtn').addEventListener('click', setNorm);
$('addLookupBtn').addEventListener('click', addLookup);

$('calibDate').value = new Date().toISOString().slice(0, 10);

// Sahifa yangilansa ham sessiya saqlanib qolsin
(async function init() {
  const saved = sessionStorage.getItem(TOKEN_KEY);
  if (!saved) return;
  token = saved;
  try {
    const { data } = await api('/auth/me');
    me = data;
    await enterApp();
  } catch (error) {
    logout();                                   // token eskirgan
  }
})();
