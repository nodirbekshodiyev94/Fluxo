/* =============================================================================
   Fluxo — API adapteri
   -----------------------------------------------------------------------------
   Prototip ma'lumotlarni brauzerda (window.storage) saqlaydi. Bu fayl o'sha
   saqlash qatlamini serverga almashtiradi: interfeys, forma va biznes logika
   o'zgarmaydi, faqat ma'lumot qayerdan kelib qayerga ketishi o'zgaradi.

   Ishlash tartibi:
     * DB — oldingidek xotiradagi nusxa (cache). Interfeys undan o'qiydi.
     * loadDB()   — serverdan o'qiydi va DB ni to'ldiradi.
     * saveDoc()  — hujjatni serverga yuboradi (POST yoki PATCH).
     * deleteDoc()— serverda bekor qiladi.
     * persist()  — endi hech narsa qilmaydi: server allaqachon yozib oldi.

   index.html ga tegilmaydi (bitta <script> qatoridan tashqari), shuning uchun
   prototipni mustaqil ravishda o'zgartirishda davom etish mumkin.
   ========================================================================== */
(function () {
  'use strict';

  const API = (window.FLUXO_API_BASE || '').replace(/\/$/, '');
  const TOKEN_KEY = 'fluxo_api_token';

  /* ---------------------------------------------------------------- so'rov */

  function token() { return sessionStorage.getItem(TOKEN_KEY) || ''; }
  function setToken(v) {
    if (v) sessionStorage.setItem(TOKEN_KEY, v);
    else sessionStorage.removeItem(TOKEN_KEY);
  }

  async function request(path, options = {}) {
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    if (token()) headers.Authorization = 'Bearer ' + token();
    const res = await fetch(API + path, { ...options, headers });
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = { detail: text }; }
    if (!res.ok) {
      const detail = data && data.detail;
      const message = Array.isArray(detail)
        ? detail.map(d => d.msg || JSON.stringify(d)).join('; ')
        : (detail || `Server xatosi (${res.status})`);
      const error = new Error(message);
      error.status = res.status;
      error.data = data;
      throw error;
    }
    return { status: res.status, data };
  }

  /* -------------------------------------------------- hujjat turlari xaritasi
     Prototipdagi hujjat turi  <->  API dagi operatsiya kaliti.
     Yangi tur qo'shilsa faqat shu jadval to'ldiriladi.                      */

  const OPERATION_BY_TYPE = {
    prihodAvto:  'receipt_auto',
    rashodAvto:  'shipment_auto',
    prihodVagon: 'receipt_wagon',
    rashodVagon: 'shipment_wagon',
    sUstanovki:  'receipt_unit',
    vUstanovku:  'shipment_unit',
    izlishka:    'surplus',
    spisaniya:   'shortage',
  };
  const TYPE_BY_OPERATION = Object.fromEntries(
    Object.entries(OPERATION_BY_TYPE).map(([k, v]) => [v, k]));

  /* ------------------------------------------------------ maydonlar xaritasi
     Prototip maydoni -> API maydoni. Har bir hujjat turi uchun alohida,
     chunki bir xil nomdagi maydon turli hujjatda turli ma'no beradi
     (masalan vagonda "netKg" fakt massa, avtotransportda "factKg").        */

  const COMMON = {
    opDate: 'doc_date',
    note: 'note',
  };

  const FIELD_MAP = {
    prihodAvto: {
      ...COMMON,
      ttn: 'ref_number', ttnDate: 'ref_date',
      cargoStatus: 'cargo_status',
      supplier: '@counterparty', fromPlace: 'from_place',
      autoNum: 'auto_number', pricepNum: 'trailer_number', driver: 'driver',
      reservoir: '@tank', nomenclature: '@product',
      docKg: 'doc_mass_kg', docDensity: 'doc_density', docLiter: 'doc_volume_l',
      factKg: 'fact_mass_kg', factDensity: 'fact_density', factLiter: 'fact_volume_l',
    },
    rashodAvto: {
      ...COMMON,
      ttn: 'ref_number', ttnDate: 'ref_date',
      autoNum: 'auto_number', pricepNum: 'trailer_number', driver: 'driver',
      reservoir: '@tank', nomenclature: '@product',
      contractor: '@counterparty', destination: 'destination', region: 'region',
      docKg: 'doc_mass_kg', docDensity: 'doc_density', docLiter: 'doc_volume_l',
    },
    prihodVagon: {
      ...COMMON,
      vagonNum: 'wagon_number', status: 'cargo_status',
      invNum: 'ref_number', invDate: 'ref_date',
      dateRoad: 'date_departed', dateArrive: 'date_arrived',
      supplier: '@counterparty',
      reservoir: '@tank', nomenclature: '@product',
      vagonType: 'wagon_type', tara: 'tare_kg', tonna: 'tonnage',
      invNetKg: 'doc_mass_kg',
      height: 'fill_height_mm', temp: 'temperature_c',
      density: 'fact_density', liter: 'fact_volume_l', netKg: 'fact_mass_kg',
    },
    rashodVagon: {
      ...COMMON,
      vagonNum: 'wagon_number',
      invNum: 'ref_number', invDate: 'ref_date', dateUnload: 'date_departed',
      reservoir: '@tank', nomenclature: '@product',
      contractor: '@counterparty', destination: 'destination',
      vagonType: 'wagon_type', tara: 'tare_kg', tonna: 'tonnage',
      height: 'fill_height_mm', temp: 'temperature_c',
      density: 'fact_density', liter: 'fact_volume_l', netKg: 'fact_mass_kg',
    },
    sUstanovki: {
      ...COMMON,
      docNum: 'ref_number', installationName: 'installation_name',
      reservoir: '@tank', nomenclature: '@product',
      temp: 'temperature_c', kg: 'fact_mass_kg',
      density: 'fact_density', liter: 'fact_volume_l',
    },
    vUstanovku: {
      ...COMMON,
      docNum: 'ref_number', installationName: 'installation_name',
      reservoir: '@tank', nomenclature: '@product',
      temp: 'temperature_c', kg: 'fact_mass_kg',
      density: 'fact_density', liter: 'fact_volume_l',
    },
    izlishka: {
      ...COMMON,
      docNum: 'ref_number', causeType: 'cause_type',
      reservoir: '@tank', nomenclature: '@product',
      temp: 'temperature_c', kg: 'fact_mass_kg',
      density: 'fact_density', liter: 'fact_volume_l',
    },
    spisaniya: {
      ...COMMON,
      docNum: 'ref_number', causeType: 'cause_type',
      reservoir: '@tank', nomenclature: '@product',
      temp: 'temperature_c', kg: 'fact_mass_kg',
      density: 'fact_density', liter: 'fact_volume_l',
    },
  };

  /* Prototipda yuk holati o'zbekcha matn, API da kalit */
  const CARGO_TO_API = { "Yo'lda": 'on_road', 'Yetib kelgan': 'arrived' };
  const CARGO_FROM_API = { on_road: "Yo'lda", arrived: 'Yetib kelgan' };

  /* -------------------------------------------------------- spravochnik keshi
     Nom <-> id almashinuvi uchun. loadRefs() da to'ldiriladi.               */

  const REF = { products: [], counterparties: [], tanks: [], depots: [], lookups: [], norms: [] };

  function tankByCode(code) {
    return REF.tanks.find(t => t.code === String(code || '').trim()) || null;
  }
  function productByName(name) {
    const n = String(name || '').trim().toLowerCase();
    return REF.products.find(p => p.name.trim().toLowerCase() === n) || null;
  }
  function counterpartyByName(name) {
    const n = String(name || '').trim().toLowerCase();
    return REF.counterparties.find(c => c.name.trim().toLowerCase() === n) || null;
  }

  /* ------------------------------------------------- prototip -> API o'girish */

  const NUMBER_FIELDS = new Set([
    'doc_mass_kg', 'doc_density', 'doc_volume_l',
    'fact_mass_kg', 'fact_density', 'fact_volume_l',
    'tare_kg', 'tonnage', 'temperature_c', 'fill_height_mm',
  ]);

  /** Prototipning hujjat obyektini API kutayotgan ko'rinishga o'tkazadi. */
  function toApiPayload(docType, obj) {
    const map = FIELD_MAP[docType];
    if (!map) throw new Error(`"${docType}" turi uchun maydonlar xaritasi yo'q`);
    const body = {};

    Object.entries(map).forEach(([protoKey, apiKey]) => {
      let value = obj[protoKey];
      if (value === undefined || value === null || value === '') return;

      if (apiKey === '@tank') {
        const tank = tankByCode(value);
        if (!tank) throw new Error(`"${value}" rezervuari spravochnikda topilmadi`);
        body.tank_id = tank.id;
        return;
      }
      if (apiKey === '@product') {
        const product = productByName(value);
        if (!product) throw new Error(`"${value}" nomenklaturasi spravochnikda topilmadi`);
        body.product_id = product.id;
        return;
      }
      if (apiKey === '@counterparty') {
        const cp = counterpartyByName(value);
        if (!cp) throw new Error(`"${value}" kontragenti spravochnikda topilmadi`);
        body.counterparty_id = cp.id;
        return;
      }
      if (apiKey === 'cargo_status') {
        const mapped = CARGO_TO_API[value];
        if (mapped) body.cargo_status = mapped;
        return;
      }
      if (NUMBER_FIELDS.has(apiKey)) {
        const n = Number(String(value).replace(',', '.'));
        if (Number.isFinite(n)) body[apiKey] = n;
        return;
      }
      body[apiKey] = value;
    });

    return body;
  }

  /** API dan kelgan hujjatni prototip kutayotgan ko'rinishga qaytaradi. */
  function fromApiDocument(detail) {
    const docType = TYPE_BY_OPERATION[detail.operation_key];
    if (!docType) return null;
    const map = FIELD_MAP[docType];
    const line = (detail.lines && detail.lines[0]) || {};
    const fields = detail.fields || {};
    const obj = {
      id: detail.document_id,
      serverId: detail.document_id,
      docNumber: detail.number,
      status: detail.status,
      createdAt: Date.parse(detail.doc_date) || Date.now(),
      createdBy: detail.created_by,
      shiftId: detail.shift_id,
      editable: detail.editable,
    };

    Object.entries(map).forEach(([protoKey, apiKey]) => {
      if (apiKey === '@tank') {
        const tank = REF.tanks.find(t => t.id === fields.tank_id);
        obj[protoKey] = tank ? tank.code : '';
      } else if (apiKey === '@product') {
        const product = REF.products.find(p => p.id === fields.product_id);
        obj[protoKey] = product ? product.name : '';
      } else if (apiKey === '@counterparty') {
        const cp = REF.counterparties.find(c => c.id === fields.counterparty_id);
        obj[protoKey] = cp ? cp.name : '';
      } else if (apiKey === 'cargo_status') {
        obj[protoKey] = CARGO_FROM_API[fields.cargo_status] || '';
      } else {
        obj[protoKey] = fields[apiKey] !== undefined && fields[apiKey] !== null
          ? fields[apiKey] : '';
      }
    });

    // Prototip jurnali hisoblangan ustunlarni ham ko'rsatadi
    obj.diff = line.diff_kg;
    obj.normPercent = line.norm_pct;
    obj.normPoteri = line.tolerance_kg;
    obj.shortageSurplus = line.shortage_surplus_kg;
    obj.accepted = line.accepted_kg;
    obj.oprihodovano = line.accepted_kg;

    const tank = REF.tanks.find(t => t.id === fields.tank_id);
    const depot = tank ? REF.depots.find(d => d.id === tank.depot_id) : null;
    obj.base = depot ? depot.name : '';

    return { docType, obj };
  }

  /* ------------------------------------------------------------- yuklash */

  async function loadRefs() {
    const [products, counterparties, tanks, depots, lookups, norms] = await Promise.all([
      request('/refs/products'), request('/refs/counterparties'),
      request('/refs/tanks'), request('/refs/depots'),
      request('/refs/lookups'), request('/refs/loss-norms'),
    ]);
    REF.products = products.data;
    REF.counterparties = counterparties.data;
    REF.tanks = tanks.data;
    REF.depots = depots.data;
    REF.lookups = lookups.data;
    REF.norms = norms.data;
  }

  /** Server spravochniklarini prototipning DB.refs tuzilmasiga joylaydi.
   *
   *  Faqat API egalik qiladigan ro'yxatlar almashtiriladi. Qolganlari
   *  (tashkilotlar, rezervuar kalibrovkasi, boshlang'ich qoldiqlar) hozircha
   *  prototipning o'zida qoladi va brauzerda saqlanishda davom etadi.
   */
  function applyRefsToDB() {
    const byKind = kind => REF.lookups.filter(l => l.kind === kind).map(l => l.value);
    DB.refs = DB.refs || {};
    DB.refs.bases = REF.depots.map(d => d.name);
    DB.refs.nomenclature = REF.products.map(p => ({ id: p.id, name: p.name }));
    DB.refs.contractors = REF.counterparties.map(c => ({ id: c.id, name: c.name, inn: c.inn || '' }));
    DB.refs.reservoirs = REF.tanks.map(t => {
      const depot = REF.depots.find(d => d.id === t.depot_id);
      return { name: t.code, base: depot ? depot.name : '', volume: Number(t.capacity_l) };
    });
    DB.refs.autos = byKind('auto');
    DB.refs.pricepy = byKind('trailer');
    DB.refs.drivers = byKind('driver');
    DB.refs.destinations = byKind('place');
    DB.refs.regions = byKind('region');
    DB.refs.installations = byKind('installation');
    // Me'yoriy yo'qotish: {mahsulot nomi: foiz}
    DB.refs.lossNorms = {};
    REF.norms.forEach(n => { DB.refs.lossNorms[n.product] = Number(n.percent); });
  }

  async function loadDocuments() {
    const { data: rows } = await request('/documents?limit=200');
    const details = await Promise.all(
      rows.map(r => request(`/documents/${r.document_id}`).then(x => x.data).catch(() => null)));

    // Prototipdagi barcha turlar saqlanib qolsin: API hali qamrab olmagan
    // turlar (masalan "proizvodstvo" — blending) bo'sh ro'yxat bo'lib turadi,
    // aks holda o'sha ekranlar ishdan chiqadi.
    const docs = typeof defaultDocs === 'function' ? defaultDocs() : {};
    Object.keys(OPERATION_BY_TYPE).forEach(k => { docs[k] = []; });
    details.forEach(detail => {
      if (!detail) return;
      const mapped = fromApiDocument(detail);
      if (mapped) docs[mapped.docType].push(mapped.obj);
    });
    DB.docs = docs;
  }

  async function loadShifts() {
    try {
      const { data } = await request('/shifts');
      DB.shifts = data.map(s => ({
        id: s.shift_id,
        no: s.shift_id,
        status: s.status,
        openedAt: Date.parse(s.opened_at) || null,
        closedAt: s.closed_at ? Date.parse(s.closed_at) : null,
        openedBy: s.opened_by,
        closedBy: s.closed_by,
        locked: s.status !== 'open',
      }));
    } catch (e) { DB.shifts = []; }
  }

  /* ------------------------------------------------- ustiga yozilgan funksiyalar */

  window.loadDB = async function loadDB() {
    if (!token()) {           // hali kirilmagan — bo'sh holat
      DB.refs = DB.refs || {};
      DB.docs = DB.docs || {};
      DB.shifts = [];
      DB.opening = DB.opening || {};
      DB.ready = true;
      return;
    }
    await loadRefs();
    applyRefsToDB();
    await Promise.all([loadDocuments(), loadShifts()]);
    DB.opening = DB.opening || {};
    if (typeof rebuildLedger === 'function') rebuildLedger();
    DB.ready = true;
  };

  /* Saqlash. Hujjatlar endi serverda — ular uchun alohida qadam kerak emas.
     Qolgan qismlar (spravochniklar, boshlang'ich qoldiqlar, smenalar) hali
     API ga ulanmagan, shuning uchun ular oldingidek brauzerda saqlanadi.
     Shunday qilib prototipning hech bir ekrani ishdan chiqmaydi. */
  const protoPersist = window.persist;

  window.persist = async function persist(part) {
    if (part === 'docs') return;                 // serverda allaqachon yozilgan
    if (typeof protoPersist === 'function') return protoPersist(part);
  };

  window.saveDoc = async function saveDoc(docType) {
    const cfg = DOC_TYPES[docType];
    const editId = EDITING_ID[docType];
    const existing = editId ? DB.docs[docType].find(d => d.id === editId) : null;

    const obj = {};
    const missing = [];
    cfg.sections.forEach(sec => sec.fields.forEach(f => {
      const el = document.getElementById(`f_${docType}_${f.key}`);
      const v = el ? el.value : '';
      obj[f.key] = v;
      if (f.required && !v) missing.push(f.label);
    }));
    if (missing.length) { toast(`To'ldiring: ${missing.join(', ')}`, 'danger'); return; }
    if (cfg.onSave) cfg.onSave(obj);          // prototipning o'z hisob-kitobi

    let body;
    try { body = toApiPayload(docType, obj); }
    catch (error) { toast(error.message, 'danger'); return; }

    try {
      if (existing) {
        await request(`/documents/${existing.serverId}`, {
          method: 'PATCH', body: JSON.stringify(body),
        });
        toast('Hujjat yangilandi');
      } else {
        body.operation = OPERATION_BY_TYPE[docType];
        const { data } = await request('/documents', {
          method: 'POST', body: JSON.stringify(body),
        });
        toast(`${data.number} saqlandi`);
      }
    } catch (error) { toast(error.message, 'danger'); return; }

    await window.loadDB();
    EDITING_ID[docType] = null;
    DOC_VIEW_MODE[docType] = 'journal';
    renderRoute();
  };

  window.deleteDoc = async function deleteDoc(docType, id) {
    const rec = DB.docs[docType].find(d => d.id === id);
    if (!rec) return;
    const reason = prompt('Bekor qilish sababi (kamida 5 belgi):');
    if (reason === null) return;
    if (reason.trim().length < 5) { toast('Sabab juda qisqa', 'danger'); return; }
    try {
      await request(`/documents/${rec.serverId}/cancel`, {
        method: 'POST', body: JSON.stringify({ reason }),
      });
      toast('Hujjat bekor qilindi', 'danger');
    } catch (error) { toast(error.message, 'danger'); return; }
    await window.loadDB();
    renderRoute();
  };

  /* ------------------------------------------------------------------ kirish */

  /** Serverga login qiladi. Muvaffaqiyatli bo'lsa token saqlanadi. */
  window.apiLogin = async function apiLogin(login, password) {
    const { data } = await request('/auth/login', {
      method: 'POST', body: JSON.stringify({ login, password }),
    });
    setToken(data.access_token);
    const me = await request('/auth/me');
    return me.data;
  };

  /* Prototipning kirish ekranini serverga ulaymiz. Interfeys o'zgarmaydi:
     foydalanuvchi o'sha formaga login/parol kiritadi, tekshiruv serverda
     bajariladi. Rol ham serverdan keladi: admin -> admin, operator -> user. */
  const protoAttemptLogin = window.attemptLogin;

  window.attemptLogin = async function attemptLogin() {
    const u = (document.getElementById('auth_username')?.value || '').trim();
    const p = document.getElementById('auth_password')?.value || '';
    const err = document.getElementById('auth_error');
    if (err) err.textContent = '';

    try {
      const me = await window.apiLogin(u, p);
      CURRENT_ROLE = me.role === 'admin' ? 'admin' : 'user';
      CURRENT_USER = CURRENT_ROLE === 'user'
        ? { username: me.login, fullName: me.full_name, assignedBase: '' }
        : null;
      await window.loadDB();
      if (CURRENT_USER && DB.refs && DB.refs.bases && DB.refs.bases.length) {
        CURRENT_USER.assignedBase = DB.refs.bases[0];
      }
      enterApp();
    } catch (error) {
      if (err) {
        err.textContent = error.status === 401
          ? "Login yoki parol noto'g'ri" : error.message;
      }
    }
  };

  const protoLogout = window.logout;
  window.logout = function logout() {
    setToken(null);
    if (typeof protoLogout === 'function') protoLogout();
  };

  window.apiLogout = function apiLogout() { setToken(null); };
  window.protoAttemptLogin = protoAttemptLogin;   // zaxira: eski mahalliy kirish
  window.apiToken = token;
  window.apiRequest = request;
  window.API_REF = REF;
  window.OPERATION_BY_TYPE = OPERATION_BY_TYPE;
  window.FIELD_MAP = FIELD_MAP;
})();
