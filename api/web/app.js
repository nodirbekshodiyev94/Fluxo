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
  await loadDocuments();
  setupRefsTab();
}

/* ---------- smena ---------- */

/** Smena yopiq bo'lsa, hujjat kiritishni bloklaymiz va ogohlantiramiz. */
function setShiftOpen(isOpen) {
  $('noShiftWarn').style.display = isOpen ? 'none' : 'block';
  $('createDocBtn').disabled = !isOpen;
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

    $('lineTank').innerHTML = data
      .map(t => `<option value="${t.id}">${t.code}${t.product ? ' · ' + t.product : ''}</option>`)
      .join('');
  } catch (error) { toast(error.message, 'danger'); }
}

/* ---------- hujjatlar ---------- */

async function createDocument() {
  const body = {
    operation: $('docOperation').value,
    number: $('docNumber').value.trim(),
    doc_date: $('docDate').value || null,
    ttn_number: $('ttnNumber').value.trim() || null,
    lines: [{
      tank_id: Number($('lineTank').value),
      doc_mass_kg: Number($('lineDocMass').value),
      level_before_mm: Number($('lineBefore').value),
      level_after_mm: Number($('lineAfter').value),
      density: Number($('lineDensity').value),
      temperature_c: $('lineTemp').value === '' ? null : Number($('lineTemp').value),
    }],
  };
  if (!body.number) { toast('Hujjat raqamini kiriting', 'danger'); return; }

  try {
    const { data } = await api('/documents', { method: 'POST', body: JSON.stringify(body) });
    toast(`${data.number} qoralama sifatida saqlandi`, 'success');
    showLastDocument(data);
    $('docNumber').value = ''; $('ttnNumber').value = '';
    $('lineDocMass').value = ''; $('lineBefore').value = ''; $('lineAfter').value = '';
    await Promise.all([loadDocuments(), loadShift()]);
  } catch (error) { toast(error.message, 'danger'); }
}

function showLastDocument(doc) {
  const line = doc.lines[0] || {};
  $('lastDocCard').style.display = '';
  $('lastDocBody').innerHTML = `
    <div class="fieldgrid" style="margin-bottom:14px;">
      <div><div class="muted">Raqam</div><div>${doc.number}</div></div>
      <div><div class="muted">Holat</div><div><span class="status-chip ${doc.status}">${STATUSES[doc.status] || doc.status}</span></div></div>
      <div><div class="muted">Hisoblangan hajm, l</div><div class="num" style="text-align:left;">${fmt(line.volume_l)}</div></div>
      <div><div class="muted">Hisoblangan massa, kg</div><div class="num" style="text-align:left;">${fmt(line.mass_kg)}</div></div>
      <div><div class="muted">Hujjatdagi massa, kg</div><div class="num" style="text-align:left;">${fmt(line.doc_mass_kg)}</div></div>
      <div><div class="muted">Tafovut, %</div><div class="num" style="text-align:left;">${fmt(line.deviation_pct)}</div></div>
    </div>
    <button class="btn primary" onclick="postDocument(${doc.document_id})">Provodka qilish</button>`;
}

async function postDocument(id) {
  try {
    const { status, data } = await api(`/documents/${id}/post`, { method: 'POST' });
    if (status === 202) {
      toast(`Tafovut ${data.deviation_pct}% — administrator tasdig'i kerak`, 'danger');
    } else {
      toast(`${data.number} provodka qilindi`, 'success');
      $('lastDocCard').style.display = 'none';
    }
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
      const actions = d.status === 'draft'
        ? `<button class="btn sm primary" onclick="postDocument(${d.document_id})">Provodka</button>
           <button class="btn sm danger" onclick="cancelDocument(${d.document_id}, '${d.number}')">Bekor</button>`
        : '<span class="muted">—</span>';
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

async function loadRefs() {
  await Promise.all([loadProducts(), loadRefTanks(), loadCounterparties()]);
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
$('createDocBtn').addEventListener('click', createDocument);
$('addProductBtn').addEventListener('click', addProduct);
$('addTankBtn').addEventListener('click', addTank);
$('addCpBtn').addEventListener('click', addCounterparty);
$('templateBtn').addEventListener('click', downloadTemplate);
$('uploadCalibBtn').addEventListener('click', uploadCalibration);
$('showCalibBtn').addEventListener('click', showCalibration);

$('docDate').value = new Date().toISOString().slice(0, 10);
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
