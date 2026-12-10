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

  //: Oxirgi faollikdan keyin sessiya necha daqiqa amal qiladi.
  //: Har so'rov bu vaqtni yangilaydi, shuning uchun ishlab turganda uzilmaydi.
  const IDLE_MINUTES = 30;
  const SEEN_KEY = 'fluxo_api_seen';

  /* Kirish kaliti (token) har bir brauzer oynasining O'ZIDA saqlanadi
     (sessionStorage). Avval u barcha oynalar uchun umumiy (localStorage)
     edi: bir oynada operator bo'lib kirilsa, admin oynasi interfeysda
     "Administrator" bo'lib qolgani holda serverga operator nomidan so'rov
     yuborardi va "faqat muallif yoki administrator" xatosi chiqardi.
     Endi har bir oyna o'z foydalanuvchisi bilan ishlaydi; sahifani yangilash
     sessiyani saqlaydi, yangi oyna esa alohida kirishni so'raydi. */
  const tabStore = (() => {
    try {
      sessionStorage.setItem('__t', '1'); sessionStorage.removeItem('__t');
      return sessionStorage;
    } catch (e) {                       // juda eski yoki cheklangan brauzer
      const memory = new Map();
      return {
        getItem: k => (memory.has(k) ? memory.get(k) : null),
        setItem: (k, v) => memory.set(k, String(v)),
        removeItem: k => memory.delete(k),
      };
    }
  })();

  // Eski versiyadan qolgan umumiy kalitni o'chiramiz — u boshqa oynalarga
  // "yopishib" qolmasin
  try { localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(SEEN_KEY); } catch (e) {}

  function token() { return tabStore.getItem(TOKEN_KEY) || ''; }

  function setToken(v) {
    if (v) {
      tabStore.setItem(TOKEN_KEY, v);
      tabStore.setItem(SEEN_KEY, String(Date.now()));
    } else {
      tabStore.removeItem(TOKEN_KEY);
      tabStore.removeItem(SEEN_KEY);
    }
  }

  /** Sessiya hali amal qiladimi (oxirgi faollikdan IDLE_MINUTES o'tmaganmi). */
  function sessionAlive() {
    const seen = Number(tabStore.getItem(SEEN_KEY) || 0);
    return seen > 0 && (Date.now() - seen) < IDLE_MINUTES * 60 * 1000;
  }

  function touchSession() {
    if (tabStore.getItem(TOKEN_KEY)) {
      tabStore.setItem(SEEN_KEY, String(Date.now()));
    }
  }

  async function request(path, options = {}) {
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
    if (token()) headers.Authorization = 'Bearer ' + token();
    const res = await fetch(API + path, { ...options, headers });
    touchSession();                       // faollik qayd etiladi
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

  /** Rezervuar kodi faqat baza ichida noyob: ikki bazada "R-1" bo'lishi
   *  mumkin. Shuning uchun baza ham hisobga olinadi — aks holda boshqa
   *  bazaning rezervuari tanlanib qolardi. */
  function tankByCode(code, baseName) {
    const c = String(code || '').trim();
    const live = REF.tanks.filter(t => t.code === c && t.status === 'active');
    const depotId = baseName ? depotIdByName(baseName) : null;
    return (depotId != null ? live.find(t => t.depot_id === depotId) : null)
        || live[0] || REF.tanks.find(t => t.code === c) || null;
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
        const tank = tankByCode(value, obj.base);
        if (!tank) throw new Error(`"${value}" rezervuari spravochnikda topilmadi`);
        body.tank_id = tank.id;
        return;
      }
      if (apiKey === '@product') {
        // Mahsulot yuborilmaydi: server uni rezervuardan oladi (T9B).
        // Nom bo'yicha qidirish bir xil nomli yoki arxivlangan mahsulotda
        // adashishi mumkin edi.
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
      // id matn bo'lishi shart: prototip jurnali uni tugmaga matn qilib
      // yozadi (onclick="deleteDoc('prihodAvto','15')") va keyin `===` bilan
      // qidiradi. Raqam bo'lsa '15' === 15 yolg'on chiqib, o'chirish va
      // tahrirlash hech narsa qilmasdi.
      id: String(detail.document_id),
      serverId: detail.document_id,
      docNumber: detail.number,
      status: detail.status,
      createdAt: Date.parse(detail.doc_date) || Date.now(),
      createdBy: detail.created_by,
      createdById: detail.created_by_id ?? null,
      shiftId: detail.shift_id,
      editable: detail.editable,
      approvalReasons: detail.approval_reasons || [],
      rejectionReason: detail.rejection_reason || null,
      cargoApi: (detail.fields || {}).cargo_status || null,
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

  /* =======================================================================
     Serverdagi spravochniklar  <->  prototipning DB.refs tuzilmasi
     -----------------------------------------------------------------------
     Prototip har bir ro'yxatni o'ziga xos shaklda kutadi. Shakl mos
     kelmasa ro'yxat bo'sh yoki "—" bo'lib ko'rinadi, shuning uchun
     quyida har biri aniq ko'rsatilgan:

       bases         ['Zirabod neftbazasi', ...]              (matn)
       nomenclature  [{id, name, base}]
       organizations [{id, name, inn}]
       contractors   [{id, name, inn}]
       autos         [{id, number, org}]
       pricepy       [{id, number, org}]
       drivers       ['Familiya Ism', ...]                    (matn)
       destinations  ['Buxoro', ...]                          (matn)
       regions       ['Buxoro viloyati', ...]                 (matn)
       reservoirs    [{id, name, base, kind, volume, product}]
       normPotr      [{id, base, nomenclature, percent}]
     ======================================================================= */

  //: Prototipdagi oddiy (matnli) ro'yxat -> API dagi lookup turi
  const FLAT_LOOKUPS = {
    drivers: 'driver', destinations: 'place',
    regions: 'region', installations: 'installation',
  };
  //: Prototipdagi obyektli ro'yxat -> API dagi lookup turi.
  //: value = asosiy maydon, note = qo'shimcha maydon.
  const OBJECT_LOOKUPS = {
    autos: { kind: 'auto', key: 'number', extra: 'org' },
    pricepy: { kind: 'trailer', key: 'number', extra: 'org' },
    organizations: { kind: 'organization', key: 'name', extra: 'inn' },
  };

  function depotName(id) {
    const d = REF.depots.find(x => x.id === id);
    return d ? d.name : '';
  }
  function depotIdByName(name) {
    const d = REF.depots.find(x => x.name === name);
    return d ? d.id : null;
  }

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

  /** Server spravochniklarini DB.refs ga joylaydi.
   *
   *  API egalik qiladigan ro'yxatlar almashtiriladi; qolganlari
   *  (rezervuar kalibrovkasi, boshlang'ich qoldiqlar) prototipda qoladi.
   */
  function applyRefsToDB() {
    DB.refs = DB.refs || {};
    const bases = REF.depots.filter(d => d.is_active).map(d => d.name);
    DB.refs.bases = bases;

    // Nomenklatura. Bazasiz (umumiy) mahsulot bazasiz qoladi (base: '') va
    // barcha bazalarda ko'rinadi. Avval u "birinchi bazaga" yozib qo'yilardi
    // va keyingi saqlashda serverda ham shu bazaga biriktirilib ketardi (S2).
    DB.refs.nomenclature = REF.products
      .filter(p => p.is_active !== false)
      .map(p => ({ id: String(p.id), name: p.name, base: depotName(p.depot_id) || '' }));

    DB.refs.contractors = REF.counterparties
      .filter(c => c.is_active !== false)
      .map(c => ({ id: c.id, name: c.name, inn: c.inn || '' }));

    const liveTanks = REF.tanks.filter(t => t.status === 'active');

    DB.refs.reservoirs = liveTanks.map(t => ({
      id: t.id, name: t.code, base: depotName(t.depot_id),
      kind: t.kind || '', volume: Number(t.capacity_l),      // sig'im, litr
      product: t.product || '', productId: t.product_id || null,
      density: t.measured_density != null ? Number(t.measured_density) : null,
      // Joriy qoldiq serverda hisoblanadi: oxirgi o'lchov + keyingi harakatlar
      balanceKg: t.balance_kg != null ? Number(t.balance_kg) : null,
      balanceL: t.balance_l != null ? Number(t.balance_l) : null,
    }));

    // Ma'lumotnomalar -> Rezervuarlar jadvali ham shu manbadan to'ladi,
    // shuning uchun u Boshqaruv paneli bilan bir xil sonni ko'rsatadi.
    DB.refs.reservoirCalib = DB.refs.reservoirCalib || { main: [], pending: [] };
    DB.refs.reservoirCalib.main = liveTanks.map(t => ({
      id: String(t.id),
      base: depotName(t.depot_id),
      number: t.code,
      levelCm: t.measured_level_cm != null ? Number(t.measured_level_cm) : '',
      volumeLiter: t.measured_volume_l != null ? Number(t.measured_volume_l) : '',
      density: t.measured_density != null ? Number(t.measured_density) : '',
      // Sof miqdorlar — joriy qoldiq (o'lchov + harakatlar), o'lchovning
      // o'zi emas: operator jadvalda haqiqiy holatni ko'rishi kerak.
      netVolumeLiter: t.balance_l != null ? Number(t.balance_l) : '',
      netWeightKg: t.balance_kg != null ? Number(t.balance_kg) : '',
      productName: t.product || '',
      capacity: t.capacity_label || '',
    }));

    // Oddiy matnli ro'yxatlar
    Object.entries(FLAT_LOOKUPS).forEach(([tab, kind]) => {
      DB.refs[tab] = REF.lookups.filter(l => l.kind === kind).map(l => l.value);
    });

    // Obyektli ro'yxatlar: asosiy maydon value dan, qo'shimcha note dan
    Object.entries(OBJECT_LOOKUPS).forEach(([tab, def]) => {
      DB.refs[tab] = REF.lookups.filter(l => l.kind === def.kind).map(l => ({
        id: l.id, [def.key]: l.value, [def.extra]: l.note || '',
      }));
    });

    DB.refs.normPotr = REF.norms.map(n => ({
      id: n.id, base: depotName(n.depot_id), nomenclature: n.product,
      percent: Number(n.percent),
    }));
    // Eski kod uchun: {mahsulot: foiz} ko'rinishidagi tezkor jadval
    DB.refs.lossNorms = {};
    REF.norms.forEach(n => { DB.refs.lossNorms[n.product] = Number(n.percent); });
  }

  async function loadDocuments() {
    // Bitta so'rov: jurnal barcha hujjatlarni to'liq ma'lumoti bilan beradi.
    // Avval har bir hujjat uchun alohida so'rov ketardi — yuzlab so'rov.
    const { data: details } = await request('/documents/journal?limit=200');

    // Prototipdagi barcha turlar saqlanib qolsin: API hali qamrab olmagan
    // turlar (masalan "proizvodstvo" — blending) bo'sh ro'yxat bo'lib turadi,
    // aks holda o'sha ekranlar ishdan chiqadi.
    const docs = typeof defaultDocs === 'function' ? defaultDocs() : {};
    Object.keys(OPERATION_BY_TYPE).forEach(k => { docs[k] = []; });
    details.forEach(detail => {
      // Bekor qilingan hujjat serverda tarix uchun qoladi, lekin prototip
      // uchun u "o'chirilgan": jurnalda, qoldiqda va hisobotlarda ko'rinmaydi.
      if (!detail || detail.status === 'cancelled') return;
      const mapped = fromApiDocument(detail);
      if (mapped) docs[mapped.docType].push(mapped.obj);
    });
    DB.docs = docs;
  }

  /* Smenalar serverdan keladi. Prototip smenani o'z raqami (number), oyi
     (monthKey) va mas'ul shaxsi (personName) bilan ko'rsatadi — ular shu
     yerda server maydonlaridan yasaladi. Smena raqami = serverdagi id,
     shuning uchun bazalar orasida takrorlanmaydi. */
  async function loadShifts() {
    try {
      const { data } = await request('/shifts?limit=100');
      DB.shifts = data.map(s => {
        const openedAt = Date.parse(s.opened_at) || null;
        const until = s.unlocked_until ? Date.parse(s.unlocked_until) : 0;
        return {
          id: s.shift_id,
          no: s.shift_id,
          number: s.shift_id,
          monthKey: openedAt ? new Date(openedAt).toISOString().slice(0, 7) : '',
          // Bir nechta baza bo'lgani uchun mas'ul shaxs yonida baza ham ko'rinadi
          personName: s.depot_name ? `${s.opened_by} · ${s.depot_name}` : s.opened_by,
          depotId: s.depot_id,
          base: s.depot_name,
          openedById: s.opened_by_id,
          status: s.status,
          openedAt,
          closedAt: s.closed_at ? Date.parse(s.closed_at) : null,
          openedBy: s.opened_by,
          closedBy: s.closed_by,
          unlocked: !!until,
          unlockedUntil: until,
          unlockedBy: s.unlocked_by,
          locked: s.status !== 'open',
        };
      });
    } catch (e) { DB.shifts = []; }
  }

  /* ------------------------------------------------- ustiga yozilgan funksiyalar */

  const protoLoadDB = window.loadDB;

  //: Yuklash davomida true. Prototipning o'z loadDB si ichida persist('refs')
  //: ni chaqirishi mumkin — o'sha paytda DB.refs hali eski bo'ladi va
  //: sinxronlash serverdagi yozuvlarni xato arxivlab qo'yardi.
  let loading = false;

  window.loadDB = async function loadDB() {
    loading = true;
    try { return await loadDBInner(); } finally { loading = false; }
  };

  async function loadDBInner() {
    // Avval prototipning o'z yuklashi: rezervuar kalibrovkasi, boshlang'ich
    // qoldiqlar va boshqa hali API da yo'q qismlar brauzerdan tiklanadi.
    // Busiz ular har yangilashda yo'qolib ketardi.
    if (typeof protoLoadDB === 'function') {
      try { await protoLoadDB(); } catch (e) { /* mahalliy nusxa bo'lmasligi mumkin */ }
    }
    if (!token()) { DB.ready = true; return; }   // hali kirilmagan

    await loadRefs();
    applyRefsToDB();                             // server ro'yxatlari ustiga qo'yiladi
    await Promise.all([loadDocuments(), loadShifts(), loadUsers()]);
    syncWorkBase();
    DB.opening = DB.opening || {};
    if (typeof rebuildLedger === 'function') rebuildLedger();
    DB.ready = true;
  }

  /* =======================================================================
     Spravochniklarni serverga yozish
     -----------------------------------------------------------------------
     Prototip spravochnikni o'zgartirganda DB.refs ni yangilab, persist('refs')
     ni chaqiradi. Quyidagi funksiya DB.refs ni serverdagi holat (REF keshi)
     bilan solishtiradi va farqni API ga yuboradi.

     O'chirish haqida: nomenklatura, kontragent, rezervuar va neftbaza
     bazadan o'chirilmaydi — ular eski hujjatlarga bog'langan va o'chirilsa
     tarix buziladi. Ular ARXIVGA olinadi: ro'yxatlardan yo'qoladi, yangi
     hujjatlarda tanlanmaydi, lekin eski hujjatlar butun qoladi.
     ======================================================================= */

  //: Yangi nomenklatura uchun zichlik ko'rsatilmaganda ishlatiladigan qiymat.
  //: Haqiqiy zichlik har bir hujjatda alohida kiritiladi, bu faqat zaxira.
  const DEFAULT_DENSITY = 0.750;

  const notes = [];           // foydalanuvchiga aytiladigan xabarlar

  /** Nomdan kod yasaydi (faqat harf/raqam, katta harflar). */
  function makeCode(name, taken) {
    let base = String(name).toUpperCase()
      .replace(/[^A-Z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'KOD';
    let code = base, n = 1;
    while (taken.has(code)) { code = `${base}-${++n}`; }
    taken.add(code);
    return code;
  }

  const txt = v => String(v === undefined || v === null ? '' : v).trim();
  const low = v => txt(v).toLowerCase();

  /** Xabarlarni ko'rsatadi: ko'p bo'lsa bittaga yig'adi.
   *  Avval har bir rezervuar uchun alohida xabar chiqib, ekranni to'ldirardi. */
  function showNotes() {
    if (!notes.length) return;
    if (notes.length <= 3) {
      notes.forEach(text => toast(text, 'danger'));
      return;
    }
    toast(`${notes[0]} — va yana ${notes.length - 1} ta xabar`, 'danger');
    console.warn('Fluxo spravochnik xabarlari:', notes);
  }

  /** Bitta amalni bajaradi; xato bo'lsa yozib qo'yadi va davom etadi.
   *  Avval bitta xato butun saqlashni to'xtatib, qolgan yozuvlar
   *  serverga yetib bormasdi. */
  async function attempt(label, fn) {
    try { await fn(); return true; }
    catch (error) { notes.push(`${label}: ${error.message}`); return false; }
  }

  /** Kalibrovka yozuvidagi o'lchov serverdagidan farq qiladimi.
   *
   *  Faqat operator qo'lda o'zgartirgan qiymat yuboriladi. Jadvaldagi sof
   *  miqdorlar serverdan kelgan joriy qoldiq bilan to'ldirilgani uchun,
   *  ularni har safar qaytarib yuborish hisobni qotirib qo'yardi — shuning
   *  uchun farq bor-yo'qligi tekshiriladi.
   */
  function measurementPatch(tank, calib) {
    if (!calib) return null;
    const n = v => (v === '' || v === null || v === undefined) ? null : Number(v);
    const level = n(calib.levelCm);
    const volume = n(calib.volumeLiter);
    const density = n(calib.density);
    const netL = n(calib.netVolumeLiter);
    const netKg = n(calib.netWeightKg);
    if (netKg === null && netL === null) return null;

    const same = (a, b) => (a === null && b == null) ||
      (a !== null && b != null && Math.abs(a - Number(b)) < 0.001);
    if (same(level, tank.measured_level_cm) && same(volume, tank.measured_volume_l)
        && same(density, tank.measured_density)
        && same(netKg, tank.balance_kg)) {
      return null;                      // o'zgarish yo'q
    }
    return { level_cm: level, volume_l: volume, net_l: netL, net_kg: netKg, density };
  }

  /** DB.refs dagi o'zgarishlarni serverga yuboradi. */
  async function syncRefs() {
    notes.length = 0;
    const refs = DB.refs || {};

    // ---------- neftbazalar ----------
    const localBases = (refs.bases || []).map(txt).filter(Boolean);
    const serverBases = REF.depots.filter(d => d.is_active);
    for (const name of localBases) {
      if (serverBases.some(d => d.name === name)) continue;
      // Shu nomli baza avval arxivga olingan bo'lsa — qaytadan faollashtiramiz,
      // yangisini yaratmaymiz (kod takrorlanmasligi kerak).
      const archived = REF.depots.find(d => !d.is_active && d.name === name);
      if (archived) {
        await request(`/refs/depots/${archived.id}`, {
          method: 'PATCH', body: JSON.stringify({ is_active: true }),
        });
        continue;
      }
      await attempt(`"${name}" neftbazasi`, () =>
        request('/refs/depots', { method: 'POST', body: JSON.stringify({ name }) }));
    }
    for (const depot of serverBases) {
      if (localBases.includes(depot.name)) continue;
      try {
        await request(`/refs/depots/${depot.id}`, {
          method: 'PATCH', body: JSON.stringify({ is_active: false }),
        });
        notes.push(`"${depot.name}" arxivga olindi`);
      } catch (error) {
        notes.push(`"${depot.name}" arxivga olinmadi: ${error.message}`);
      }
    }
    // Yangi baza qo'shilgan bo'lishi mumkin — keyingi qadamlar uchun yangilaymiz
    REF.depots = (await request('/refs/depots')).data;

    // ---------- nomenklatura ----------
    // Mahsulot avval id bo'yicha, keyin nom + baza bo'yicha taniladi. Umumiy
    // (bazasiz) mahsulot hech qachon bazaga biriktirilmaydi; bazadan bazaga
    // ko'chirish faqat ikkala tomonda ham baza bo'lsa. Har bir so'rov alohida:
    // bitta rad javobi (masalan, boshqa baza — 403) qolganlarini to'xtatmaydi.
    const productCodes = new Set(REF.products.map(p => p.code_1c));
    const activeProducts = REF.products.filter(p => p.is_active !== false);
    const localNomen = (refs.nomenclature || []).filter(o => txt(o.name));
    const matched = new Set();
    for (const item of localNomen) {
      const name = txt(item.name);
      const depotId = item.base ? depotIdByName(item.base) : null;
      const existing = activeProducts.find(p => String(p.id) === String(item.id))
        || activeProducts.find(p => low(p.name) === low(name) && (p.depot_id === depotId || p.depot_id == null));
      if (existing) {
        matched.add(existing.id);
        const patch = {};
        if (low(existing.name) !== low(name)) patch.name = name;           // qayta nomlash
        if (depotId && existing.depot_id != null && existing.depot_id !== depotId) patch.depot_id = depotId;
        if (Object.keys(patch).length) {
          await attempt(`"${name}" nomenklaturasi`, () => request(`/refs/products/${existing.id}`, {
            method: 'PATCH', body: JSON.stringify(patch),
          }));
        }
        continue;
      }
      const archived = REF.products.find(p => p.is_active === false && low(p.name) === low(name)
        && (p.depot_id === depotId || p.depot_id == null));
      if (archived) {                      // arxivdan qaytaramiz (server: faqat admin)
        matched.add(archived.id);
        await attempt(`"${name}" nomenklaturasi`, () => request(`/refs/products/${archived.id}`, {
          method: 'PATCH', body: JSON.stringify({ is_active: true }),
        }));
        continue;
      }
      const added = await attempt(`"${name}" nomenklaturasi`, () =>
        request('/refs/products', {
          method: 'POST',
          body: JSON.stringify({
            code_1c: makeCode(name, productCodes), name,
            density: DEFAULT_DENSITY, depot_id: depotId,
          }),
        }));
      if (added) {
        notes.push(`"${name}" qo'shildi — zichlik ${DEFAULT_DENSITY} deb olindi, `
                   + `kerak bo'lsa o'zgartiring`);
      }
    }
    for (const product of activeProducts) {
      if (matched.has(product.id)) continue;
      const archivedOk = await attempt(`"${product.name}" nomenklaturasi`, () =>
        request(`/refs/products/${product.id}`, {
          method: 'PATCH', body: JSON.stringify({ is_active: false }),
        }));
      if (archivedOk) notes.push(`"${product.name}" arxivga olindi — eski hujjatlarda saqlanib qoladi`);
    }

    // ---------- kontragentlar ----------
    const cpCodes = new Set(REF.counterparties.map(c => c.code_1c));
    const activeCp = REF.counterparties.filter(c => c.is_active !== false);
    const localCp = (refs.contractors || []).filter(o => txt(o.name));
    for (const item of localCp) {
      const name = txt(item.name);
      const inn = txt(item.inn);
      const valid = /^[0-9]{9}$/.test(inn);
      if (inn && !valid) notes.push(`"${name}" STIRi 9 ta raqamdan iborat bo'lishi kerak — saqlanmadi`);
      const existing = activeCp.find(c => low(c.name) === low(name));
      if (existing) {
        if (valid && existing.inn !== inn) {
          await request(`/refs/counterparties/${existing.id}`, {
            method: 'PATCH', body: JSON.stringify({ inn }),
          });
        }
        continue;
      }
      const archivedCp = REF.counterparties.find(
        c => c.is_active === false && low(c.name) === low(name));
      if (archivedCp) {
        await request(`/refs/counterparties/${archivedCp.id}`, {
          method: 'PATCH',
          body: JSON.stringify(valid ? { is_active: true, inn } : { is_active: true }),
        });
        continue;
      }
      await attempt(`"${name}" kontragenti`, () =>
        request('/refs/counterparties', {
          method: 'POST',
          body: JSON.stringify({
            code_1c: makeCode(name, cpCodes), name,
            inn: valid ? inn : null, kind: 'mixed',
          }),
        }));
    }
    for (const cp of activeCp) {
      if (localCp.some(o => low(o.name) === low(cp.name))) continue;
      await request(`/refs/counterparties/${cp.id}`, {
        method: 'PATCH', body: JSON.stringify({ is_active: false }),
      });
      notes.push(`"${cp.name}" arxivga olindi`);
    }

    // ---------- rezervuarlar ----------
    const activeTanks = REF.tanks.filter(t => t.status === 'active');
    const localTanks = (refs.reservoirs || []).filter(o => txt(o.name));
    const freshProducts = (await request('/refs/products')).data;
    // Tutuq belgilari (' ʻ ’ `) har xil yozilishi mumkin — bir xil deb olinadi
    const norm = v => low(v).replace(/[\u2018\u2019\u02bb\u02bc`]/g, "'").replace(/\s+/g, ' ');
    // Nom bazalarda takrorlanishi mumkin: avval rezervuar bazasiniki, keyin
    // umumiy (bazasiz). Boshqa bazaning mahsuloti olinmaydi — server uni
    // baribir rad etadi (qaror S14).
    const productIdByName = (name, depotId) => {
      const same = freshProducts.filter(x => norm(x.name) === norm(name) && x.is_active !== false);
      const p = same.find(x => x.depot_id === depotId) || same.find(x => x.depot_id == null);
      return p ? p.id : null;
    };
    // Kalibrovka jadvalidagi o'lchovlar (nomi bo'yicha moslanadi)
    const calibByCode = {};
    ((refs.reservoirCalib || {}).main || []).forEach(rec => {
      calibByCode[txt(rec.number)] = rec;
    });

    for (const item of localTanks) {
      const code = txt(item.name);
      const depotId = depotIdByName(item.base);
      const capacity = Number(item.volume);
      const productId = item.product ? productIdByName(item.product, depotId) : null;
      if (item.product && !productId) {
        // Avval jimgina o'tkazib yuborilardi va maydon yana bo'sh bo'lib qolardi
        notes.push(`"${code}": "${item.product}" nomenklaturada topilmadi — mahsulot biriktirilmadi`);
      }
      // Rezervuar kodi faqat baza ichida noyob — bazasi bilan qidiramiz
      const existing = activeTanks.find(t => t.code === code && t.depot_id === depotId)
                    || activeTanks.find(t => t.code === code && depotId == null);
      const calib = calibByCode[code];

      if (existing) {
        const patch = {};
        if (capacity > 0 && Number(existing.capacity_l) !== capacity) patch.capacity_l = capacity;
        if (txt(item.kind) && existing.kind !== txt(item.kind)) patch.kind = txt(item.kind);
        // Nom o'zgarmagan bo'lsa mahsulotga tegmaymiz: bir xil nomli mahsulot
        // bir nechta bazada bo'lishi mumkin va id bo'yicha "farq" ko'rinib,
        // o'zgarishsiz saqlashda ham PATCH ketib qolardi.
        if (productId && existing.product_id !== productId
            && norm(existing.product || '') !== norm(item.product)) patch.product_id = productId;

        // O'lchov o'zgargan bo'lsa serverga yuboramiz: server qoldiqni
        // shu qiymatdan boshlab qayta hisoblaydi.
        const m = measurementPatch(existing, calib);
        if (m) patch.measurement = m;
        if (calib && txt(calib.capacity) && existing.capacity_label !== txt(calib.capacity)) {
          patch.capacity_label = txt(calib.capacity);
        }

        if (Object.keys(patch).length) {
          await attempt(`"${code}" rezervuari`, () =>
            request(`/refs/tanks/${existing.id}`, {
              method: 'PATCH', body: JSON.stringify(patch),
            }));
        }
        continue;
      }
      const archivedTank = REF.tanks.find(t => t.status !== 'active' && t.code === code);
      if (archivedTank) {                  // arxivdan qaytaramiz
        const patch = { status: 'active' };
        if (capacity > 0) patch.capacity_l = capacity;
        if (txt(item.kind)) patch.kind = txt(item.kind);
        if (productId) patch.product_id = productId;
        await request(`/refs/tanks/${archivedTank.id}`, {
          method: 'PATCH', body: JSON.stringify(patch),
        });
        continue;
      }
      if (!depotId) { notes.push(`"${code}" uchun "${item.base}" neftbazasi topilmadi`); continue; }
      if (!Number.isFinite(capacity) || capacity <= 0) {
        notes.push(`"${code}" sig'imi ko'rsatilmagan`); continue;
      }
      const created = await attempt(`"${code}" rezervuari`, () =>
        request('/refs/tanks', {
          method: 'POST',
          body: JSON.stringify({
            code, capacity_l: capacity, depot_id: depotId,
            kind: txt(item.kind) || null, product_id: productId,
            capacity_label: calib ? (txt(calib.capacity) || null) : null,
          }),
        }));
      // Yangi rezervuarning o'lchovini alohida yuboramiz
      if (created && calib) {
        const fresh = (await request('/refs/tanks')).data.find(t => t.code === code);
        const m = fresh ? measurementPatch(fresh, calib) : null;
        if (m) {
          await attempt(`"${code}" o'lchovi`, () =>
            request(`/refs/tanks/${fresh.id}`, {
              method: 'PATCH', body: JSON.stringify({ measurement: m }),
            }));
        }
      }
    }
    for (const tank of activeTanks) {
      // Shu kod boshqa bazada ham bo'lishi mumkin — baza ham solishtiriladi
      if (localTanks.some(o => txt(o.name) === tank.code
          && [tank.depot_id, null].includes(depotIdByName(o.base)))) continue;
      await request(`/refs/tanks/${tank.id}`, {
        method: 'PATCH', body: JSON.stringify({ status: 'decommissioned' }),
      });
      notes.push(`"${tank.code}" arxivga olindi`);
    }

    // ---------- oddiy matnli ro'yxatlar ----------
    for (const [tab, kind] of Object.entries(FLAT_LOOKUPS)) {
      const local = (refs[tab] || []).map(txt).filter(Boolean);
      const server = REF.lookups.filter(l => l.kind === kind);
      for (const value of local) {
        if (server.some(l => l.value === value)) continue;
        await request('/refs/lookups', {
          method: 'POST', body: JSON.stringify({ kind, value }),
        });
      }
      for (const row of server) {
        if (local.includes(row.value)) continue;
        await request(`/refs/lookups/${row.id}`, { method: 'DELETE' });
      }
    }

    // ---------- obyektli ro'yxatlar (avto, pritsep, tashkilot) ----------
    for (const [tab, def] of Object.entries(OBJECT_LOOKUPS)) {
      const local = (refs[tab] || [])
        .map(o => ({ value: txt(o[def.key]), note: txt(o[def.extra]) }))
        .filter(o => o.value);
      const server = REF.lookups.filter(l => l.kind === def.kind);

      for (const item of local) {
        const existing = server.find(l => l.value === item.value);
        if (existing) {
          if ((existing.note || '') === item.note) continue;
          // Lookup uchun PATCH yo'q: eskisini o'chirib, yangisini yozamiz
          await request(`/refs/lookups/${existing.id}`, { method: 'DELETE' });
        }
        await request('/refs/lookups', {
          method: 'POST',
          body: JSON.stringify({ kind: def.kind, value: item.value, note: item.note || null }),
        });
      }
      for (const row of server) {
        if (local.some(o => o.value === row.value)) continue;
        await request(`/refs/lookups/${row.id}`, { method: 'DELETE' });
      }
    }

    // ---------- me'yoriy yo'qotish ----------
    // Mahsulot nomi bazalarda takrorlanishi mumkin: avval shu bazaniki,
    // bo'lmasa umumiy (bazasiz) mahsulot olinadi (qaror S14).
    const normProduct = (name, depotId) => {
      const same = freshProducts.filter(p => low(p.name) === low(name));
      return same.find(p => p.depot_id === depotId) || same.find(p => p.depot_id == null) || null;
    };
    const localNorms = refs.normPotr || [];
    for (const item of localNorms) {
      const depotId = depotIdByName(item.base);
      const product = normProduct(item.nomenclature, depotId);
      if (!product) { notes.push(`Me'yor uchun "${item.nomenclature}" topilmadi`); continue; }
      const percent = Number(item.percent);
      if (!Number.isFinite(percent)) continue;
      // O'zgarmagan me'yor qayta yuborilmaydi. Avval har saqlashda (masalan,
      // rezervuar arxivlanganda ham) barcha me'yorlar qayta yozilardi va
      // audit jurnalida keraksiz "o'zgardi" yozuvlari to'planardi.
      const same = depotId != null && (REF.norms || []).some(n =>
        n.product_id === product.id && n.depot_id === depotId && Number(n.percent) === percent);
      if (same) continue;
      await attempt(`Me'yor "${item.nomenclature}"`, () => request('/refs/loss-norms', {
        method: 'PUT',
        body: JSON.stringify({ product_id: product.id, percent, depot_id: depotId }),
      }));
    }
    // T6: ro'yxatdan olib tashlangan me'yor serverda arxivlanadi. Avval
    // DELETE yuborilmasdi — o'chirilgan me'yor keyingi yuklashda qaytib chiqardi.
    for (const n of (REF.norms || [])) {
      // Mahsulot id bo'yicha solishtiriladi: nomenklatura shu saqlashda qayta
      // nomlangan bo'lsa ham me'yor "yo'qolgan" deb arxivlanib ketmaydi.
      const kept = localNorms.some(item => {
        const depotId = depotIdByName(item.base);
        const product = normProduct(item.nomenclature, depotId);
        return depotId === n.depot_id && product && product.id === n.product_id;
      });
      if (kept) continue;
      await attempt(`Me'yor "${n.product}"`, () =>
        request(`/refs/loss-norms/${n.id}`, { method: 'DELETE' }));
    }
  }

  /* ====================================================================
     T1: Arxiv bo'limi (faqat administrator).
     Arxivlash = soft delete: yozuv o'chirilmaydi. "Tiklash" uni O'SHA id
     bilan qaytaradi — hujjatlar, harakatlar va boshqa bog'lanishlar
     saqlanadi. Konflikt bo'lsa (ota yozuv arxivda, nom band) server 409
     va sababini qaytaradi — u shu yerda ko'rsatiladi.
     ==================================================================== */
  const ARCHIVE_KINDS = [
    ['', 'Barcha turlar'], ['products', 'Nomenklatura'], ['counterparties', 'Kontragentlar'],
    ['tanks', 'Rezervuarlar'], ['loss_norms', "Me'yoriy yo'qotish"], ['lookups', "Ro'yxat qiymatlari"],
    ['depots', 'Neftbazalar'], ['users', 'Foydalanuvchilar'],
  ];
  let ARCHIVE_KIND = '';
  let ARCHIVE_ROWS = null;       // null — hali yuklanmagan
  let ARCHIVE_ERROR = '';
  let ARCHIVE_SEARCH = '';

  async function loadArchive() {
    ARCHIVE_ERROR = '';
    try {
      const q = ARCHIVE_KIND ? `?kind=${encodeURIComponent(ARCHIVE_KIND)}` : '';
      ARCHIVE_ROWS = (await request('/archive' + q)).data;
    } catch (e) {
      ARCHIVE_ROWS = [];
      ARCHIVE_ERROR = e.message || String(e);
    }
    if (typeof REF_TAB !== 'undefined' && REF_TAB === 'archive') renderRoute();
  }

  function archiveDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return isNaN(d) ? '—' : d.toLocaleString('uz-UZ', { dateStyle: 'short', timeStyle: 'short' });
  }

  window.renderArchivePage = function () {
    if (!isAdmin()) return '';
    if (ARCHIVE_ROWS === null) { loadArchive(); }
    const kinds = ARCHIVE_KINDS.map(([k, l]) =>
      `<option value="${k}"${k === ARCHIVE_KIND ? ' selected' : ''}>${esc(l)}</option>`).join('');
    const q = ARCHIVE_SEARCH.trim().toLowerCase();
    const rows = (ARCHIVE_ROWS || []).filter(r => !q
      || [r.name, r.details, r.depot, r.kind_label].some(v => String(v || '').toLowerCase().includes(q)));
    const body = ARCHIVE_ROWS === null
      ? `<div class="hint" style="padding:14px;">Yuklanmoqda…</div>`
      : ARCHIVE_ERROR
        ? `<div class="hint" style="padding:14px;color:var(--danger);">${esc(ARCHIVE_ERROR)}</div>`
        : rows.length ? `<div class="tablewrap"><table class="datatable" id="archive_table">
            <thead><tr><th>Turi</th><th>Nomi</th><th>Tafsilot</th><th>Neftbaza</th><th>Oxirgi o'zgarish</th><th></th></tr></thead>
            <tbody>${rows.map(r => `<tr data-kind="${esc(r.kind)}" data-id="${r.id}">
              <td>${esc(r.kind_label)}</td><td>${esc(r.name)}</td><td>${esc(r.details || '—')}</td>
              <td>${esc(r.depot || '—')}</td><td>${archiveDate(r.changed_at)}</td>
              <td style="width:1%;white-space:nowrap;"><button class="btn sm" onclick="restoreArchived('${esc(r.kind)}', ${r.id})">Tiklash</button></td>
            </tr>`).join('')}</tbody></table></div>`
          : emptyBlock();
    return `
    <div class="card">
      <div class="cardhead"><div><h2>${ICON_BOX} Arxiv</h2>
        <div class="sub">Arxivga olingan yozuvlar. Tiklangan yozuv avvalgi raqami va barcha bog'lanishlari bilan qaytadi.</div></div></div>
      <div class="fieldgrid" style="grid-template-columns:240px 1fr auto;">
        <div class="field"><label>Turi</label><select id="archive_kind" onchange="setArchiveKind(this.value)">${kinds}</select></div>
        <div class="field"><label>Qidiruv</label><input type="text" id="archive_search" value="${esc(ARCHIVE_SEARCH)}" placeholder="Nomi, kodi, neftbaza…" oninput="setArchiveSearch(this.value)"></div>
        <div class="field"><label>&nbsp;</label><button class="btn" onclick="reloadArchive()">Yangilash</button></div>
      </div>
      <div class="hint" style="margin:6px 0 10px;">Jami: <b id="archive_count">${rows.length}</b></div>
      ${body}
    </div>`;
  };

  window.setArchiveKind = function (kind) { ARCHIVE_KIND = kind; ARCHIVE_ROWS = null; renderRoute(); };
  window.reloadArchive = function () { ARCHIVE_ROWS = null; renderRoute(); };
  window.setArchiveSearch = function (value) {
    ARCHIVE_SEARCH = value;
    const pos = document.getElementById('archive_search')?.selectionStart;
    renderRoute();
    const el = document.getElementById('archive_search');
    if (el) { el.focus(); if (pos != null) el.setSelectionRange(pos, pos); }
  };

  window.restoreArchived = function (kind, id) {
    const row = (ARCHIVE_ROWS || []).find(r => r.kind === kind && r.id === id);
    if (!row) return;
    askConfirm(`${row.kind_label} "${row.name}" arxivdan tiklansinmi? `
      + `Yozuv avvalgi raqami va barcha bog'lanishlari bilan qaytadi.`, async function () {
      try {
        await request(`/archive/${kind}/${id}/restore`, { method: 'POST' });
        toast(`"${row.name}" tiklandi`, 'ok');
        // Ma'lumotnomalar va ro'yxatlar yangilanadi — tiklangan yozuv darhol ko'rinadi
        await loadRefs();
        applyRefsToDB();
        ARCHIVE_ROWS = null;
        renderRoute();
      } catch (e) {
        toast(e.message || String(e), 'danger');
      }
    }, 'Tiklash');
  };

  /* Saqlash. Hujjatlar serverda yoziladi, spravochniklar ham serverga
     yuboriladi. Qolgan qismlar (boshlang'ich qoldiqlar, rezervuar
     kalibrovkasi, tashkilotlar) hali API da yo'q — ular oldingidek
     brauzerda saqlanadi, shuning uchun hech bir ekran ishdan chiqmaydi. */
  const protoPersist = window.persist;

  window.persist = async function persist(part) {
    if (part === 'docs') return;                 // serverda allaqachon yozilgan

    if (part === 'refs' && token() && !loading) {
      // Bitta yozuvdagi xato qolganlarini to'xtatmasligi kerak, va eng
      // muhimi — saqlanmagan yozuv ekranda "saqlangan"dek qolib ketmasin.
      // Shuning uchun xato bo'lsa ham ro'yxatlar serverdan qayta o'qiladi.
      try {
        await syncRefs();
      } catch (error) {
        notes.push('Saqlashda xato: ' + error.message);
      }
      try {
        await loadRefs();
        applyRefsToDB();
      } catch (error) {
        notes.push("Serverdan o'qib bo'lmadi: " + error.message);
      }
      showNotes();
      // Tashkilotlar va kalibrovka kabi API da yo'q qismlar uchun zaxira nusxa
      if (typeof protoPersist === 'function') await protoPersist(part);
      return;
    }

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
    // Rezervuar tanlangan, lekin unga mahsulot biriktirilmagan — tushunarli xabar
    if (obj.reservoir && 'nomenclature' in obj && !obj.nomenclature) {
      toast("Rezervuarga mahsulot biriktirilmagan. Avval Ma'lumotnomalar - Rezervuarlar "
            + "bo'limida mahsulot biriktiring", 'danger');
      return;
    }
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
        const reopened = reopenedShiftForNewDoc();
        if (reopened) body.shift_id = reopened;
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
    const rec = DB.docs[docType].find(d => d.id === String(id));
    if (!rec) { toast('Hujjat topilmadi — sahifani yangilang', 'danger'); return; }
    if (rec.status === 'posted') {
      toast("O'tkazma qilingan hujjat o'chirilmaydi — u qoldiqqa yozilgan. "
            + "Xato bo'lsa, administratorga murojaat qiling", 'danger');
      return;
    }
    if (rec.status === 'pending_approval') {
      toast("Hujjat administrator tasdig'ini kutmoqda — uni administrator rad etadi", 'danger');
      return;
    }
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
      // Rol serverdan keladi: prototipda operator "user" deb ataladi
      CURRENT_ROLE = me.role === 'admin' ? 'admin'
                   : me.role === 'guest' ? 'guest' : 'user';
      CURRENT_USER = CURRENT_ROLE === 'user'
        ? { username: me.login, fullName: me.full_name, assignedBase: '' }
        : null;
      await window.loadDB();
      assignUserBase(me);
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

  /* Rezervuar -> mahsulot bog'lanishi (T9B) prototipning o'zida:
     index.html dagi nomenclatureOptionsHtml / onDocReservoirChange.
     Avval bu yerda ikkinchi nusxasi bor edi — bitta qoida bitta joyda. */

  /* =======================================================================
     Smena moduli
     -----------------------------------------------------------------------
     Prototip smenani brauzer xotirasida saqlardi: bitta umumiy smena,
     bazasiz, shaxsiy parol brauzerda tekshirilardi. Endi hammasi serverda:

       * smena bazaga bog'langan — operator ochishda bazani tanlaydi;
       * shaxsiy parol serverda tekshiriladi;
       * operatorda bir vaqtda bitta ochiq smena bo'ladi (server qoidasi);
       * administratorning vaqtincha ochib berishi serverda saqlanadi va
         muddati tugagach o'z-o'zidan qulflanadi.

     Prototip funksiyalarining nomi va chaqirilish tartibi o'zgarmaydi —
     faqat ichi serverga ulanadi, shuning uchun index.html ga tegilmaydi.
     ======================================================================= */

  //: /auth/me javobi: id, rol va bazalar. Smenaning "o'zimniki"ligini aniqlash uchun.
  let ME = null;
  /** Joriy foydalanuvchi id si (index.html dagi canEditDoc uchun, S15) */
  window.currentUserId = () => (ME ? ME.id : null);

  function depotNameById(id) {
    return (REF.depots.find(d => d.id === id) || {}).name || '';
  }

  /** Operatorning ishchi bazasi: ochiq smenasi bo'lsa — o'sha baza,
   *  bo'lmasa asosiy baza. Boshqaruv paneli rezervuarlarni shu baza
   *  bo'yicha ko'rsatadi: B bazada smena ochgan operator B ni ko'radi. */
  function syncWorkBase() {
    if (!CURRENT_USER) return;
    const shift = window.getOpenShift();
    CURRENT_USER.assignedBase = (shift && shift.base) || CURRENT_USER.primaryBase || '';
  }

  /** Hozirgi foydalanuvchining ochiq smenasi.
   *
   *  Avval bu "istalgan ochiq smena" edi — bazalar ko'p bo'lganda boshqa
   *  bazadagi begona smena "faol" ko'rinib qolardi. Endi faqat o'zi ochgan
   *  smena: smena shaxsiy javobgarlik, boshqa operatorning smenasida
   *  ishlash uchun u avval yopishi kerak.
   *  Administrator navbatchi emas — unga eng so'nggi ochiq smena
   *  kuzatuv uchun ko'rsatiladi. */
  window.getOpenShift = function getOpenShift() {
    const open = (DB.shifts || []).filter(s => s.closedAt === null);
    const myId = ME && ME.id;
    const own = open.find(s => s.openedById === myId);
    if (own) return own;
    if (CURRENT_ROLE === 'admin') return open[0] || null;
    return null;
  };

  /** Hujjat qaysi smenaga yoziladi.
   *  Operator administrator ochib bergan smenaga "kirgan" bo'lsa — o'sha
   *  smena (u aynan shuni tanladi). Aks holda o'zining ochiq smenasi.
   *  Prototipda ochiq smena doim ustun edi va "kirish" tugmasi ochiq smena
   *  bor paytda ishlamasdi. */
  window.effectiveShiftId = function effectiveShiftId() {
    if (REOPENED_SHIFT_ID) {
      const s = (DB.shifts || []).find(x => x.id === REOPENED_SHIFT_ID);
      if (s && isShiftUnlocked(s)) return s.id;
    }
    const open = window.getOpenShift();
    return open ? open.id : null;
  };

  /** Smena ochish: baza + shaxsiy parol serverda tekshiriladi.
   *  F.I.Sh maydoni ko'rsatish uchun qoladi — smena kirgan foydalanuvchi
   *  nomidan ochiladi, boshqa ism yozib bo'lmaydi. */
  window.openShift = async function openShift(fullName, shiftPassword) {
    const sel = document.getElementById('shift_depot');
    const depotId = sel && sel.value ? Number(sel.value) : null;
    if (sel && !depotId) { toast('Neftbazani tanlang', 'danger'); return false; }
    if (!/^\d{5}$/.test(String(shiftPassword || ''))) {
      toast("Shaxsiy parol 5 ta raqamdan iborat", 'danger');
      return false;
    }
    try {
      const { data } = await request('/shifts/open', {
        method: 'POST',
        body: JSON.stringify({ depot_id: depotId, shift_password: shiftPassword }),
      });
      REOPENED_SHIFT_ID = null;
      await loadShifts();
      syncWorkBase();
      toast(`${data.shift_id}-Smena ochildi — ${data.depot_name}`);
      return true;
    } catch (error) {
      toast(error.message, 'danger');
      return false;
    }
  };

  window.closeCurrentShift = async function closeCurrentShift() {
    const shift = window.getOpenShift();
    if (!shift) return;
    try {
      await request(`/shifts/close?depot_id=${shift.depotId}`, {
        method: 'POST', body: JSON.stringify({}),
      });
      toast(`${shift.number}-Smena yopildi`);
    } catch (error) {
      toast(error.message, 'danger');    // masalan, tugallanmagan hujjat qolgan
    }
    await window.loadDB();               // hujjatlar qulflangani ham ko'rinsin
    syncWorkBase();
  };

  /** Tasdiq oynasi prototipda "Ha, o'chirish" deb chiqardi — smena
   *  o'chirilmaydi, yopiladi. */
  window.confirmCloseShift = function confirmCloseShift() {
    askConfirm("Smenani yopmoqchimisiz? Yopilgandan so'ng ma'lumotlar admin ruxsatisiz o'zgartirilmaydi.",
      async function () { await window.closeCurrentShift(); renderRoute(); },
      'Ha, yopish');
  };

  /** Administrator: yopilgan smenani belgilangan daqiqaga ochib berish. */
  window.unlockShiftFor = async function unlockShiftFor(id, minutes) {
    const shiftId = Number(id);
    const mins = Math.max(1, Math.round(Number(minutes) || 60));
    try {
      await request(`/shifts/${shiftId}/unlock`, {
        method: 'POST', body: JSON.stringify({ minutes: mins }),
      });
      toast(`${shiftId}-Smena ${mins} daqiqaga tahrirlashga ochildi`);
    } catch (error) { toast(error.message, 'danger'); }
    await loadShifts();
    renderRoute();
  };

  /** Administrator: ochib berilgan smenani muddatidan oldin qulflash. */
  window.toggleShiftLock = async function toggleShiftLock(id) {
    const shiftId = Number(id);
    try {
      const { data } = await request(`/shifts/${shiftId}/lock`, {
        method: 'POST', body: JSON.stringify({}),
      });
      toast(data.documents_unfinished
        ? `Smena qulflandi. Unda ${data.documents_unfinished} ta tugallanmagan hujjat qoldi`
        : 'Smena qulflandi');
    } catch (error) { toast(error.message, 'danger'); }
    await loadShifts();
    renderRoute();
  };

  /** Ochib berilgan smenaga "kirish". Tanlovdan id matn bo'lib keladi —
   *  serverdagi id esa son, shuning uchun songa o'giriladi. */
  window.enterReopenedShift = function enterReopenedShift(id) {
    const shiftId = Number(id);
    const s = (DB.shifts || []).find(x => x.id === shiftId);
    if (!s || !isShiftUnlocked(s)) {
      toast('Bu smenaga kirish muddati tugagan', 'danger');
      renderRoute();
      return;
    }
    REOPENED_SHIFT_ID = shiftId;
    toast(`${s.number}-Smenaga kirdingiz (${s.base}) — unutilgan hujjatni kiritishingiz mumkin`);
    renderRoute();
  };

  /** Smena ochish formasiga "Neftbaza" tanlovi qo'shiladi.
   *  Prototip formasi F.I.Sh va paroldan iborat; tanlov shu ikkisi oldiga
   *  qo'yiladi. Operatorning bazalari serverdagi biriktiruvdan olinadi. */
  const protoRenderShiftWidget = window.renderShiftWidget;

  window.renderShiftWidget = function renderShiftWidget() {
    const html = protoRenderShiftWidget();
    const anchor = '<div class="field"><label>F.I.Sh</label>';
    if (!html.includes(anchor) || !ME) return html;

    const ids = (ME.depot_ids && ME.depot_ids.length)
      ? ME.depot_ids : (ME.depot_id ? [ME.depot_id] : []);
    const preferred = REF.depots.find(d => d.name === (CURRENT_USER && CURRENT_USER.assignedBase));
    const options = ids
      .map(id => ({ id, name: depotNameById(id) }))
      .filter(d => d.name)
      .map(d => `<option value="${d.id}" ${preferred && preferred.id === d.id ? 'selected' : ''}>`
              + `${esc(d.name)}</option>`)
      .join('');
    const field = `<div class="field"><label>Neftbaza</label>`
      + `<select id="shift_depot">${options || '<option value="">— biriktirilmagan —</option>'}</select></div>`;
    // F.I.Sh faqat ko'rsatiladi: smena kirgan foydalanuvchi nomidan ochiladi
    return html.replace(anchor, field + anchor)
               .replace('id="shift_fullname"', 'id="shift_fullname" readonly');
  };

  /** Ochib berilgan smenaga hujjat yozilganda server qaysi smena ekanini
   *  bilishi kerak — aks holda u bazaning ochiq smenasini tanlaydi. */
  function reopenedShiftForNewDoc() {
    if (!REOPENED_SHIFT_ID) return null;
    const s = (DB.shifts || []).find(x => x.id === REOPENED_SHIFT_ID);
    return s && isShiftUnlocked(s) ? s.id : null;
  }

  /* =======================================================================
     Tugallanmagan hujjatlar: o'tkazma kutayotgan va tasdiq kutayotgan
     -----------------------------------------------------------------------
     Serverda hujjat ikki bosqichda o'tadi: saqlash (qoralama) va o'tkazma.
     Prototipda o'tkazma bosqichi yo'q edi, shuning uchun saqlangan hujjatlar
     qoralama bo'lib qolib, smenani yopishga yo'l qo'ymasdi va operator
     qaysi hujjat to'xtab turganini ko'ra olmasdi.

     Boshqaruv paneliga "Tugallanmagan hujjatlar" kartochkasi qo'shiladi:
       * qoralama        → muallif "O'tkazma" bosadi;
       * yuk yo'lda      → avval fakt kiritiladi ("Ochish");
       * tasdiq kutmoqda → sababi ko'rinadi, administrator "Tasdiqlash"
                           yoki "Rad etish" bosadi (rad etilgan hujjat
                           bekor qilinadi).
     ======================================================================= */

  const UNFINISHED = ['draft', 'pending_approval'];

  function findDoc(docType, id) {
    return (DB.docs[docType] || []).find(d => d.id === String(id)) || null;
  }

  /** Kartochkada kim nimani ko'radi (T4):
   *   operator — o'z qoralamalari va tasdiq kutayotganlari (boshqalarnikini
   *              server umuman bermaydi);
   *   admin    — barcha tasdiq kutayotganlar va o'z qoralamalari. Boshqalarning
   *              oddiy qoralamalari kartochkada yo'q, jurnalda bor (qaror S5). */
  function showInCard(doc) {
    if (!UNFINISHED.includes(doc.status)) return false;
    if (!isAdmin() || doc.status === 'pending_approval') return true;
    return !!ME && (doc.createdById != null ? doc.createdById === ME.id : doc.createdBy === ME.full_name);
  }

  /** Barcha turlardagi tugallanmagan hujjatlar, yangisi yuqorida. */
  function unfinishedDocs() {
    const list = [];
    Object.keys(OPERATION_BY_TYPE).forEach(docType => {
      (DB.docs[docType] || []).forEach(d => {
        if (showInCard(d)) list.push({ docType, doc: d });
      });
    });
    // Tasdiq kutayotganlar birinchi — ular boshqa odamning qarorini talab qiladi
    list.sort((a, b) =>
      (a.doc.status === 'pending_approval' ? 0 : 1) - (b.doc.status === 'pending_approval' ? 0 : 1)
      || (b.doc.createdAt || 0) - (a.doc.createdAt || 0));
    return list;
  }

  /** Hujjatning holati: [yorliq matni, tag rangi, izoh]. */
  function unfinishedState(doc) {
    if (doc.status === 'pending_approval') {
      return ["Tasdiq kutmoqda", 'out', "Administrator qarori kerak"];
    }
    if (doc.cargoApi === 'on_road') {
      return ["Yuk yo'lda", 'mid', "Yetib kelgach, faktni kiritib o'tkazma qiling"];
    }
    if (doc.rejectionReason) {
      return ["Rad etildi", 'out', "Tuzatib, qayta o'tkazma qiling yoki bekor qiling"];
    }
    return ["O'tkazma kutmoqda", 'mid', "Tekshirib, o'tkazma qiling"];
  }

  /** Hujjat boshqa birovniki (operator uchun) — S15: o'z smenasida ko'radi, tegolmaydi */
  function foreignDoc(doc) {
    return !isAdmin() && !!ME && doc.createdById != null && doc.createdById !== ME.id;
  }

  function unfinishedActions(docType, doc) {
    if (isGuest()) return '';
    if (foreignDoc(doc)) {
      return `<span class="hint" style="white-space:normal;">${ICON_LOCK} Muallif yoki administrator hal qiladi</span>`;
    }
    // Operator faqat o'z smenasidagi (yoki ochib berilgan smenadagi) hujjat
    // bilan ishlaydi — jurnaldagi tahrirlash tugmasi bilan bir xil qoida
    if (!canEditDoc(doc)) {
      return `<span class="hint">${ICON_LOCK} Smena egasi yoki administrator</span>`;
    }
    const args = `'${docType}','${doc.id}'`;
    const open = `<button class="btn sm" onclick="openDocForEdit(${args})">Ochish</button>`;
    if (doc.status === 'pending_approval') {
      if (isAdmin()) {
        return `<button class="btn sm primary" onclick="decideDoc(${args},'approved')">Tasdiqlash</button>
                <button class="btn sm danger" onclick="decideDoc(${args},'rejected')">Rad etish</button>`;
      }
      return open;   // operator hujjatni tuzatsa, u qayta qoralamaga o'tadi
    }
    if (doc.cargoApi === 'on_road') return open;
    return `<button class="btn sm primary" onclick="postDoc(${args})">O'tkazma</button>${open}`;
  }

  function renderUnfinishedCard() {
    const items = unfinishedDocs();
    if (!items.length) return '';
    const pending = items.filter(i => i.doc.status === 'pending_approval').length;
    const drafts = items.length - pending;

    const rows = items.map(({ docType, doc }) => {
      const cfg = DOC_TYPES[docType];
      const [label, tone, hint] = unfinishedState(doc);
      const reasons = (doc.approvalReasons || []).length
        ? `<div class="hint" style="margin-top:4px;white-space:normal;">${doc.approvalReasons.map(esc).join('<br>')}</div>`
        : (doc.status === 'pending_approval'
            ? `<div class="hint" style="margin-top:4px;">Sababi saqlanmagan (eski hujjat)</div>`
            : (doc.rejectionReason
                ? `<div class="hint" style="margin-top:4px;white-space:normal;color:var(--danger);">Administrator: ${esc(doc.rejectionReason)}</div>`
                : ''));
      // data-doc-id — serverdagi yagona id: hujjat raqami bazalar orasida takrorlanishi mumkin
      return `<tr data-doc-id="${esc(String(doc.serverId || ''))}">
        <td><div style="white-space:nowrap;font-family:var(--font-mono);">${esc(doc.docNumber || '—')}</div>
            <div class="hint">${esc(TYPE_LABELS[docType] || docType)} · ${fmtDate(doc.opDate)}</div></td>
        <td>${esc(doc.base || '—')}</td>
        <td>${esc(doc.nomenclature || '—')}</td>
        <td class="num">${fmt(num(doc[cfg.qtyField]), 0)}</td>
        <td>${doc.shiftId ? `<span class="badge-num">${esc(String(doc.shiftId))}-Smena</span>` : '—'}</td>
        <td>${esc(doc.createdBy || '—')}</td>
        <td style="min-width:170px;max-width:260px;"><span class="tag ${tone}" title="${esc(hint)}">${esc(label)}</span>${reasons}</td>
        <td><div style="display:flex;flex-direction:column;gap:6px;align-items:stretch;min-width:104px;">${unfinishedActions(docType, doc)}</div></td>
      </tr>`;
    }).join('');

    const who = isAdmin()
      ? "Tasdiq kutayotgan hujjatlar bo'yicha qaror qiling."
      : "Smena yopilishi uchun har biri o'tkazma qilinishi yoki bekor qilinishi kerak.";
    return `
      <div class="card" id="unfinished_card" style="margin-bottom:16px;">
        <div class="cardhead"><div>
          <h2>${ICON_CLOCK} Tugallanmagan hujjatlar</h2>
          <div class="sub">O'tkazma kutmoqda: <b>${drafts}</b> &nbsp;·&nbsp; Tasdiq kutmoqda: <b>${pending}</b> &nbsp;·&nbsp; ${who}</div>
        </div></div>
        <div class="tablewrap"><table class="datatable">
          <thead><tr><th>Hujjat</th><th>Baza</th><th>Nomenklatura</th>
            <th>Kg</th><th>Smena</th><th>Muallif</th><th>Holat</th><th></th></tr></thead>
          <tbody>${rows}</tbody>
        </table></div>
      </div>`;
  }

  /** Kartochka boshqaruv panelida statistik kartalar va jadvallar orasiga qo'yiladi. */
  const protoRenderDashboard = window.renderDashboard;
  window.renderDashboard = function renderDashboard() {
    const html = protoRenderDashboard();
    const card = renderUnfinishedCard();
    const anchor = '<div class="dashgrid">';
    if (!card) return html;
    return html.includes(anchor) ? html.replace(anchor, card + anchor) : card + html;
  };
  // ROUTES jadvali eski funksiyani ushlab qolgan — uni ham almashtiramiz
  if (typeof ROUTES === 'object' && ROUTES['/'] === protoRenderDashboard) {
    ROUTES['/'] = window.renderDashboard;
  }

  /** Hujjatni o'z sahifasida tahrirlash formasida ochadi. */
  window.openDocForEdit = function openDocForEdit(docType, id) {
    const doc = findDoc(docType, id);
    if (!doc) { toast('Hujjat topilmadi — sahifani yangilang', 'danger'); return; }
    navigate('/' + docType);
    editDoc(docType, doc.id);
  };

  /** Qoralamani o'tkazma qiladi. Shubhali bo'lsa server uni tasdiqqa yuboradi. */
  window.postDoc = async function postDoc(docType, id) {
    const doc = findDoc(docType, id);
    if (!doc) { toast('Hujjat topilmadi — sahifani yangilang', 'danger'); return; }
    try {
      const { status, data } = await request(`/documents/${doc.serverId}/post`, { method: 'POST' });
      if (status === 202) {
        toast(`${data.number}: tizim shubhali deb topdi — administrator tasdig'iga yuborildi. `
              + (data.reasons || []).join('; '), 'danger');
      } else {
        toast(`${data.number} o'tkazma qilindi`);
        (data.warnings || []).forEach(w => toast(w, 'danger'));   // masalan, dalolatnoma kerak
      }
    } catch (error) { toast(error.message, 'danger'); }
    await window.loadDB();
    renderRoute();
  };

  /** Administrator qarori: approved — o'tkazma; rejected — muallifga qoralama
   *  bo'lib qaytadi (qaror S4). */
  window.decideDoc = async function decideDoc(docType, id, decision) {
    const doc = findDoc(docType, id);
    if (!doc) { toast('Hujjat topilmadi — sahifani yangilang', 'danger'); return; }
    const question = decision === 'approved'
      ? `${doc.docNumber} — tasdiqlash sababi (kamida 5 belgi):`
      : `${doc.docNumber} — rad etish sababi (kamida 5 belgi). Hujjat operatorga qoralama bo'lib qaytadi:`;
    const reason = prompt(question);
    if (reason === null) return;
    if (reason.trim().length < 5) { toast('Sabab juda qisqa', 'danger'); return; }
    try {
      await request(`/documents/${doc.serverId}/approval`, {
        method: 'POST', body: JSON.stringify({ decision, reason: reason.trim() }),
      });
      toast(decision === 'approved'
        ? `${doc.docNumber} tasdiqlandi va o'tkazma qilindi`
        : `${doc.docNumber} rad etildi — operatorga qaytarildi`, decision === 'approved' ? 'ok' : 'danger');
    } catch (error) { toast(error.message, 'danger'); }
    await window.loadDB();
    renderRoute();
  };

  /* ------------------------------------------------------ sessiyani tiklash
     Sahifa yangilanganda qayta login so'ralmasligi uchun: token saqlanadi va
     oxirgi faollikdan keyin IDLE_MINUTES davomida amal qiladi. Har so'rov
     vaqtni yangilaydi, ya'ni ishlab turganda sessiya uzilmaydi. Muddat
     o'tgach yoki "Chiqish" bosilganda token o'chiriladi.                    */

  /** Foydalanuvchining bazasini serverdagi biriktiruvdan oladi.
   *  Avval ro'yxatdagi birinchi baza olinardi — bu ekran bilan serverni
   *  bir-biriga qarama-qarshi qo'yardi. */
  function assignUserBase(me) {
    ME = me || null;
    if (!CURRENT_USER) return;
    const own = REF.depots.find(d => d.id === me.depot_id)
             || REF.depots.find(d => (me.depot_ids || []).includes(d.id));
    CURRENT_USER.primaryBase = own ? own.name : '';
    CURRENT_USER.bases = (me.depot_ids || [])
      .map(id => (REF.depots.find(d => d.id === id) || {}).name)
      .filter(Boolean);
    syncWorkBase();
  }

  async function restoreSession() {
    if (!token() || !sessionAlive()) { setToken(null); return; }
    try {
      const me = (await request('/auth/me')).data;
      CURRENT_ROLE = me.role === 'admin' ? 'admin'
                   : me.role === 'guest' ? 'guest' : 'user';
      CURRENT_USER = CURRENT_ROLE === 'user'
        ? { username: me.login, fullName: me.full_name, assignedBase: '' }
        : null;
      await window.loadDB();
      assignUserBase(me);
      enterApp();
    } catch (error) {
      setToken(null);           // token eskirgan yoki server javob bermadi
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => { restoreSession(); });
  } else {
    restoreSession();
  }


  /* =======================================================================
     Foydalanuvchilarni boshqarish ("Login sozlamalari" sahifasi)
     -----------------------------------------------------------------------
     Prototip foydalanuvchilarni brauzerda saqlardi va parollarni jadvalda
     ochiq ko'rsatardi. Endi ular serverda: parol shifrlanadi va orqaga
     o'girilmaydi, administrator faqat TIKLAY oladi.
     ======================================================================= */

  /** Serverdagi foydalanuvchilarni prototip kutayotgan ko'rinishga o'tkazadi. */
  function applyUsersToAuth(rows) {
    AUTH.users = rows.map(u => ({
      id: String(u.id),
      fullName: u.full_name,
      username: u.login,
      role: u.role,
      bases: u.depots || [],
      baseIds: u.depot_ids || [],
      assignedBase: (u.depots || [])[0] || '',
      isActive: u.is_active,
      hasShiftPassword: u.has_shift_password,
    }));
  }

  async function loadUsers() {
    if (CURRENT_ROLE !== 'admin') return;
    try {
      const { data } = await request('/users?include_archived=true');
      applyUsersToAuth(data);
    } catch (error) { /* mehmon yoki operator uchun ro'yxat yopiq */ }
  }

  /** Tanlangan neftbaza nomlarini id ga o'giradi. */
  function selectedBaseIds() {
    const el = document.getElementById('user_new_bases');
    if (!el) return [];
    return Array.from(el.selectedOptions)
      .map(o => (REF.depots.find(d => d.name === o.value) || {}).id)
      .filter(Boolean);
  }

  window.saveUserAccount = async function saveUserAccount() {
    const fullName = document.getElementById('user_new_fullName').value.trim();
    const login = document.getElementById('user_new_username').value.trim();
    const role = document.getElementById('user_new_role').value;
    const depotIds = selectedBaseIds();
    if (!fullName || !login) { toast("F.I.Sh va loginni to'ldiring", 'danger'); return; }

    try {
      if (USER_EDIT) {
        await request(`/users/${USER_EDIT}`, {
          method: 'PATCH',
          body: JSON.stringify({ full_name: fullName, login, role, depot_ids: depotIds }),
        });
        toast('Yangilandi');
      } else {
        const password = document.getElementById('user_new_password').value.trim();
        const shiftPassword = document.getElementById('user_new_shiftPassword').value.trim();
        const { data } = await request('/users', {
          method: 'POST',
          body: JSON.stringify({
            full_name: fullName, login, role, depot_ids: depotIds,
            depot_id: depotIds[0] || null,
            password: password || null,
            shift_password: shiftPassword || null,
          }),
        });
        // Parollar faqat shu yerda bir marta ko'rsatiladi
        showCredentials(data.full_name, data.login, data.password, data.shift_password);
      }
    } catch (error) { toast(error.message, 'danger'); return; }

    USER_EDIT = null; USER_FORM_OPEN = false;
    await loadUsers();
    renderRoute();
  };

  window.confirmDeleteUser = function confirmDeleteUser(id) {
    const u = (AUTH.users || []).find(x => x.id === String(id));
    askConfirm(
      `"${u ? u.fullName : id}" foydalanuvchisini arxivga olasizmi? `
      + `U tizimga kira olmaydi, lekin uning nomi eski hujjatlarda qoladi.`,
      async function () {
        try {
          await request(`/users/${id}`, {
            method: 'PATCH', body: JSON.stringify({ is_active: false }),
          });
          toast('Arxivga olindi', 'danger');
        } catch (error) { toast(error.message, 'danger'); return; }
        await loadUsers();
        renderRoute();
      });
  };

  window.resetUserPassword = async function resetUserPassword(id) {
    const u = (AUTH.users || []).find(x => x.id === String(id));
    const typed = prompt(
      `"${u ? u.fullName : id}" uchun yangi parol (kamida 8 belgi).\n`
      + `Bo'sh qoldirsangiz tizim o'zi yaratadi:`, '');
    if (typed === null) return;
    try {
      const { data } = await request(`/users/${id}/password`, {
        method: 'POST', body: JSON.stringify({ password: typed.trim() || null }),
      });
      showCredentials(u ? u.fullName : data.login, data.login, data.password, null);
    } catch (error) { toast(error.message, 'danger'); }
  };

  window.resetUserShiftPassword = async function resetUserShiftPassword(id) {
    const u = (AUTH.users || []).find(x => x.id === String(id));
    const typed = prompt(
      `"${u ? u.fullName : id}" uchun yangi smena paroli (5 raqam).\n`
      + `Bo'sh qoldirsangiz tizim o'zi yaratadi:`, '');
    if (typed === null) return;
    try {
      const { data } = await request(`/users/${id}/shift-password`, {
        method: 'POST', body: JSON.stringify({ shift_password: typed.trim() || null }),
      });
      showCredentials(u ? u.fullName : data.login, data.login, null, data.shift_password);
    } catch (error) { toast(error.message, 'danger'); }
  };

  /** Yangi parolni bir marta ko'rsatadigan oyna. */
  function showCredentials(name, login, password, shiftPassword) {
    const old = document.getElementById('cred_box');
    if (old) old.remove();
    const box = document.createElement('div');
    box.id = 'cred_box';
    box.style.cssText =
      'position:fixed;inset:0;z-index:900;display:flex;align-items:center;'
      + 'justify-content:center;background:rgba(0,0,0,.55);';
    box.innerHTML = `
      <div style="background:var(--panel);border:1px solid var(--border);border-radius:12px;
                  padding:22px 24px;max-width:440px;width:92%;box-shadow:0 20px 50px -12px rgba(0,0,0,.6);">
        <h2 style="margin:0 0 6px;font-size:16px;">${name} — kirish ma'lumotlari</h2>
        <p style="margin:0 0 14px;font-size:12.5px;color:var(--text-dim);line-height:1.5;">
          Bu ma'lumot faqat hozir ko'rsatiladi. Yozib oling va foydalanuvchiga yetkazing —
          keyin uni ko'rish imkoni bo'lmaydi, faqat qaytadan tiklash mumkin.
        </p>
        <div style="font-family:ui-monospace,monospace;font-size:14px;line-height:2;">
          <div>Login: <b>${login}</b></div>
          ${password ? `<div>Parol: <b>${password}</b></div>` : ''}
          ${shiftPassword ? `<div>Smena paroli: <b>${shiftPassword}</b></div>` : ''}
        </div>
        <div style="margin-top:18px;text-align:right;">
          <button class="btn primary" onclick="document.getElementById('cred_box').remove()">Yozib oldim</button>
        </div>
      </div>`;
    document.body.appendChild(box);
  }


  /** O'z parolini o'zgartirish — eski parolni kiritish sharti bilan. */
  window.changeOwnPassword = async function changeOwnPassword() {
    const oldPw = document.getElementById('own_old_password').value;
    const newPw = document.getElementById('own_new_password').value;
    const again = document.getElementById('own_new_password2').value;
    if (!oldPw || !newPw) { toast("Ikkala parolni ham kiriting", 'danger'); return; }
    if (newPw !== again) { toast("Yangi parollar bir xil emas", 'danger'); return; }
    if (newPw.length < 8) { toast("Yangi parol kamida 8 belgidan iborat bo'lsin", 'danger'); return; }
    try {
      await request('/users/change-password', {
        method: 'POST',
        body: JSON.stringify({ old_password: oldPw, new_password: newPw }),
      });
      toast("Parol o'zgartirildi");
      ['own_old_password', 'own_new_password', 'own_new_password2']
        .forEach(id => { const el = document.getElementById(id); if (el) el.value = ''; });
    } catch (error) { toast(error.message, 'danger'); }
  };

  window.loadUsers = loadUsers;

  window.__syncRefsDebug = syncRefs;   // sinov uchun
  window.apiToken = token;
  window.apiRequest = request;
  window.API_REF = REF;
  window.OPERATION_BY_TYPE = OPERATION_BY_TYPE;
  window.FIELD_MAP = FIELD_MAP;
})();
